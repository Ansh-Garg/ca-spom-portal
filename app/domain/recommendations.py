"""Pure unified learning-intelligence recommendations (single source of truth).

Derives next-best chapter, question, or revision actions exclusively from the
canonical learner state (`question_state`, `attempt_events`, `daily_stats`,
and `study_revisions`) — never introduces duplicate counters or parallel mastery.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Sequence


def _parse_weightage(val: Any, default: float = 10.0) -> float:
    """Parse numeric or text weightage such as '8 - 10 Marks' -> 9.0."""
    if isinstance(val, (int, float)):
        return float(val) if val > 0 else default
    s = str(val or "").strip()
    if not s:
        return default
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", s)]
    if not nums:
        return default
    return sum(nums[:2]) / min(2, len(nums))


def compute_next_recommendations(
    chapter_signals: Sequence[dict[str, Any]],
    revisions: Sequence[dict[str, Any]] = (),
    learner_totals: dict[str, Any] | None = None,
    active_subject_codes: Sequence[str] | None = None,
    today_iso: str | None = None,
    limit: int = 4,
) -> dict[str, Any]:
    """Rank next-best study actions across Practice, Mistakes, and Revision Planner.

    Args:
        chapter_signals: Per-chapter aggregates derived strictly from `question_state`,
            `attempt_events`, and `mcqs` (keys: `subject_code`, `chapter_code`,
            `chapter_name`, `total_mcqs`, `attempted`, `correct`, `due_count`,
            `needs_practice`, `guess_flagged`, `unseen`, `weightage`).
        revisions: Rows from `study_revisions` (`id`, `subject_code`, `topic_title`,
            `stage`, `due_date`, `status`).
        learner_totals: Single-source-of-truth summary from `question_state` / `daily_stats`.
        active_subject_codes: Optional personalized subject-code allowlist (G1/G2/pending SPOM).
        today_iso: Local ISO date string (`YYYY-MM-DD`).
        limit: Max queued recommendations to return.
    """
    today_s = (today_iso or date.today().isoformat())[:10]
    allow = {str(c).upper() for c in active_subject_codes} if active_subject_codes else None
    candidates: list[dict[str, Any]] = []

    for ch in chapter_signals:
        sc = str(ch.get("subject_code") or "").upper()
        if allow is not None and sc and sc not in allow:
            continue
        code = str(ch.get("chapter_code") or "").strip()
        name = str(ch.get("chapter_name") or code or "Chapter").strip()
        total = max(0, int(ch.get("total_mcqs") or 0))
        if total == 0:
            continue
        attempted = max(0, int(ch.get("attempted") or 0))
        correct = max(0, int(ch.get("correct") or 0))
        due = max(0, int(ch.get("due_count") or 0))
        needs_p = max(0, int(ch.get("needs_practice") or 0))
        guess_n = max(0, int(ch.get("guess_flagged") or 0))
        unseen = max(0, int(ch.get("unseen") if ch.get("unseen") is not None else max(0, total - attempted)))
        weight = _parse_weightage(ch.get("weightage"))
        acc = (correct / attempted) if attempted > 0 else None

        if due > 0:
            # Highest priority: spaced-repetition due items (especially low-confidence / missed)
            score = 120.0 + due * 8.0 + guess_n * 5.0 + needs_p * 4.0 + min(20.0, weight * 0.5)
            reason = f"{due} due review" if due == 1 else f"{due} due reviews"
            if guess_n > 0:
                reason += f" · {guess_n} low-confidence"
            candidates.append({
                "kind": "due_review",
                "priority_score": round(score, 2),
                "subject_code": sc,
                "chapter_code": code,
                "chapter_name": name,
                "title": name,
                "reason": reason,
                "target_count": min(10, max(5, due)),
                "action_tab": "mistakes" if needs_p > 0 else "practice",
                "action_label": "Review due",
            })
        elif needs_p > 0 or (acc is not None and acc < 0.7):
            err_rate = 1.0 - (acc if acc is not None else 0.5)
            score = 85.0 + err_rate * 35.0 + needs_p * 4.0 + guess_n * 3.0 + min(15.0, weight * 0.4)
            pct = f"{round(acc * 100)}%" if acc is not None else "low"
            candidates.append({
                "kind": "weak_chapter",
                "priority_score": round(score, 2),
                "subject_code": sc,
                "chapter_code": code,
                "chapter_name": name,
                "title": name,
                "reason": f"{pct} accuracy · {needs_p} weak",
                "target_count": min(10, max(5, needs_p + 3)),
                "action_tab": "practice",
                "action_label": "Drill chapter",
            })
        elif unseen > 0:
            score = 35.0 + min(25.0, weight * 0.8) + min(15.0, unseen * 0.4)
            candidates.append({
                "kind": "unseen_chapter",
                "priority_score": round(score, 2),
                "subject_code": sc,
                "chapter_code": code,
                "chapter_name": name,
                "title": name,
                "reason": f"{unseen} unseen MCQs",
                "target_count": min(10, unseen),
                "action_tab": "practice",
                "action_label": "Start drill",
            })

    revisions_due = 0
    for rev in revisions:
        if str(rev.get("status") or "").lower() == "completed":
            continue
        sc = str(rev.get("subject_code") or "").upper()
        if allow is not None and sc and sc not in allow:
            continue
        due_d = str(rev.get("due_date") or "")[:10]
        if due_d and due_d <= today_s:
            revisions_due += 1
            overdue_days = 0
            try:
                overdue_days = max(0, (date.fromisoformat(today_s) - date.fromisoformat(due_d)).days)
            except ValueError:
                overdue_days = 0
            stage = int(rev.get("stage") or 1)
            score = 105.0 + overdue_days * 4.0 + stage * 3.0
            candidates.append({
                "kind": "revision",
                "priority_score": round(score, 2),
                "subject_code": sc,
                "chapter_code": "",
                "chapter_name": "",
                "revision_id": rev.get("id"),
                "title": str(rev.get("topic_title") or "Revision topic"),
                "reason": f"R{stage} due" + (f" · {overdue_days}d overdue" if overdue_days > 0 else " today"),
                "target_count": 1,
                "action_tab": "revisions",
                "action_label": "Revise now",
            })

    candidates.sort(key=lambda c: (-c["priority_score"], c["title"].lower()))
    queue = candidates[:max(1, int(limit or 4))]

    totals = dict(learner_totals or {})
    totals["revisions_due"] = revisions_due

    return {
        "next_action": queue[0] if queue else None,
        "queue": queue,
        "learner_state": totals,
    }
