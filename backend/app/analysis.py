"""The mathematics: excursions, forecasts, sensor faults and mean kinetic temperature.

Everything here is a pure function over (time, value) points, so it can be tested and evaluated
without a database. See scripts/evaluate.py for how well the forecast does.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median

import numpy as np

Point = tuple[datetime, float]

ACTIVATION_OVER_R = 83_144 / 8.314462  # kelvin; the conventional 83.144 kJ/mol
WARNING_BAND = 0.1  # the outer 10% of the allowed range on each side


@dataclass
class Span:
    direction: str
    started_at: datetime
    last_seen_at: datetime
    ended_at: datetime | None
    peak_c: float

    def minutes(self) -> float:
        return ((self.ended_at or self.last_seen_at) - self.started_at).total_seconds() / 60


def classify(value: float, low: float, high: float) -> str:
    if value < low or value > high:
        return "critical"
    band = (high - low) * WARNING_BAND
    return "warning" if value < low + band or value > high - band else "normal"


def find_spans(points: Sequence[Point], low: float, high: float) -> list[Span]:
    """Stretches outside [low, high]. A stretch ends at the first reading that is back inside."""
    spans: list[Span] = []
    current: Span | None = None
    for ts, value in points:
        direction = "high" if value > high else "low" if value < low else None
        if current and direction != current.direction:
            current.ended_at, current = ts, None
        if direction is None:
            continue
        if current is None:
            current = Span(direction, ts, ts, None, value)
            spans.append(current)
        current.last_seen_at = ts
        current.peak_c = (max if direction == "high" else min)(current.peak_c, value)
    return spans


def severity(span: Span, low: float, high: float, allowed_minutes: int) -> str:
    """Critical once it outlasts what the product tolerates, or goes far past the limit at all."""
    beyond = span.peak_c - high if span.direction == "high" else low - span.peak_c
    far = beyond > max(2.0, (high - low) * 0.5)
    return "critical" if far or span.minutes() > allowed_minutes else "warning"


def theil_sen(points: Sequence[Point]) -> tuple[float, float]:
    """(slope per minute, share of pairs that agree on its sign). One bad sample cannot tilt it."""
    t = np.array([(p[0] - points[0][0]).total_seconds() / 60 for p in points])
    v = np.array([p[1] for p in points])
    i, j = np.triu_indices(len(points), 1)
    dt = t[j] - t[i]
    keep = dt > 0
    slopes = (v[j] - v[i])[keep] / dt[keep]
    if not len(slopes):
        return 0.0, 0.0
    slope = float(np.median(slopes))
    return slope, float(np.mean(np.sign(slopes) == np.sign(slope)))


def minutes_to_breach(points: Sequence[Point], low: float, high: float, horizon: int) -> float | None:
    """Minutes until the trend crosses a limit, or None if it does not within the horizon.

    A fridge cycles up and down all day. A forecast therefore needs a steady trend (most pairs of
    samples agree on the direction), a visible rise, and a level that is already past the middle.
    """
    if len(points) < 6:
        return None
    newest = points[-1][0]
    window = [p for p in points if newest - p[0] <= timedelta(minutes=45)][-24:]
    if len(window) < 6 or (window[-1][0] - window[0][0]) < timedelta(minutes=8):
        return None
    slope, agreement = theil_sen(window)
    level = median(v for _, v in window[-3:])
    if not low <= level <= high or agreement < 0.85 or abs(slope) < 1e-4:
        return None
    minutes_seen = (window[-1][0] - window[0][0]).total_seconds() / 60
    middle = (low + high) / 2
    if abs(slope) * minutes_seen < (high - low) * 0.12 or (level - middle) * slope < 0:
        return None
    eta = ((high if slope > 0 else low) - level) / slope
    return round(eta, 1) if eta <= horizon else None


def is_spike(points: Sequence[Point]) -> bool:
    """The newest sample jumps away from a calm recent past (door opened, or a loose sensor)."""
    if len(points) < 9:
        return False
    past = np.array([v for _, v in points[-13:-1]])
    centre = float(np.median(past))
    spread = 1.4826 * float(np.median(np.abs(past - centre)))
    return abs(points[-1][1] - centre) > max(2.5, 6 * spread)


def is_stuck(points: Sequence[Point], samples: int = 30) -> bool:
    """Real air temperature always moves a little. A perfectly flat line is a dead sensor."""
    tail = [v for _, v in points[-samples:]]
    return len(tail) == samples and len(set(tail)) == 1


def mean_kinetic_temperature(temperatures: Sequence[float]) -> float | None:
    """One temperature that stands for the thermal stress of the whole trip. Warm periods count
    for more than cold ones, because degradation speeds up with heat."""
    if not len(temperatures):
        return None
    kelvin = np.asarray(temperatures, dtype=float) + 273.15
    mean = float(np.mean(np.exp(-ACTIVATION_OVER_R / kelvin)))
    return round(ACTIVATION_OVER_R / -math.log(mean) - 273.15, 2)


def unusual_points(rows: Sequence[tuple[datetime, float, float | None]], limit: int = 10) -> list[dict]:
    """Samples whose mix of temperature, humidity and their changes does not fit the rest of the
    trip. Finds combinations no single limit catches, such as humidity jumping while temperature
    holds. For a person to look at, never an alert by itself."""
    if len(rows) < 60:
        return []
    from sklearn.ensemble import IsolationForest

    temperature = np.array([r[1] for r in rows], dtype=float)
    humidity = np.array([np.nan if r[2] is None else r[2] for r in rows], dtype=float)
    humidity = np.nan_to_num(
        humidity, nan=float(np.nanmean(humidity)) if np.isfinite(humidity).any() else 0.0
    )
    features = np.column_stack([temperature, humidity, np.gradient(temperature), np.gradient(humidity)])
    forest = IsolationForest(n_estimators=100, random_state=0).fit(features)
    scores = -forest.score_samples(features)
    cutoff = max(0.62, float(np.median(scores) + 6 * np.median(np.abs(scores - np.median(scores)))))
    best = [int(i) for i in np.argsort(scores)[::-1][:limit] if scores[i] > cutoff]
    return [
        {
            "ts": rows[i][0],
            "temperature": rows[i][1],
            "humidity": rows[i][2],
            "score": round(float(scores[i]), 3),
        }
        for i in sorted(best)
    ]
