"""Readiness / passing probability estimate & study-plan calculations."""
from __future__ import annotations

from typing import Any, Dict, Optional

MIN_READINESS_ATTEMPTS: int = 10


def compute_readiness_estimate(
    attempted_count: int,
    correct_count: int,
    total_bank_size: int,
) -> Dict[str, Any]:
    """Compute passing probability estimate (requires >= 10 attempts)."""
    att_n = max(0, int(attempted_count or 0))
    ok_n = max(0, int(correct_count or 0))
    total_n = max(1, int(total_bank_size or 1))
    if att_n < MIN_READINESS_ATTEMPTS:
        return {
            "sufficient_data": False,
            "label": "Not enough data yet",
            "probability_pct": None,
            "attempts_needed": MIN_READINESS_ATTEMPTS - att_n,
            "is_estimate": True,
            "method": "Estimated from 75% question accuracy + 25% syllabus coverage once at least 10 questions are answered.",
        }
    acc = min(1.0, ok_n / att_n)
    cov = min(1.0, att_n / total_n)
    prob = round(min(99.0, max(5.0, (acc * 75.0 + cov * 25.0))), 1)
    return {
        "sufficient_data": True,
        "label": f"{prob}% (Estimate)",
        "probability_pct": prob,
        "attempts_needed": 0,
        "is_estimate": True,
        "method": "Estimated from 75% question accuracy + 25% syllabus coverage.",
    }


def compute_recommended_daily(
    unseen_count: int,
    due_count: int,
    days_left: Optional[int],
    fallback_goal: int = 20,
) -> int:
    """Compute daily question target to cover unseen & due questions before exam date."""
    if days_left is None:
        return max(5, int(fallback_goal or 20))
    d_left = max(1, int(days_left))
    remaining = max(0, int(unseen_count) + int(due_count))
    return max(5, min(150, (remaining + d_left - 1) // d_left))


def compute_heatmap_mode(days_left: Optional[int]) -> Dict[str, Any]:
    """Map server-computed days_left to heatmap/countdown display mode."""
    if days_left is None:
        return {
            "mode": "onboarding",
            "window_days": 0,
            "label": "Set your exam date to track consistency",
            "show_heatmap": False,
        }
    d = int(days_left)
    if d < 0:
        return {
            "mode": "passed",
            "window_days": 0,
            "label": "Exam passed / set next attempt",
            "show_heatmap": False,
        }
    if d <= 14:
        return {
            "mode": "countdown",
            "window_days": 0,
            "label": f"{d} days left",
            "show_heatmap": False,
        }
    if d <= 45:
        w = min(90, d)
        return {
            "mode": "windowed",
            "window_days": w,
            "label": f"Last {w} days",
            "show_heatmap": True,
        }
    return {
        "mode": "full",
        "window_days": 90,
        "label": "Last 90 days",
        "show_heatmap": True,
    }
