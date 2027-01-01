import csv
import io
from collections.abc import Iterator
from datetime import datetime, timedelta
from itertools import pairwise
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, literal_column, select
from sqlalchemy.exc import IntegrityError

from app import analysis
from app.api.fleet import Operator, Viewer
from app.config import settings
from app.core.db import SessionLocal, utcnow
from app.core.errors import Conflict, NotFound
from app.core.security import DB
from app.models import Alert, Device, Excursion, Product, Reading, Shipment
from app.pipeline import resolve
from app.schemas import ExcursionOut, ShipmentIn, ShipmentOut, ShipmentRow

router = APIRouter(prefix="/shipments", tags=["shipments"])


@router.get("")
def list_shipments(
    db: DB, _: Viewer, active: bool | None = None, limit: Annotated[int, Query(ge=1, le=200)] = 100
) -> list[ShipmentRow]:
    query = select(Shipment).order_by(Shipment.ended_at.is_not(None), Shipment.started_at.desc()).limit(limit)
    if active is not None:
        query = query.where(Shipment.ended_at.is_(None) if active else Shipment.ended_at.is_not(None))
    shipments = db.scalars(query).all()
    ids = [s.id for s in shipments]
    excursions = _counts(db, Excursion, Excursion.shipment_id.in_(ids))
    alerts = _counts(db, Alert, Alert.shipment_id.in_(ids), Alert.resolved_at.is_(None))
    return [
        ShipmentRow(
            **ShipmentOut.model_validate(s).model_dump(),
            condition=_condition(s),
            excursions=excursions.get(s.id, 0),
            open_alerts=alerts.get(s.id, 0),
        )
        for s in shipments
    ]


def _counts(db, model, *where) -> dict[str, int]:
    rows = db.execute(select(model.shipment_id, func.count()).where(*where).group_by(model.shipment_id))
    return {shipment_id: count for shipment_id, count in rows}


def _condition(shipment: Shipment) -> str:
    device = shipment.device
    if shipment.ended_at:
        return "finished"
    fresh = utcnow() - timedelta(minutes=settings.offline_after_minutes)
    if device.last_seen_at is None or device.last_seen_at < max(
        fresh, shipment.started_at - timedelta(minutes=1)
    ):
        return "unknown"
    return analysis.classify(device.last_temperature, shipment.product.min_c, shipment.product.max_c)


@router.post("", status_code=201)
def start_shipment(body: ShipmentIn, db: DB, _: Operator) -> ShipmentOut:
    if db.get(Product, body.product_id) is None:
        raise NotFound("Product not found.")
    device = db.scalar(select(Device).where(Device.id == body.device_id).with_for_update())
    if device is None or not device.is_active:
        raise NotFound("Device not found or not active.")
    if db.scalar(select(Shipment.id).where(Shipment.device_id == device.id, Shipment.ended_at.is_(None))):
        raise Conflict("This device is already on a running shipment.")
    started = body.started_at or utcnow()
    overlap = db.scalar(
        select(Shipment.reference).where(Shipment.device_id == device.id, Shipment.ended_at > started)
    )
    if started > utcnow() + timedelta(minutes=5) or overlap:
        raise Conflict("The start time is in the future or overlaps an earlier shipment of this device.")
    shipment = Shipment(**body.model_dump(exclude={"started_at"}), started_at=started)
    db.add(shipment)
    try:
        db.commit()
    except IntegrityError as exc:
        raise Conflict("A shipment with this reference already exists.") from exc
    return shipment


@router.post("/{shipment_id}/finish")
def finish_shipment(shipment_id: str, db: DB, _: Operator) -> ShipmentOut:
    """Close the record. Readings the device buffered before now are still added when they arrive."""
    shipment = db.scalar(select(Shipment).where(Shipment.id == shipment_id).with_for_update())
    if shipment is None:
        raise NotFound("Shipment not found.")
    if shipment.ended_at:
        raise Conflict("This shipment is already finished.")
    shipment.ended_at = utcnow()
    for kind in ("excursion", "forecast", "spike", "stuck", "offline"):
        resolve(db, shipment.device_id, kind)
    db.commit()
    return shipment


def _get(db, shipment_id: str) -> Shipment:
    shipment = db.get(Shipment, shipment_id)
    if shipment is None:
        raise NotFound("Shipment not found.")
    return shipment


@router.get("/{shipment_id}")
def get_shipment(shipment_id: str, db: DB, _: Viewer) -> ShipmentOut:
    return _get(db, shipment_id)


@router.get("/{shipment_id}/series")
def series(shipment_id: str, db: DB, _: Viewer, points: Annotated[int, Query(ge=20, le=2000)] = 400) -> dict:
    """Readings reduced to at most `points` buckets. Each keeps its minimum and maximum, so a short
    excursion stays visible at any zoom level."""
    _get(db, shipment_id)
    mine = Reading.shipment_id == shipment_id
    first, last, count = db.execute(
        select(func.min(Reading.ts), func.max(Reading.ts), func.count()).where(mine)
    ).one()
    if not count:
        return {"bucket_seconds": 0, "points": []}
    width = max(1, int((last - first).total_seconds() // points) + 1)
    if db.get_bind().dialect.name == "postgresql":
        bucket = literal_column(
            f"date_bin('{width} seconds', readings.ts, TIMESTAMPTZ '2020-01-01 00:00+00')"
        )
    else:
        bucket = literal_column(f"(CAST(strftime('%s', readings.ts) AS INTEGER) / {width}) * {width}")
    rows = db.execute(
        select(
            func.min(Reading.ts),
            func.avg(Reading.temperature),
            func.min(Reading.temperature),
            func.max(Reading.temperature),
            func.avg(Reading.humidity),
        )
        .where(mine)
        .group_by(bucket)
        .order_by(bucket)
    )
    return {
        "bucket_seconds": width,
        "points": [
            {
                "ts": ts,
                "avg": round(avg, 2),
                "min": low,
                "max": high,
                "humidity": None if humidity is None else round(humidity, 1),
            }
            for ts, avg, low, high, humidity in rows
        ],
    }


@router.get("/{shipment_id}/excursions")
def excursions(shipment_id: str, db: DB, _: Viewer) -> list[ExcursionOut]:
    _get(db, shipment_id)
    return db.scalars(
        select(Excursion).where(Excursion.shipment_id == shipment_id).order_by(Excursion.started_at)
    ).all()


@router.get("/{shipment_id}/report")
def report(shipment_id: str, db: DB, _: Viewer) -> dict:
    """The record a quality team reviews. It states what was measured and does not release goods."""
    shipment = _get(db, shipment_id)
    product = shipment.product
    rows = [
        tuple(r)
        for r in db.execute(
            select(Reading.ts, Reading.temperature, Reading.humidity)
            .where(Reading.shipment_id == shipment_id)
            .order_by(Reading.ts)
        )
    ]
    spans = db.scalars(
        select(Excursion).where(Excursion.shipment_id == shipment_id).order_by(Excursion.started_at)
    ).all()
    temperatures = [r[1] for r in rows]
    limit = timedelta(minutes=settings.offline_after_minutes)
    gaps = [
        {"from": a[0], "to": b[0], "minutes": round((b[0] - a[0]).total_seconds() / 60)}
        for a, b in pairwise(rows)
        if b[0] - a[0] > limit
    ]
    outside = sum(((s.ended_at or s.last_seen_at) - s.started_at).total_seconds() / 60 for s in spans)
    reasons = []
    if not rows:
        reasons.append("There are no readings.")
    if any(s.severity == "critical" for s in spans):
        reasons.append("A critical excursion was recorded.")
    if outside > product.allowed_excursion_minutes:
        reasons.append(
            f"{outside:.0f} minutes outside the limits, {product.allowed_excursion_minutes} are allowed."
        )
    if gaps:
        reasons.append(f"{len(gaps)} gaps without readings.")
    return {
        "verdict": "needs_review" if reasons else "within_limits",
        "reasons": reasons,
        "readings": len(rows),
        "min_c": min(temperatures, default=None),
        "max_c": max(temperatures, default=None),
        "mean_kinetic_c": analysis.mean_kinetic_temperature(temperatures),
        "minutes_outside": round(outside, 1),
        "excursions": [ExcursionOut.model_validate(s) for s in spans],
        "gaps": gaps,
        "unusual": analysis.unusual_points(rows),
        "limits": {
            "min_c": product.min_c,
            "max_c": product.max_c,
            "allowed_excursion_minutes": product.allowed_excursion_minutes,
            "source": product.source,
        },
    }


@router.get("/{shipment_id}/readings.csv")
def readings_csv(shipment_id: str, db: DB, _: Viewer) -> StreamingResponse:
    """Every raw reading, streamed so that long trips do not fill the memory."""
    shipment = _get(db, shipment_id)
    safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in shipment.reference)

    def lines() -> Iterator[str]:
        buffer = io.StringIO()
        writer = csv.writer(buffer)

        def flush(row) -> str:
            writer.writerow(row)
            text = buffer.getvalue()
            buffer.seek(0)
            buffer.truncate()
            return text

        yield flush(["time_utc", "temperature_c", "humidity_percent", "received_utc"])
        with SessionLocal() as session:
            rows = session.execute(
                select(Reading.ts, Reading.temperature, Reading.humidity, Reading.received_at)
                .where(Reading.shipment_id == shipment_id)
                .order_by(Reading.ts)
                .execution_options(yield_per=1000)
            )
            for ts, temperature, humidity, received in rows:
                yield flush([_iso(ts), temperature, humidity, _iso(received)])

    return StreamingResponse(
        lines(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}.csv"'},
    )


def _iso(ts: datetime) -> str:
    return ts.isoformat(timespec="seconds")
