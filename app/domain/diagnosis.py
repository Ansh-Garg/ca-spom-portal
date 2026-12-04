"""Weak-area cause diagnosis and highest-impact study prioritisation."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence

CAUSE_LABELS: Dict[str, str] = {
    "concept_gap": "Concept gap",
    "careless": "Careless / hasty reading",
    "time_pressure": "Time pressure",
    "trap": "Distractor trap / statutory exception",
    "on_track": "On track",
}

CAUSE_ACTIONS: Dict[str, str] = {
    "concept_gap": "Revise the chapter summary and statutory limits in the Handbook before drilling again.",
    "careless": "Slow down on qualifiers (for example, 'not', 'except', 'within') and verify options before locking.",
    "time_pressure": "Practise 10-question timed sets targeting under 60 seconds per MCQ.",
    "trap": "Review the Mistakes Book explanations for numerical thresholds and provisos.",
    "on_track": "Keep scheduled spaced-repetition reviews current.",
}


def diagnose_weak_cause(
    attempts: Sequence[Dict[str, Any]],
    typical_time_sec: float = 60.0,
) -> Dict[str, Any]:
    """Classify the primary cause of errors from attempt history."""
    n = len(attempts)
    if n == 0:
        return {
            "cause": "on_track",
            "label": CAUSE_LABELS["on_track"],
            "confidence": "low",
            "evidence": "No attempts recorded yet.",
            "action": "Start a 10-question diagnostic set.",
            "sample_size": 0,
        }

    wrong = [a for a in attempts if not a.get("is_correct")]
    accuracy = (n - len(wrong)) / n
    typ = max(10.0, float(typical_time_sec or 60.0))

    if not wrong and accuracy >= 0.8:
        return {
            "cause": "on_track",
            "label": CAUSE_LABELS["on_track"],
            "confidence": "high" if n >= 10 else "medium",
            "evidence": f"{round(accuracy * 100)}% accuracy across {n} attempts.",
            "action": CAUSE_ACTIONS["on_track"],
            "sample_size": n,
        }

    wrong_times = [float(a.get("time_taken_sec") or typ) for a in wrong]
    avg_wrong_time = sum(wrong_times) / max(1, len(wrong_times))
    sure_fast_wrong = sum(
        1
        for a in wrong
        if (a.get("confidence") or "") == "Sure" and float(a.get("time_taken_sec") or typ) <= 0.85 * typ
    )
    guess_or_unsure = sum(1 for a in attempts if (a.get("confidence") or "") in ("Guess", "Unsure"))

    if len(wrong) >= 2 and avg_wrong_time > 1.35 * typ:
        cause = "time_pressure"
        evidence = f"Average time on missed items is {round(avg_wrong_time)}s vs {round(typ)}s target."
    elif len(wrong) >= 2 and (sure_fast_wrong / len(wrong)) >= 0.35:
        cause = "careless"
        evidence = f"{sure_fast_wrong} of {len(wrong)} missed items were answered quickly as 'Sure'."
    elif (guess_or_unsure / n) >= 0.40 and accuracy >= 0.45:
        cause = "trap"
        evidence = f"{guess_or_unsure} of {n} attempts were marked Guess or Unsure."
    else:
        cause = "concept_gap"
        evidence = f"{round(accuracy * 100)}% accuracy across {n} attempts."

    return {
        "cause": cause,
        "label": CAUSE_LABELS[cause],
        "confidence": "high" if n >= 10 else ("medium" if n >= 5 else "low"),
        "evidence": evidence,
        "action": CAUSE_ACTIONS[cause],
        "sample_size": n,
    }


def rank_needle_movers(
    chapter_stats: Sequence[Dict[str, Any]],
    exam_weight_map: Optional[Dict[str, float]] = None,
    limit: int = 3,
) -> List[Dict[str, Any]]:
    """Rank chapters by expected marks gained per hour of focused revision."""
    weights = exam_weight_map or {}
    scored: List[Dict[str, Any]] = []

    for ch in chapter_stats:
        name = str(ch.get("chapter") or "").strip()
        if not name:
            continue
        total = max(1, int(ch.get("total_questions") or 1))
        attempted = max(0, int(ch.get("attempted") or 0))
        correct = max(0, int(ch.get("correct") or 0))
        due = max(0, int(ch.get("due_count") or 0))
        unseen = max(0, total - attempted)
        acc = (correct / attempted) if attempted > 0 else 0.45
        if acc >= 0.92 and due == 0 and unseen == 0:
            continue

        weight = float(weights.get(name) or ch.get("weight") or 10.0)
        remaining_items = max(1, unseen + due + max(0, attempted - correct))
        est_hours = max(0.5, round((remaining_items * 1.5) / 60.0, 1))
        expected_gain = round(weight * max(0.05, 1.0 - acc), 1)
        priority_score = round((expected_gain * math.sqrt(remaining_items)) / est_hours, 2)

        scored.append({
            "chapter": name,
            "expected_marks_gain": expected_gain,
            "est_hours": est_hours,
            "current_accuracy_pct": round(acc * 100, 1) if attempted > 0 else None,
            "attempted": attempted,
            "total_questions": total,
            "remaining_items": remaining_items,
            "priority_score": priority_score,
            "explanation": (
                f"Weight ~{round(weight)} marks; "
                + (f"{round(acc * 100)}% accuracy on {attempted} attempted" if attempted > 0 else "not yet attempted")
                + f" ({remaining_items} items to review or learn)."
            ),
        })

    scored.sort(key=lambda x: (-x["priority_score"], -x["expected_marks_gain"], x["chapter"]))
    return scored[: max(1, int(limit))]
