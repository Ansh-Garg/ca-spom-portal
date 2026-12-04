"""Anonymous aggregate item analysis for flagging suspicious MCQs."""
from __future__ import annotations

from typing import Any, Dict, List, Sequence

MIN_ITEM_ANALYSIS_SAMPLE: int = 20


def analyze_question_item(
    events: Sequence[Dict[str, Any]],
    correct_option: int,
) -> Dict[str, Any]:
    """Compute item difficulty, distractor counts, and quality flags (never auto-edits keys)."""
    n = len(events)
    if n < MIN_ITEM_ANALYSIS_SAMPLE:
        return {
            "sufficient_data": False,
            "n": n,
            "min_sample": MIN_ITEM_ANALYSIS_SAMPLE,
            "flagged": False,
            "reasons": [],
            "difficulty_index": None,
            "distractor_counts": {},
        }

    counts: Dict[int, int] = {0: 0, 1: 0, 2: 0, 3: 0}
    correct_n = 0
    for ev in events:
        sel = ev.get("selected_option")
        if sel in (0, 1, 2, 3):
            counts[int(sel)] += 1
        if ev.get("is_correct"):
            correct_n += 1

    p_val = round(correct_n / n, 3)
    reasons: List[str] = []

    if p_val < 0.20:
        reasons.append(f"Very low accuracy ({round(p_val * 100)}%) across {n} attempts.")

    for opt_idx, cnt in counts.items():
        if opt_idx == int(correct_option):
            continue
        opt_pct = cnt / n
        if opt_pct > p_val + 0.10:
            reasons.append(
                f"Distractor {chr(65 + opt_idx)} chosen by {round(opt_pct * 100)}% vs {round(p_val * 100)}% for key."
            )
        elif n >= 30 and cnt == 0:
            reasons.append(f"Option {chr(65 + opt_idx)} has 0 selections across {n} attempts.")

    return {
        "sufficient_data": True,
        "n": n,
        "min_sample": MIN_ITEM_ANALYSIS_SAMPLE,
        "flagged": len(reasons) > 0,
        "reasons": reasons,
        "difficulty_index": p_val,
        "distractor_counts": counts,
    }
