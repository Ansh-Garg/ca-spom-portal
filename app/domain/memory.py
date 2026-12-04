"""Explainable FSRS/SM-2-inspired memory model for spaced repetition."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import random
from typing import Any, Dict, List, Optional

MIN_STABILITY_DAYS: float = 0.5
MAX_STABILITY_DAYS: float = 180.0
DEFAULT_STABILITY_DAYS: float = 1.0
DEFAULT_DIFFICULTY: float = 0.5
DESIRED_RETENTION: float = 0.90


def compute_retrievability(stability_days: float, elapsed_days: float) -> float:
    """Power-law forgetting curve (FSRS-4.5): R=0.9 when elapsed == stability."""
    s = max(MIN_STABILITY_DAYS, float(stability_days or DEFAULT_STABILITY_DAYS))
    t = max(0.0, float(elapsed_days or 0.0))
    if t == 0.0:
        return 1.0
    r = (1.0 + t / (9.0 * s)) ** -1.0
    return round(max(0.0, min(1.0, r)), 4)


def update_memory_state(
    stability_days: Optional[float],
    difficulty: Optional[float],
    is_correct: bool,
    confidence: Optional[str] = None,
    time_taken_sec: Optional[float] = None,
    typical_time_sec: float = 60.0,
    elapsed_days: float = 0.0,
    now: Optional[datetime] = None,
    desired_retention: float = DESIRED_RETENTION,
) -> Dict[str, Any]:
    """Update per-question memory state from an attempt and return next due date."""
    s = max(MIN_STABILITY_DAYS, float(stability_days or DEFAULT_STABILITY_DAYS))
    d = max(0.1, min(1.0, float(difficulty if difficulty is not None else DEFAULT_DIFFICULTY)))
    t_sec = max(1.0, float(time_taken_sec or typical_time_sec or 60.0))
    typ = max(10.0, float(typical_time_sec or 60.0))
    conf = (confidence or "Sure").strip()
    r_now = compute_retrievability(s, elapsed_days)

    if not is_correct:
        new_s = max(MIN_STABILITY_DAYS, round(s * 0.35, 3))
        new_d = min(1.0, round(d + 0.15, 3))
        interval_days = 1
        reason = "Incorrect answer resets interval to 1 day and increases item difficulty."
    elif conf == "Guess":
        new_s = max(MIN_STABILITY_DAYS, min(1.5, round(s * 1.05, 3)))
        new_d = min(1.0, round(d + 0.05, 3))
        interval_days = 1
        reason = "Marked as Guess: kept at 1-day review until recalled with confidence."
    else:
        speed_ratio = t_sec / typ
        speed_factor = 1.12 if speed_ratio <= 0.9 else (0.85 if speed_ratio > 2.0 else 1.0)
        spacing_bonus = 1.0 + max(0.0, (0.95 - r_now)) * 0.6
        if conf == "Unsure":
            growth = (1.35 + (1.0 - d) * 0.4) * speed_factor * spacing_bonus
            new_d = max(0.1, min(1.0, round(d + 0.02, 3)))
            reason = "Correct with Unsure confidence: moderate interval growth."
        else:
            growth = (1.9 + (1.0 - d) * 0.8) * speed_factor * spacing_bonus
            new_d = max(0.1, round(d - 0.06, 3))
            reason = "Confident recall: stability increased based on difficulty and response speed."
        new_s = max(MIN_STABILITY_DAYS, min(MAX_STABILITY_DAYS, round(s * growth, 3)))
        ret = max(0.75, min(0.97, float(desired_retention or DESIRED_RETENTION)))
        raw_days = new_s * (9.0 * (1.0 / ret - 1.0))
        interval_days = max(1, min(int(MAX_STABILITY_DAYS), int(round(raw_days))))

    base = now or datetime.now(timezone.utc).replace(tzinfo=None)
    next_due = (base + timedelta(days=interval_days)).strftime("%Y-%m-%d %H:%M:%S")
    return {
        "stability": new_s,
        "difficulty": new_d,
        "retrievability": r_now,
        "interval_days": interval_days,
        "next_due": next_due,
        "explanation": reason,
    }


def simulate_memory_vs_fixed(
    num_questions: int = 60,
    horizon_days: int = 45,
    seed: int = 42,
) -> Dict[str, Any]:
    """Simulate a synthetic learner to compare adaptive memory scheduling vs fixed (1,3,7,21)."""
    rng = random.Random(seed)
    fixed_intervals = (1, 3, 7, 21)
    item_difficulties = [rng.uniform(0.2, 0.9) for _ in range(num_questions)]

    def _run(adaptive: bool) -> Dict[str, float]:
        local_rng = random.Random(seed + 100)
        true_s = [max(0.7, 2.2 - d * 1.5) for d in item_difficulties]
        last_seen = [0 for _ in range(num_questions)]
        due_day = [1 for _ in range(num_questions)]
        est_s = [1.0 for _ in range(num_questions)]
        est_d = [0.5 for _ in range(num_questions)]
        streaks = [0 for _ in range(num_questions)]
        total_reviews = 0

        for day in range(1, horizon_days + 1):
            for idx in range(num_questions):
                if due_day[idx] > day:
                    continue
                total_reviews += 1
                elapsed = max(1, day - last_seen[idx])
                p_recall = compute_retrievability(true_s[idx], float(elapsed))
                recalled = local_rng.random() < p_recall
                last_seen[idx] = day

                if recalled:
                    true_s[idx] = min(180.0, true_s[idx] * (1.8 + (1.0 - item_difficulties[idx]) * 0.7))
                    conf = "Sure" if p_recall > 0.78 else ("Unsure" if p_recall > 0.55 else "Guess")
                    streaks[idx] += 1
                else:
                    true_s[idx] = max(0.6, true_s[idx] * 0.45)
                    conf = "Unsure"
                    streaks[idx] = 0

                if adaptive:
                    res = update_memory_state(
                        est_s[idx],
                        est_d[idx],
                        recalled,
                        confidence=conf,
                        time_taken_sec=40.0 if recalled else 90.0,
                        typical_time_sec=60.0,
                        elapsed_days=float(elapsed),
                    )
                    est_s[idx] = res["stability"]
                    est_d[idx] = res["difficulty"]
                    due_day[idx] = day + res["interval_days"]
                else:
                    if not recalled:
                        due_day[idx] = day + 1
                    else:
                        step = min(max(0, streaks[idx] - 1), len(fixed_intervals) - 1)
                        due_day[idx] = day + fixed_intervals[step]

        final_r = [
            compute_retrievability(true_s[i], float(max(0, horizon_days - last_seen[i])))
            for i in range(num_questions)
        ]
        mean_r = sum(final_r) / len(final_r)
        efficiency = (mean_r * num_questions) / max(1, total_reviews)
        return {
            "mean_retention": round(mean_r, 4),
            "total_reviews": float(total_reviews),
            "retention_per_review": round(efficiency, 4),
        }

    adaptive_res = _run(True)
    fixed_res = _run(False)
    return {
        "adaptive": adaptive_res,
        "fixed": fixed_res,
        "adaptive_beats_fixed": (
            adaptive_res["retention_per_review"] > fixed_res["retention_per_review"]
            and adaptive_res["mean_retention"] >= 0.90
        ),
    }
