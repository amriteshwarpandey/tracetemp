"""What happens to a batch of readings after its signature is checked."""

import logging
from datetime import datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from app import analysis
from app.config import settings
from app.core.db import session_scope, utcnow
from app.core.realtime import hub
from app.core.tasks import enqueue
from app.models import Alert, Device, Excursion, Reading, Shipment

log = logging.getLogger(__name__)
LOW_BATTERY = 15


def process_batch(serial: str, readings: list[dict]) -> int:
    """Store readings and update everything that follows from them. Returns how many were new.

    Devices buffer while they have no signal, so batches arrive late and out of order. The device
    row is locked, which keeps two batches of one device from working on the same excursion.
    """
    new_alerts: list[str] = []
    with session_scope() as db:
        device = db.scalar(select(Device).where(Device.serial == serial).with_for_update())
        if device is None or not device.is_active:
            return 0
        rows = {datetime.fromisoformat(r["ts"]): r for r in readings}
        shipments = db.scalars(
            select(Shipment)
            .where(Shipment.device_id == device.id, Shipment.started_at <= max(rows))
            .where(or_(Shipment.ended_at.is_(None), Shipment.ended_at >= min(rows)))
        ).all()

        def owner(ts: datetime) -> Shipment | None:
            return next(
                (s for s in shipments if s.started_at <= ts and (s.ended_at is None or ts <= s.ended_at)),
                None,
            )

        insert = postgresql.insert if db.get_bind().dialect.name == "postgresql" else sqlite.insert
        stored = db.execute(
            insert(Reading).on_conflict_do_nothing().returning(Reading.ts),
            [
                {
                    "device_id": device.id,
                    "ts": ts,
                    "shipment_id": s.id if (s := owner(ts)) else None,
                    "temperature": r["temperature"],
                    "humidity": r.get("humidity"),
                    "received_at": utcnow(),
                }
                for ts, r in sorted(rows.items())
            ],
        ).all()
        fresh = {row[0] for row in stored}
        if not fresh:
            return 0
        newest = max(fresh)
        if device.last_seen_at is None or newest >= device.last_seen_at:
            last = rows[newest]
            device.last_seen_at = newest
            device.last_temperature, device.last_humidity = last["temperature"], last.get("humidity")
            if last.get("battery") is not None:
                device.battery = last["battery"]
            if utcnow() - newest < timedelta(minutes=settings.offline_after_minutes):
                resolve(db, device.id, "offline")
            _battery(db, device, new_alerts)
        live = None
        for shipment in shipments:
            touched = [ts for ts in fresh if owner(ts) is shipment]
            if touched:
                _update_shipment(db, device, shipment, min(touched), new_alerts)
                live = shipment.id
        message = {
            "type": "reading",
            "device_id": device.id,
            "shipment_id": live,
            "ts": device.last_seen_at.isoformat(),
            "temperature": device.last_temperature,
            "humidity": device.last_humidity,
        }
    hub.publish("fleet", message)
    _announce(new_alerts)
    return len(fresh)


def _update_shipment(
    db: Session, device: Device, shipment: Shipment, first: datetime, new: list[str]
) -> None:
    product = shipment.product
    low, high = product.min_c, product.max_c
    _sync_excursions(db, shipment, first)

    open_one = db.scalar(
        select(Excursion)
        .where(Excursion.shipment_id == shipment.id, Excursion.ended_at.is_(None))
        .order_by(Excursion.started_at.desc())
        .limit(1)
    )
    recent = _recent(db, shipment.id, 60)
    label = f"{shipment.reference} ({product.name})"
    if open_one:
        side = "above" if open_one.direction == "high" else "below"
        limit = high if open_one.direction == "high" else low
        raise_alert(
            db, new, "excursion", open_one.severity, device.id, shipment.id,
            f"{label} is {side} its limit of {limit:g}°C. Furthest so far: {open_one.peak_c:g}°C.",
            {"peak_c": open_one.peak_c, "since": open_one.started_at.isoformat()},
        )  # fmt: skip
        resolve(db, device.id, "forecast")
    else:
        resolve(db, device.id, "excursion")
        eta = analysis.minutes_to_breach(recent, low, high, settings.forecast_minutes)
        if eta is not None:
            rising = recent[-1][1] > (low + high) / 2
            raise_alert(
                db, new, "forecast", "warning", device.id, shipment.id,
                f"{label} is {'warming' if rising else 'cooling'} and will reach {high if rising else low:g}°C "
                f"in about {max(1, round(eta))} minutes.",
                {"minutes": eta},
            )  # fmt: skip
        elif analysis.classify(recent[-1][1], low, high) == "normal":
            resolve(db, device.id, "forecast")
    if analysis.is_spike(recent):
        raise_alert(db, new, "spike", "warning", device.id, shipment.id,
                    f"{label} jumped to {recent[-1][1]:g}°C. Check the door and the sensor.", {})  # fmt: skip
    elif len(recent) >= 4 and not any(analysis.is_spike(recent[: len(recent) - i]) for i in range(1, 4)):
        resolve(db, device.id, "spike")
    if analysis.is_stuck(recent):
        raise_alert(db, new, "stuck", "warning", device.id, shipment.id,
                    f"Sensor {device.serial} has sent exactly {recent[-1][1]:g}°C for its last 30 readings.", {})  # fmt: skip
    else:
        resolve(db, device.id, "stuck")


def _recent(db: Session, shipment_id: str, count: int) -> list[analysis.Point]:
    rows = db.execute(
        select(Reading.ts, Reading.temperature)
        .where(Reading.shipment_id == shipment_id)
        .order_by(Reading.ts.desc())
        .limit(count)
    ).all()
    return [(ts, value) for ts, value in reversed(rows)]


def _sync_excursions(db: Session, shipment: Shipment, first: datetime) -> None:
    """Recompute excursions from just before the earliest new reading, and keep their ids.

    Recomputing beats adjusting: a late batch can extend an excursion backwards, join two, or split
    one, and the result is the same as if everything had arrived in order.
    """
    product = shipment.product
    start = first
    touching = db.scalar(
        select(func.min(Excursion.started_at)).where(
            Excursion.shipment_id == shipment.id,
            Excursion.started_at <= first,
            or_(Excursion.ended_at.is_(None), Excursion.ended_at >= first),
        )
    )
    if touching:
        start = min(start, touching)
    before = db.scalar(
        select(func.max(Reading.ts)).where(Reading.shipment_id == shipment.id, Reading.ts < start)
    )
    start = before or start
    points = [
        tuple(row)
        for row in db.execute(
            select(Reading.ts, Reading.temperature)
            .where(Reading.shipment_id == shipment.id, Reading.ts >= start)
            .order_by(Reading.ts)
        )
    ]
    existing = list(
        db.scalars(
            select(Excursion)
            .where(
                Excursion.shipment_id == shipment.id,
                or_(Excursion.ended_at.is_(None), Excursion.ended_at > start),
            )
            .order_by(Excursion.started_at)
        )
    )
    for span in analysis.find_spans(points, product.min_c, product.max_c):
        match = next(
            (
                e
                for e in existing
                if e.direction == span.direction
                and e.started_at <= (span.ended_at or span.last_seen_at)
                and (e.ended_at is None or e.ended_at >= span.started_at)
            ),
            None,
        )
        if match:
            existing.remove(match)
        else:
            match = Excursion(shipment_id=shipment.id, direction=span.direction)
            db.add(match)
        match.started_at, match.ended_at = span.started_at, span.ended_at
        match.last_seen_at, match.peak_c = span.last_seen_at, span.peak_c
        match.severity = analysis.severity(
            span, product.min_c, product.max_c, product.allowed_excursion_minutes
        )
    for leftover in existing:  # two excursions that turned out to be one
        db.delete(leftover)
    db.flush()


def _battery(db: Session, device: Device, new: list[str]) -> None:
    if device.battery is None:
        return
    if device.battery <= LOW_BATTERY:
        raise_alert(db, new, "battery", "warning", device.id, None,
                    f"Sensor {device.serial} has {device.battery:.0f}% battery left.", {})  # fmt: skip
    elif device.battery > LOW_BATTERY + 5:
        resolve(db, device.id, "battery")


def raise_alert(db, new, kind, severity, device_id, shipment_id, message, detail) -> None:
    """One open alert per kind and device. A repeat updates it; only a worse severity notifies again."""
    alert = db.scalar(
        select(Alert).where(Alert.kind == kind, Alert.device_id == device_id, Alert.resolved_at.is_(None))
    )
    if alert and alert.shipment_id == shipment_id:
        worse = alert.severity == "warning" and severity == "critical"
        alert.message, alert.detail = message, detail
        if worse:
            alert.severity, alert.acknowledged_at, alert.acknowledged_by = severity, None, None
            new.append(alert.id)
        return
    if alert:
        alert.resolved_at = utcnow()
    alert = Alert(
        kind=kind,
        severity=severity,
        message=message,
        detail=detail,
        device_id=device_id,
        shipment_id=shipment_id,
    )
    db.add(alert)
    db.flush()
    new.append(alert.id)


def resolve(db: Session, device_id: str, kind: str) -> None:
    for alert in db.scalars(
        select(Alert).where(Alert.device_id == device_id, Alert.kind == kind, Alert.resolved_at.is_(None))
    ):
        alert.resolved_at = utcnow()


def find_offline() -> int:
    """Silence is a signal too: a sensor on a running shipment that stops sending is an alert."""
    new: list[str] = []
    cutoff = utcnow() - timedelta(minutes=settings.offline_after_minutes)
    with session_scope() as db:
        rows = db.execute(
            select(Device, Shipment)
            .join(Shipment, Shipment.device_id == Device.id)
            .where(Shipment.ended_at.is_(None), Device.is_active, Shipment.started_at < cutoff)
            .where(or_(Device.last_seen_at.is_(None), Device.last_seen_at < cutoff))
            .with_for_update(of=Device)
        ).all()
        for device, shipment in rows:
            since = (
                f"since {device.last_seen_at:%d %b %H:%M} UTC" if device.last_seen_at else "since departure"
            )
            raise_alert(db, new, "offline", "critical", device.id, shipment.id,
                        f"No readings from {device.serial} on {shipment.reference} {since}.", {})  # fmt: skip
    _announce(new)
    return len(new)


def _announce(alert_ids: list[str]) -> None:
    from app.tasks import deliver_alert

    for alert_id in alert_ids:
        hub.publish("fleet", {"type": "alert", "id": alert_id})
        enqueue(deliver_alert, alert_id)
