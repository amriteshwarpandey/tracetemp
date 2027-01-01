import random
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.analysis import (
    classify,
    find_spans,
    is_spike,
    is_stuck,
    mean_kinetic_temperature,
    minutes_to_breach,
    severity,
    unusual_points,
)

T0 = datetime(2026, 1, 1, 10, tzinfo=UTC)


def at(minute):
    return T0 + timedelta(minutes=minute)


def series(*values, step=5):
    return [(at(i * step), v) for i, v in enumerate(values)]


def test_the_example_from_the_readme():
    assert [classify(v, 2, 8) for v in (4.2, 5.1, 7.5, 9.2)] == ["normal", "normal", "warning", "critical"]
    assert classify(2.0, 2, 8) == "warning" and classify(1.9, 2, 8) == "critical"


def test_spans():
    spans = find_spans(series(5, 9, 10, 7, 1, 1.5, 9), 2, 8)
    assert [(s.direction, s.peak_c, s.minutes()) for s in spans] == [
        ("high", 10, 10),
        ("low", 1, 10),
        ("high", 9, 0),
    ]
    assert spans[0].ended_at == at(15)
    assert spans[2].ended_at is None
    assert find_spans([], 2, 8) == []


@pytest.mark.parametrize(
    ("values", "expected"), [((9, 9, 5), "warning"), ((9,) * 8, "critical"), ((12, 5), "critical")]
)
def test_severity(values, expected):
    assert severity(find_spans(series(*values), 2, 8)[0], 2, 8, allowed_minutes=30) == expected


def test_forecast():
    warming = series(5.0, 5.3, 5.6, 5.9, 6.2, 6.5, 6.8, step=5)
    assert minutes_to_breach(warming, 2, 8, 30) == pytest.approx(25, abs=5)
    assert minutes_to_breach(series(*[5.0, 5.2] * 10), 2, 8, 30) is None  # compressor cycle
    assert minutes_to_breach(series(7.0, 6.7, 6.4, 6.1, 5.8, 5.5, 5.2), 2, 8, 30) is None  # recovering
    assert minutes_to_breach(series(5, 5.3), 2, 8, 30) is None
    one_bad_sample = [*warming[:3], (at(15), 1.0), *warming[4:]]
    assert minutes_to_breach(one_bad_sample, 2, 8, 30) is not None


def test_forecast_quality_does_not_get_worse():
    sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
    from evaluate import evaluate

    result = evaluate(trips=15)
    assert result["failures_forecast"] >= 0.9
    assert result["median_lead_minutes"] >= 10
    assert result["false_alarm_trips"] <= 0.2


def test_spike_and_stuck():
    calm = [5 + 0.1 * (i % 3) for i in range(12)]
    assert is_spike(series(*calm, 11))
    assert not is_spike(series(*calm, 5.3))
    assert is_stuck(series(*[5.0] * 30))
    assert not is_stuck(series(*[5.0] * 29, 5.1))
    assert not is_stuck(series(*[5.0] * 10))


def test_mean_kinetic_temperature():
    assert mean_kinetic_temperature([5.0] * 10) == pytest.approx(5.0, abs=0.01)
    mixed = mean_kinetic_temperature([5.0] * 5 + [25.0] * 5)
    assert 15 < mixed < 25  # above the plain average of 15, because heat counts for more
    assert mean_kinetic_temperature([]) is None


def test_unusual_points_finds_the_odd_combination():
    rng = random.Random(2)
    rows = [(at(i), 5 + rng.gauss(0, 0.2), 48 + rng.gauss(0, 1)) for i in range(200)]
    rows[120] = (at(120), 5.1, 95.0)  # temperature is fine, humidity is not
    assert at(120) in {p["ts"] for p in unusual_points(rows)}
    assert unusual_points(rows[:20]) == []
