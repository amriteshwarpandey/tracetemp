"""Device identity. A device signs every message with its own key, so the same message is safe over
HTTPS, plain MQTT, or a relay. Replaying one is harmless, because readings are stored only once."""

import hashlib
import hmac

from app.config import settings


def device_key(serial: str, version: int) -> str:
    return hmac.new(
        settings.device_master_secret.encode(), f"device:{serial}:{version}".encode(), hashlib.sha256
    ).hexdigest()


def sign(key: str, body: bytes) -> str:
    return hmac.new(key.encode(), body, hashlib.sha256).hexdigest()


def verify(serial: str, version: int, body: bytes, signature: str) -> bool:
    return hmac.compare_digest(sign(device_key(serial, version), body).encode(), signature.encode())
