"""Checks shared by the HTTP endpoint and the MQTT bridge."""

from datetime import UTC, timedelta

from pydantic import AwareDatetime, BaseModel, Field, ValidationError
from sqlalchemy import select

from app.config import settings
from app.core.cache import cache_get, cache_set
from app.core.db import SessionLocal, utcnow
from app.core.errors import Unauthorized, Unprocessable
from app.models import Device
from app.signing import verify
from app.stream import submit

MAX_BODY = 256_000


class ReadingIn(BaseModel):
    ts: AwareDatetime
    temperature: float = Field(ge=-120, le=150, allow_inf_nan=False)
    humidity: float | None = Field(None, ge=0, le=100, allow_inf_nan=False)
    battery: float | None = Field(None, ge=0, le=100, allow_inf_nan=False)


class Batch(BaseModel):
    device: str = Field(max_length=40)
    readings: list[ReadingIn] = Field(min_length=1, max_length=500)


def accept(serial: str, body: bytes, signature: str) -> dict:
    """Verify, validate and queue one signed message."""
    if len(body) > MAX_BODY:
        raise Unprocessable("The message is too large.")
    version = key_version(serial)
    if version is None or not verify(serial, version, body, signature):
        raise Unauthorized("The device signature is not valid.")
    try:
        batch = Batch.model_validate_json(body)
    except ValidationError as exc:
        raise Unprocessable(
            "The message is not valid.",
            details=exc.errors(include_url=False, include_input=False, include_context=False),
        ) from exc
    if batch.device != serial:
        raise Unauthorized("The message was signed by a different device.")
    now = utcnow()
    oldest, latest = now - timedelta(days=settings.max_reading_age_days), now + timedelta(minutes=5)
    usable = [r for r in batch.readings if oldest <= r.ts <= latest]
    if usable:
        submit(serial, [r.model_dump(mode="json") | {"ts": r.ts.astimezone(UTC).isoformat()} for r in usable])
    # A wrong clock is worth telling the device about, but must not block its good readings.
    return {"accepted": len(usable), "ignored": len(batch.readings) - len(usable), "server_time": now}


def key_version(serial: str) -> int | None:
    """Cached for a minute, because every message from every device needs it."""
    key = f"device-key:{serial}"
    if (cached := cache_get(key)) is not None:
        return cached or None
    with SessionLocal() as db:
        version = db.scalar(select(Device.key_version).where(Device.serial == serial, Device.is_active))
    if version:
        cache_set(key, version, ttl=60)
    return version
