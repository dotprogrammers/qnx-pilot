"""The structured data contract shared by the simulator and the guest probe."""

import json
import math
from typing import Any

from .core import PilotError


BIN_UPPER_US = (1, 5, 10, 25, 50, 100, 250, 500)
PROBE_PREFIX = "QNX_PILOT_LATENCY "
STAT_FIELDS = ("min_us", "mean_us", "p50_us", "p90_us", "p99_us", "max_us")


def summarize(offsets_us: list[float], period_us: int) -> dict[str, Any]:
    ordered = sorted(offsets_us)
    samples = len(ordered)
    counts = [0] * (len(BIN_UPPER_US) + 1)
    for offset in offsets_us:
        bucket = next((i for i, upper in enumerate(BIN_UPPER_US) if offset < upper), len(BIN_UPPER_US))
        counts[bucket] += 1
    return {
        "samples": samples, "period_us": period_us,
        "min_us": ordered[0], "mean_us": round(sum(offsets_us) / samples, 3), "max_us": ordered[-1],
        **{f"p{percentile}_us": ordered[(samples * percentile + 99) // 100 - 1]
           for percentile in (50, 90, 99)},
        "histogram": [{"upper_us": upper, "count": count}
                      for upper, count in zip((*BIN_UPPER_US, None), counts)],
    }


def parse_probe(stdout: str, samples: int, period_us: int) -> dict[str, Any]:
    lines = [line.removeprefix(PROBE_PREFIX) for line in stdout.splitlines() if line.startswith(PROBE_PREFIX)]
    try:
        if len(lines) != 1:
            raise ValueError("Expected exactly one ClockCycles probe result line.")
        data = json.loads(lines[0])
        if not isinstance(data, dict) or any(
            type(data[key]) is not int or data[key] != expected
            for key, expected in (("samples", samples), ("period_us", period_us))
        ):
            raise ValueError("Probe response did not match the requested sample count and period.")
        stats = {key: data[key] for key in STAT_FIELDS}
        if not all(type(number) in (float, int) and math.isfinite(number) for number in stats.values()):
            raise ValueError("Probe returned invalid jitter statistics.")
        if not 0 <= stats["min_us"] <= stats["p50_us"] <= stats["p90_us"] <= stats["p99_us"] <= stats["max_us"]:
            raise ValueError("Probe returned inconsistent jitter percentiles.")
        if not stats["min_us"] <= stats["mean_us"] <= stats["max_us"]:
            raise ValueError("Probe returned inconsistent jitter statistics.")
        histogram = data["histogram"]
        if [bucket["upper_us"] for bucket in histogram] != [*BIN_UPPER_US, None]:
            raise ValueError("Probe returned unexpected histogram bounds.")
        counts = [bucket["count"] for bucket in histogram]
        if any(type(count) is not int or count < 0 for count in counts) or sum(counts) != samples:
            raise ValueError("Probe histogram counts do not match its sample count.")
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        raise PilotError("invalid_probe_output", str(exc), stdout=stdout) from exc
    return {
        "samples": samples, "period_us": period_us,
        **stats,
        "histogram": [{"upper_us": upper, "count": count}
                      for upper, count in zip((*BIN_UPPER_US, None), counts)],
    }
