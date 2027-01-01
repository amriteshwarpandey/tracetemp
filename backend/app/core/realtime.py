"""Topic fan-out to WebSockets. Redis pub/sub carries messages between processes when configured."""

import asyncio
import contextlib
import json
import logging
from collections import defaultdict

import redis.asyncio as aioredis
from fastapi import WebSocket, WebSocketDisconnect

from app.config import settings
from app.core.cache import redis_client

log = logging.getLogger(__name__)
PREFIX = "rt:"


class Hub:
    def __init__(self) -> None:
        self._queues: dict[str, set[asyncio.Queue]] = defaultdict(set)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task | None = None
        self._subscribed = asyncio.Event()

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        if settings.redis_url:
            self._subscribed = asyncio.Event()
            self._task = asyncio.create_task(self._relay())
            # Redis does not keep messages for late subscribers, so be one before the first request.
            # If Redis is down the app still starts, and the relay keeps trying.
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._subscribed.wait(), 3)

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        self._loop = self._task = None

    def publish(self, topic: str, message: dict) -> None:
        """Callable from any thread or worker. Realtime is best effort: a failure is only logged."""
        payload = json.dumps(message, default=str)
        if client := redis_client():
            try:
                client.publish(PREFIX + topic, payload)
            except Exception:
                log.warning("realtime publish failed", extra={"topic": topic})
        elif self._loop and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._deliver, topic, payload)

    def _deliver(self, topic: str, payload: str) -> None:
        for queue in self._queues.get(topic, ()):
            if queue.full():  # slow reader: drop the oldest instead of growing without limit
                queue.get_nowait()
            queue.put_nowait(payload)

    async def _relay(self) -> None:
        while True:
            try:
                client = aioredis.from_url(settings.redis_url, decode_responses=True)
                async with client.pubsub() as pubsub:
                    await pubsub.psubscribe(PREFIX + "*")
                    async for item in pubsub.listen():
                        if item["type"] == "psubscribe":
                            self._subscribed.set()
                        elif item["type"] == "pmessage":
                            self._deliver(item["channel"].removeprefix(PREFIX), item["data"])
            except asyncio.CancelledError:
                raise
            except Exception:
                log.warning("realtime relay lost its connection, retrying")
                await asyncio.sleep(2)

    async def serve(self, ws: WebSocket, topics: list[str]) -> None:
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=200)
        for topic in topics:
            self._queues[topic].add(queue)

        async def pump() -> None:
            while True:
                await ws.send_text(await queue.get())

        await ws.accept()
        sender = asyncio.create_task(pump())
        try:
            while True:  # reading is how a disconnect is noticed
                await ws.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            sender.cancel()
            await asyncio.gather(sender, return_exceptions=True)
            for topic in topics:
                self._queues[topic].discard(queue)
                if not self._queues[topic]:
                    del self._queues[topic]


hub = Hub()
