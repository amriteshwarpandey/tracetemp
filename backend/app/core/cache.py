"""Small cache and rate-limit interface: Redis when configured, otherwise process memory."""

import json
import logging
import threading
import time
from functools import lru_cache
from typing import Any

import redis

from app.config import settings
from app.core.errors import TooManyRequests

log = logging.getLogger(__name__)


@lru_cache
def redis_client() -> redis.Redis | None:
    if not settings.redis_url:
        return None
    return redis.Redis.from_url(settings.redis_url, decode_responses=True, socket_timeout=10)


class _Memory:
    def __init__(self) -> None:
        self._data: dict[str, tuple[str, float]] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> str | None:
        with self._lock:
            value, expires = self._data.get(key, (None, 0))
            if value is not None and expires < time.monotonic():
                del self._data[key]
                return None
            return value

    def set(self, key: str, value: str, ex: int) -> None:
        with self._lock:
            self._data[key] = (value, time.monotonic() + ex)

    def delete(self, *keys: str) -> None:
        with self._lock:
            for key in keys:
                self._data.pop(key, None)

    def incr(self, key: str, ex: int) -> int:
        with self._lock:
            now = time.monotonic()
            value, expires = self._data.get(key, ("0", 0))
            count = int(value) + 1 if expires >= now else 1
            self._data[key] = (str(count), expires if count > 1 else now + ex)
            return count

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


memory = _Memory()


def cache_get(key: str) -> Any | None:
    """A cache outage is a miss, never a failed request."""
    try:
        raw = (redis_client() or memory).get(key)
    except redis.RedisError:
        log.warning("cache read failed", extra={"key": key})
        return None
    return None if raw is None else json.loads(raw)


def cache_set(key: str, value: Any, ttl: int) -> None:
    try:
        (redis_client() or memory).set(key, json.dumps(value, default=str), ex=ttl)
    except redis.RedisError:
        log.warning("cache write failed", extra={"key": key})


def cache_delete(*keys: str) -> None:
    try:
        (redis_client() or memory).delete(*keys)
    except redis.RedisError:
        log.warning("cache delete failed", extra={"keys": keys})


def rate_limit(name: str, limit: int, window: int = 60) -> None:
    """Fixed-window limiter. Fails open if Redis is down."""
    key = f"rl:{name}:{int(time.time() // window)}"
    try:
        if client := redis_client():
            pipe = client.pipeline()
            pipe.incr(key)
            pipe.expire(key, window + 1)
            count = pipe.execute()[0]
        else:
            count = memory.incr(key, window + 1)
    except redis.RedisError:
        log.warning("rate limiter unavailable")
        return
    if count > limit:
        raise TooManyRequests("Too many requests. Wait a minute and try again.")
