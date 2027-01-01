"""The queue between ingestion and processing.

With Redis, batches go through a stream with a consumer group: ingestion stays fast while the
database is slow, and a batch whose processor died is picked up by another. Without Redis, batches
are processed during the request.
"""

import json
import logging
import os
import signal
import socket
import time

import redis

from app.config import settings
from app.core.cache import redis_client
from app.core.logs import setup_logging
from app.pipeline import process_batch

log = logging.getLogger(__name__)
STREAM, GROUP, DEAD = "readings", "processors", "readings:dead"
MAX_LENGTH = 200_000
MAX_DELIVERIES = 5
CLAIM_AFTER_MS = 60_000


def submit(serial: str, readings: list[dict]) -> None:
    client = redis_client()
    if client is None:
        process_batch(serial, readings)
        return
    client.xadd(
        STREAM, {"serial": serial, "readings": json.dumps(readings)}, maxlen=MAX_LENGTH, approximate=True
    )


class Processor:
    def __init__(self, client: redis.Redis, name: str | None = None):
        self.client, self.running = client, True
        self.name = name or f"{socket.gethostname()}-{os.getpid()}"
        try:
            client.xgroup_create(STREAM, GROUP, id="0", mkstream=True)
        except redis.ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    def step(self, block_ms: int = 2000, claim_after_ms: int = CLAIM_AFTER_MS) -> int:
        """Handle abandoned batches first, then new ones. Returns how many were handled."""
        claimed = self.client.xautoclaim(STREAM, GROUP, self.name, claim_after_ms, count=50)[1]
        handled = sum(self._handle(mid, fields, claimed=True) for mid, fields in claimed if fields)
        for _, messages in (
            self.client.xreadgroup(GROUP, self.name, {STREAM: ">"}, count=50, block=block_ms) or []
        ):
            handled += sum(self._handle(mid, fields) for mid, fields in messages)
        return handled

    def _handle(self, message_id: str, fields: dict, claimed: bool = False) -> int:
        try:
            process_batch(fields["serial"], json.loads(fields["readings"]))
        except Exception:
            log.exception("batch failed", extra={"message_id": message_id})
            if not claimed or self._deliveries(message_id) < MAX_DELIVERIES:
                return 0  # not acknowledged, so it is claimed again later
            log.error("batch moved to the dead letter stream", extra={"message_id": message_id})
            self.client.xadd(DEAD, fields, maxlen=10_000, approximate=True)
        self.client.xack(STREAM, GROUP, message_id)
        return 1

    def _deliveries(self, message_id: str) -> int:
        pending = self.client.xpending_range(STREAM, GROUP, message_id, message_id, 1)
        return pending[0]["times_delivered"] if pending else 0

    def run(self) -> None:
        log.info("processor started", extra={"consumer": self.name})
        while self.running:
            try:
                self.step()
            except redis.RedisError:
                log.warning("redis is unavailable, retrying")
                time.sleep(2)


if __name__ == "__main__":
    setup_logging(settings.log_level)
    if (connection := redis_client()) is None:
        raise SystemExit("The processor needs REDIS_URL.")
    processor = Processor(connection)
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, lambda *_: setattr(processor, "running", False))
    processor.run()
