import json
import random
from datetime import timedelta

import fakeredis
import pytest
from sqlalchemy import func, select

from app import ingestion, mqtt_bridge, stream
from app.core.db import engine, utcnow
from app.models import Alert, Device, Excursion, Product, Reading, Shipment
from app.pipeline import find_offline, process_batch
from app.signing import device_key, sign
from app.simulator import message

SERIAL = "TT-900"


@pytest.fixture
def trip(db):
    product = Product(name="P", min_c=2, max_c=8, allowed_excursion_minutes=30, source="test")
    device = Device(serial=SERIAL)
    db.add_all([product, device])
    db.flush()
    start = (utcnow() - timedelta(hours=5)).replace(microsecond=0)
    shipment = Shipment(
        reference="S-1",
        product_id=product.id,
        device_id=device.id,
        origin="A",
        destination="B",
        started_at=start,
    )
    db.add(shipment)
    db.commit()
    return shipment


def rows(trip, values, first=0, step=5):
    return [
        {
            "ts": (trip.started_at + timedelta(minutes=first + i * step)).isoformat(),
            "temperature": v,
            "humidity": 50,
            "battery": 80,
        }
        for i, v in enumerate(values)
    ]


def spans(db):
    db.expire_all()
    return [
        (e.started_at, e.ended_at, e.peak_c, e.severity)
        for e in db.scalars(select(Excursion).order_by(Excursion.started_at))
    ]


def test_sending_twice_stores_once(db, trip):
    batch = rows(trip, [5, 5.1, 5.2])
    assert process_batch(SERIAL, batch) == 3
    assert process_batch(SERIAL, batch) == 0
    assert process_batch(SERIAL, [*batch, *rows(trip, [5.3], first=15)]) == 1
    assert db.scalar(select(func.count()).select_from(Reading)) == 4


def test_any_arrival_order_gives_the_same_excursions(db, trip):
    """The central promise of the pipeline, checked against many random orders."""
    values = [5, 9, 9.5, 9, 5, 5, 9, 5, 1, 1, 5, 12, 12, 12, 12, 12, 12, 12, 12, 5, 5, 9]
    everything = rows(trip, values)
    process_batch(SERIAL, everything)
    expected = spans(db)
    assert len(expected) == 5
    rng = random.Random(4)
    for _ in range(8):
        for model in (Alert, Excursion, Reading):
            db.execute(model.__table__.delete())
        db.commit()
        shuffled = everything[:]
        rng.shuffle(shuffled)
        while shuffled:
            size = rng.randint(1, 6)
            process_batch(SERIAL, shuffled[:size])
            shuffled = shuffled[size:]
        assert spans(db) == expected


def test_alert_opens_once_escalates_and_resolves(db, trip):
    def alerts():
        db.expire_all()
        return [
            (a.severity, a.resolved_at is not None)
            for a in db.scalars(select(Alert).where(Alert.kind == "excursion"))
        ]

    process_batch(SERIAL, rows(trip, [5, 5, 8.6]))
    assert alerts() == [("warning", False)]
    process_batch(SERIAL, rows(trip, [8.7, 8.8], first=15))
    assert alerts() == [("warning", False)]
    process_batch(SERIAL, rows(trip, [8.8] * 6, first=25))  # longer than the allowed 30 minutes
    assert alerts() == [("critical", False)]
    process_batch(SERIAL, rows(trip, [6.0], first=60))
    assert alerts() == [("critical", True)]


def test_forecast_comes_before_the_excursion(db, trip):
    process_batch(SERIAL, rows(trip, [5.0, 5.4, 5.8, 6.2, 6.6, 7.0, 7.4]))
    alert = db.scalars(select(Alert)).one()
    assert alert.kind == "forecast" and "will reach 8°C" in alert.message


def test_silence_raises_an_alert_and_data_clears_it(db, trip):
    assert find_offline() == 1
    assert find_offline() == 0  # only announced once
    now = utcnow().isoformat()
    process_batch(SERIAL, [{"ts": now, "temperature": 5.0}])
    db.expire_all()
    assert db.scalars(select(Alert)).one().resolved_at


def test_readings_outside_a_shipment_are_kept_but_not_judged(db, trip):
    early = (trip.started_at - timedelta(hours=1)).isoformat()
    process_batch(SERIAL, [{"ts": early, "temperature": 30.0, "battery": 9}])
    assert db.scalars(select(Reading)).one().shipment_id is None
    assert [a.kind for a in db.scalars(select(Alert))] == ["battery"]


def signed(trip, values, serial=SERIAL, version=1):
    return message(serial, version, rows(trip, values))


def test_http_ingestion(client, db, trip):
    def post(body, signature, serial=SERIAL):
        return client.post(
            "/api/v1/ingest", content=body, headers={"X-Device": serial, "X-Signature": signature}
        )

    body, signature = signed(trip, [5, 5.1])
    assert post(body, signature).json()["accepted"] == 2
    assert post(body + b" ", signature).status_code == 401
    assert post(body, "0" * 64).status_code == 401
    assert post(body, "é".encode()).status_code == 401
    assert post(body, signature, serial="TT-999").status_code == 401
    bad = b'{"device": "TT-900", "readings": [{"ts": "x"}]}'
    assert post(bad, sign(device_key(SERIAL, 1), bad)).status_code == 422
    # A valid key of one device cannot write for another.
    db.add(Device(serial="TT-901"))
    db.commit()
    other, _ = signed(trip, [5])
    assert post(other, sign(device_key("TT-901", 1), other), serial="TT-901").status_code == 401
    assert post(b"x" * 300_000, "0").status_code == 422


def test_wrong_clock_is_reported_not_stored(client, db, trip):
    good = rows(trip, [5])
    future = [{"ts": (utcnow() + timedelta(days=2)).isoformat(), "temperature": 5}]
    body, signature = message(SERIAL, 1, good + future)
    answer = ingestion.accept(SERIAL, body, signature)
    assert (answer["accepted"], answer["ignored"]) == (1, 1)


def test_mqtt_messages(db, trip):
    body, signature = signed(trip, [5])
    topic = f"tracetemp/{SERIAL}/readings"
    assert mqtt_bridge.handle(topic, signature.encode() + b"." + body)
    assert db.scalar(select(func.count()).select_from(Reading)) == 1
    assert mqtt_bridge.handle(topic, b"garbage")  # refused, but not asked for again
    assert mqtt_bridge.handle(topic, b"00." + body)


def test_mqtt_keeps_a_message_that_could_not_be_queued(trip, monkeypatch):
    def broken(*_):
        raise ConnectionError

    monkeypatch.setattr(mqtt_bridge, "accept", broken)
    assert mqtt_bridge.handle(f"tracetemp/{SERIAL}/readings", b"a.b") is False


@pytest.fixture
def redis_stream(monkeypatch):
    client = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(stream, "redis_client", lambda: client)
    return client


def test_stream_delivers_in_the_background(db, trip, redis_stream):
    processor = stream.Processor(redis_stream, "a")
    stream.submit(SERIAL, rows(trip, [5, 5.1]))
    assert db.scalar(select(func.count()).select_from(Reading)) == 0
    assert processor.step(block_ms=1) == 1
    assert db.scalar(select(func.count()).select_from(Reading)) == 2
    assert redis_stream.xpending("readings", "processors")["pending"] == 0
    stream.Processor(redis_stream, "b")  # the group already exists


def test_a_batch_survives_a_crash_and_poison_is_set_aside(db, trip, redis_stream, monkeypatch):
    processor = stream.Processor(redis_stream, "a")
    stream.submit(SERIAL, rows(trip, [5]))

    def crash(*_):
        raise RuntimeError("database is down")

    monkeypatch.setattr(stream, "process_batch", crash)
    assert processor.step(block_ms=1) == 0
    monkeypatch.undo()
    monkeypatch.setattr(stream, "redis_client", lambda: redis_stream)
    assert (
        stream.Processor(redis_stream, "b").step(block_ms=1, claim_after_ms=0) == 1
    )  # another one takes over

    redis_stream.xadd("readings", {"serial": SERIAL, "readings": "not json"})
    for _ in range(8):
        processor.step(block_ms=1, claim_after_ms=0)
    assert redis_stream.xlen("readings:dead") == 1
    assert redis_stream.xpending("readings", "processors")["pending"] == 0
    assert json.loads(redis_stream.xrange("readings")[0][1]["readings"])


def test_readings_are_a_hypertable_when_timescale_is_loaded():
    if engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL only")
    with engine.connect() as c:
        if "timescaledb" not in c.exec_driver_sql("SHOW shared_preload_libraries").scalar():
            pytest.skip("TimescaleDB is not loaded")
        sql = "SELECT hypertable_name FROM timescaledb_information.hypertables"
        assert c.exec_driver_sql(sql).scalars().all() == ["readings"]
