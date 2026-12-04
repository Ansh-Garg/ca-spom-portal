"""Exam scoring rules (0 negative marking, 50% passing threshold)."""
from __future__ import annotations

from typing import Any, Dict, Iterable

PASS_THRESHOLD_RATIO: float = 0.50


def score_mock_responses(items: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Score evaluated mock items deterministically."""
    total_q = 0
    attempted = 0
    correct = 0
    incorrect = 0
    score = 0.0
    max_marks = 0.0
    for it in items:
        total_q += 1
        marks = float(it.get("marks", 2) or 2)
        max_marks += marks
        if it.get("is_attempted"):
            attempted += 1
            if it.get("is_correct"):
                correct += 1
                score += marks
            else:
                incorrect += 1
    pct = round((score / max_marks * 100.0), 2) if max_marks > 0 else 0.0
    passed = bool(score >= (max_marks * PASS_THRESHOLD_RATIO)) if max_marks > 0 else False
    return {
        "total_questions": total_q,
        "attempted": attempted,
        "unattempted": total_q - attempted,
        "correct": correct,
        "incorrect": incorrect,
        "score": round(score, 1),
        "max_marks": round(max_marks, 1),
        "percentage": pct,
        "passed": passed,
    }
