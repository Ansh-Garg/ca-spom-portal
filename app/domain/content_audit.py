"""Pure academic content quality & review gate logic (Phase 4)."""
from __future__ import annotations

from typing import Any

VALID_REVIEW_STATUSES = ("draft", "needs_review", "approved", "rejected")

BOILERPLATE_MARKERS: tuple[str, ...] = (
    "conforms to the statutory",
    "is not applicable here",
    "does not align with",
    "incorrect option",
    "wrong option",
    "not the correct",
    "dummy explanation",
)


def normalize_review_status(raw: Any) -> str:
    s = str(raw or "").strip().lower()
    if s in ("approved", "verified"):
        return "approved"
    if s in ("rejected", "flagged"):
        return "rejected"
    if s == "draft":
        return "draft"
    # Legacy 'Reviewed' items stay in needs_review until explicitly verified against all gates
    return "needs_review"


def is_boilerplate_reason(text: str) -> bool:
    low = text.strip().lower()
    if not low:
        return False
    return any(m in low for m in BOILERPLATE_MARKERS)


def audit_mcq(row: dict[str, Any]) -> dict[str, Any]:
    """Audit one MCQ for answer key, explanation, distractor reasons, source, and chapter mapping."""
    issues: list[str] = []
    score = 100

    key = str(row.get("correct_option") or "").strip().upper()
    if key not in ("A", "B", "C", "D"):
        issues.append("invalid_answer_key")
        score -= 40
    elif not str(row.get(f"option_{key.lower()}") or "").strip():
        issues.append("empty_correct_option_text")
        score -= 40

    for opt in ("A", "B", "C", "D"):
        if not str(row.get(f"option_{opt.lower()}") or "").strip():
            issues.append(f"empty_option_{opt}")
            score -= 10

    expl = str(row.get("explanation") or "").strip()
    if not expl:
        issues.append("missing_explanation")
        score -= 25
    elif len(expl) < 40:
        issues.append("short_explanation")
        score -= 10

    missing_distractors: list[str] = []
    boilerplate_distractors: list[str] = []
    for opt in ("A", "B", "C", "D"):
        if opt == key:
            continue
        reason = str(row.get(f"why_incorrect_{opt.lower()}") or "").strip()
        if not reason:
            missing_distractors.append(opt)
            score -= 10
        elif is_boilerplate_reason(reason):
            boilerplate_distractors.append(opt)
            score -= 6

    if missing_distractors:
        issues.append(f"missing_distractors:{','.join(missing_distractors)}")
    if boilerplate_distractors:
        issues.append(f"boilerplate_distractors:{','.join(boilerplate_distractors)}")

    has_source_ref = bool(str(row.get("source_url_or_ref") or "").strip() or str(row.get("section_ref") or "").strip())
    if not has_source_ref:
        issues.append("missing_source_ref")
        score -= 8

    has_chapter_map = bool(row.get("chapter_id")) and bool(str(row.get("chapter_code") or "").strip())
    if not has_chapter_map:
        issues.append("missing_chapter_mapping")
        score -= 10

    blocking = (
        "invalid_answer_key" in issues
        or "empty_correct_option_text" in issues
        or "missing_explanation" in issues
        or "short_explanation" in issues
        or bool(missing_distractors)
        or bool(boilerplate_distractors)
        or "missing_chapter_mapping" in issues
    )

    return {
        "id": row.get("id"),
        "set_name": row.get("set_name"),
        "chapter_code": row.get("chapter_code"),
        "review_status": normalize_review_status(row.get("review_status")),
        "raw_review_status": row.get("review_status"),
        "quality_score": max(0, min(100, score)),
        "issues": issues,
        "missing_distractors": missing_distractors,
        "boilerplate_distractors": boilerplate_distractors,
        "has_source_ref": has_source_ref,
        "has_chapter_map": has_chapter_map,
        "can_approve": not blocking,
    }


def summarize_content_audit(rows: list[dict[str, Any]]) -> dict[str, Any]:
    audits = [audit_mcq(r) for r in rows]
    total = len(audits)
    by_status = {"approved": 0, "needs_review": 0, "draft": 0, "rejected": 0}
    missing_dist_ids: list[int] = []
    short_expl_ids: list[int] = []
    missing_src_ids: list[int] = []
    missing_ch_ids: list[int] = []
    bad_key_ids: list[int] = []
    boiler_ids: list[int] = []
    approvable = 0

    for a in audits:
        st = a["review_status"]
        by_status[st] = by_status.get(st, 0) + 1
        if a["can_approve"]:
            approvable += 1
        if a["missing_distractors"]:
            missing_dist_ids.append(a["id"])
        if a["boilerplate_distractors"]:
            boiler_ids.append(a["id"])
        if "short_explanation" in a["issues"] or "missing_explanation" in a["issues"]:
            short_expl_ids.append(a["id"])
        if not a["has_source_ref"]:
            missing_src_ids.append(a["id"])
        if not a["has_chapter_map"]:
            missing_ch_ids.append(a["id"])
        if "invalid_answer_key" in a["issues"] or "empty_correct_option_text" in a["issues"]:
            bad_key_ids.append(a["id"])

    return {
        "total": total,
        "by_status": by_status,
        "approvable": approvable,
        "bad_key_count": len(bad_key_ids),
        "missing_distractors_count": len(missing_dist_ids),
        "boilerplate_distractors_count": len(boiler_ids),
        "short_explanation_count": len(short_expl_ids),
        "missing_source_ref_count": len(missing_src_ids),
        "missing_chapter_map_count": len(missing_ch_ids),
        "avg_quality_score": round(sum(a["quality_score"] for a in audits) / max(1, total), 1),
        "sample_missing_distractors": missing_dist_ids[:30],
        "sample_short_explanation": short_expl_ids[:30],
        "sample_missing_chapter_map": missing_ch_ids[:30],
        "sample_boilerplate": boiler_ids[:30],
        "bad_key_ids": bad_key_ids,
    }
