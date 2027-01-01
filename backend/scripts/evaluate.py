"""Measure the breach forecast on simulated trips: uv run python scripts/evaluate.py

A forecast is only useful if it comes early and rarely cries wolf, so both are measured. The trips
are simulated, which makes this a check of the method and not a claim about real trucks.
"""

import random
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).parents[1]))
from app.analysis import minutes_to_breach
from app.simulator import temperature

LOW, HIGH, START = 2.0, 8.0, datetime(2026, 1, 1, tzinfo=UTC)


def trip(story: str, seed: int, minutes: int) -> tuple[float | None, list[int]]:
    """(minute of the breach, minutes at which a forecast was active)"""
    rng = random.Random(seed)
    shift = rng.randint(0, 69)  # start anywhere in the compressor cycle
    points, warned = [], []
    for minute in range(minutes):
        value = (
            temperature(story, minute, LOW, HIGH, rng)
            if story != "steady"
            else temperature(story, minute + shift, LOW, HIGH, rng)
        )
        points.append((START + timedelta(minutes=minute), value))
        if value > HIGH:
            return minute, warned
        if minutes_to_breach(points[-60:], LOW, HIGH, 30) is not None:
            warned.append(minute)
    return None, warned


def evaluate(trips: int = 100) -> dict:
    leads, missed = [], 0
    for seed in range(trips):
        breach, warned = trip("cooling_failure", seed, 400)
        useful = [m for m in warned if m >= 60]
        if useful and breach is not None:
            leads.append(breach - useful[0])
        else:
            missed += 1
    false_trips = sum(bool(trip("steady", seed, 480)[1]) for seed in range(trips))
    return {
        "failures_forecast": len(leads) / trips,
        "median_lead_minutes": median(leads) if leads else 0,
        "false_alarm_trips": false_trips / trips,
        "missed": missed,
    }


if __name__ == "__main__":
    r = evaluate()
    print("100 simulated refrigeration failures and 100 healthy 8-hour trips")
    print(f"  failures announced before the limit was crossed: {r['failures_forecast']:.0%}")
    print(f"  median warning time: {r['median_lead_minutes']:.0f} minutes")
    print(f"  healthy trips with at least one false forecast: {r['false_alarm_trips']:.0%}")
