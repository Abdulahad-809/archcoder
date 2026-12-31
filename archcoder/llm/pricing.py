"""What a request costs, so that a run can stay below a spending limit.

Prices are US dollars per million tokens from DeepSeek's "Models & Pricing" page, read in
December 2026. They change from time to time; the bill on the DeepSeek site is what counts.
"""

from __future__ import annotations

from datetime import datetime, timezone

OFF_PEAK = {"cached": 0.022, "input": 0.66, "output": 1.98}  # deepseek-v4-pro
PEAK_FACTOR = 2


def is_peak(now: datetime | None = None) -> bool:
    """Weekdays 01:00-04:00 and 06:00-10:00 UTC. Chinese public holidays are cheaper than assumed here."""
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return now.weekday() < 5 and (1 <= now.hour < 4 or 6 <= now.hour < 10)


def prices(peak: bool | None = None) -> dict[str, float]:
    factor = PEAK_FACTOR if (is_peak() if peak is None else peak) else 1
    return {name: price * factor / 1_000_000 for name, price in OFF_PEAK.items()}


def cost(prompt: int, cached: int, completion: int, peak: bool | None = None) -> float:
    price = prices(peak)
    return cached * price["cached"] + (prompt - cached) * price["input"] + completion * price["output"]


def affordable_output(money: float, prompt: int, peak: bool | None = None) -> int:
    """How many output tokens fit into `money` if nothing of the prompt comes from the cache."""
    price = prices(peak)
    return max(0, int((money - prompt * price["input"]) / price["output"]))
