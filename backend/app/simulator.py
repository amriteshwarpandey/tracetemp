"""Pretend to be a fleet of sensors: python -m app.simulator --speed 60

Uses real signed requests over HTTP or MQTT. Each truck has its own story, so every kind of alert
can be seen: one cools normally, one loses its refrigeration, one has its door opened, and one
drives through an area without signal and sends its buffer afterwards.
"""

import argparse
import json
import math
import random
import time
from collections.abc import Callable
from datetime import UTC, datetime

import httpx

from app.signing import device_key, sign

STORIES = ("steady", "cooling_failure", "door_open", "no_signal")


def temperature(story: str, minute: float, low: float, high: float, rng: random.Random) -> float:
    """A compressor cycle around the middle of the range, plus whatever the story adds."""
    middle, width = (low + high) / 2, high - low
    value = middle + 0.13 * width * math.sin(minute / 11) + rng.gauss(0, 0.015 * width)
    if story == "cooling_failure" and minute > 60:
        outside = high + width * 2.2  # warms towards the outside air, fast at first
        value += (outside - middle) * (1 - math.exp(-(minute - 60) / 190))
    if story == "door_open" and 50 <= minute % 180 < 62:
        value += 0.9 * width * math.sin((minute % 180 - 50) / 12 * math.pi)
    return round(value, 2)


def reading(story, minute, ts, low, high, rng) -> dict:
    t = temperature(story, minute, low, high, rng)
    return {
        "ts": ts.isoformat(),
        "temperature": t,
        "humidity": round(min(100, max(0, 48 + 1.5 * (t - (low + high) / 2) + rng.gauss(0, 1))), 1),
        "battery": round(max(0, 96 - minute / 90), 1),
    }


def message(serial: str, version: int, readings: list[dict]) -> tuple[bytes, str]:
    body = json.dumps({"device": serial, "readings": readings}, separators=(",", ":")).encode()
    return body, sign(device_key(serial, version), body)


def http_sender(url: str) -> Callable[[str, bytes, str], None]:
    client = httpx.Client(base_url=url, timeout=15)

    def send(serial: str, body: bytes, signature: str) -> None:
        headers = {"X-Device": serial, "X-Signature": signature, "Content-Type": "application/json"}
        response = client.post("/api/v1/ingest", content=body, headers=headers)
        if response.is_error:
            print(f"{serial}: {response.status_code} {response.text[:200]}")

    return send


def mqtt_sender(host: str, port: int) -> Callable[[str, bytes, str], None]:
    import paho.mqtt.client as mqtt

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.connect(host, port)
    client.loop_start()

    def send(serial: str, body: bytes, signature: str) -> None:
        info = client.publish(f"tracetemp/{serial}/readings", signature.encode() + b"." + body, qos=1)
        info.wait_for_publish(10)

    return send


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--mqtt", metavar="HOST:PORT", help="publish to this broker instead of HTTP")
    parser.add_argument("--devices", nargs="+", default=["TT-001", "TT-002", "TT-003", "TT-004"])
    parser.add_argument("--range", nargs=2, type=float, default=[2, 8], metavar=("LOW", "HIGH"))
    parser.add_argument(
        "--speed", type=float, default=30, help="samples per minute; each is one simulated minute"
    )
    parser.add_argument("--minutes", type=int, default=0, help="stop after this many samples, 0 = never")
    args = parser.parse_args()
    if args.mqtt:
        host, _, port = args.mqtt.partition(":")
        send = mqtt_sender(host, int(port or 1883))
    else:
        send = http_sender(args.url)
    low, high = args.range
    rngs = {serial: random.Random(serial) for serial in args.devices}
    buffers: dict[str, list[dict]] = {serial: [] for serial in args.devices}
    print(f"Sending as {', '.join(args.devices)}. Press Ctrl+C to stop.")
    minute = 0
    try:
        while not args.minutes or minute < args.minutes:
            tick = time.monotonic()
            for i, serial in enumerate(args.devices):
                story = STORIES[i % len(STORIES)]
                buffers[serial].append(reading(story, minute, datetime.now(UTC), low, high, rngs[serial]))
                if story == "no_signal" and 20 <= minute % 90 < 50:
                    continue  # keeps the samples and sends them later
                send(serial, *message(serial, 1, buffers[serial]))
                buffers[serial] = []
            minute += 1
            time.sleep(max(0, 60 / args.speed - (time.monotonic() - tick)))
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    main()
