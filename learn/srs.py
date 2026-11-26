"""Shared spaced-repetition step for cards and gaps."""

from __future__ import annotations


def next_state(interval: int, ease: float, grade: int) -> tuple[int, float]:
    """grade: 0 again, 1 hard, 2 good, 3 easy. Returns (interval_days, ease)."""
    ease = float(ease)
    interval = int(interval)
    if grade <= 0:
        return 0, round(max(1.3, ease - 0.2), 2)
    ease = max(1.3, min(3.2, ease + (0.15 if grade == 3 else -0.15 if grade == 1 else 0)))
    if interval == 0:
        interval = 1
    else:
        interval = max(1, round(interval * ease * (0.6 if grade == 1 else 1.0)))
    return interval, round(ease, 2)
