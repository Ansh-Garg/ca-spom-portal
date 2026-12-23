"""Canonical mastery & spaced-repetition rules (single source of truth)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional, Sequence

SPACED_REPETITION_DAYS: tuple[int, ...] = (1, 3, 7, 21)
MASTERY_STREAK_THRESHOLD: int = 3


def compute_mastery(
    correct_streak: int,
    last_result: Optional[str],
    last_confidence: Optional[str] = None,
) -> str:
    """Return canonical mastery state: 'mastered', 'learning', or 'needs_practice'.

    Why: A lucky 'Guess' must never promote a question to 'mastered' or push its
    spaced-repetition review out by weeks.
    """
    streak = int(correct_streak or 0)
    conf = last_confidence or ""
    if last_result == "incorrect" or streak == 0:
        return "needs_practice"
    if conf == "Guess":
        return "needs_practice"
    if streak >= MASTERY_STREAK_THRESHOLD:
        return "mastered"
    return "learning"


def next_review_due(
    new_streak: int,
    is_correct: bool,
    confidence: Optional[str] = None,
    now: Optional[datetime] = None,
    intervals: Sequence[int] = SPACED_REPETITION_DAYS,
) -> str:
    """Compute UTC timestamp string for next spaced-repetition review."""
    base = now or datetime.now(timezone.utc).replace(tzinfo=None)
    if not is_correct or confidence == "Guess":
        days = intervals[0] if intervals else 1
    else:
        idx = min(max(0, int(new_streak) - 1), len(intervals) - 1)
        days = intervals[idx]
    return (base + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
