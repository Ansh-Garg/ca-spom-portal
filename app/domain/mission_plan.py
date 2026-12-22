"""Pure domain logic for the CA Final Mission Countdown & 4-stage milestone journey.

Design rules:
- Time elapsed is strictly date-based (prep_start_date -> today -> exam_date),
  completely independent from syllabus completion or milestone status.
- Default milestone target dates are calculated backwards from exam_date to
  protect adequate revision and mock-test consolidation windows.
- Existing user-defined milestone titles, dates, notes, and completion states
  always take priority over generated defaults.
- Milestones are NEVER automatically marked completed when target_date passes;
  they surface as "overdue" instead.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

MILESTONE_DEFS: tuple[dict[str, str], ...] = (
    {
        "id": "syllabus",
        "num": "01",
        "title": "Syllabus Completion",
        "short_title": "Syllabus",
        "description": "Completion of the first full syllabus coverage.",
    },
    {
        "id": "revision_1",
        "num": "02",
        "title": "First Revision",
        "short_title": "First Revision",
        "description": "First comprehensive revision of all six CA Final papers.",
    },
    {
        "id": "revision_2",
        "num": "03",
        "title": "Second Revision",
        "short_title": "Second Revision",
        "description": "Second revision, focusing on retention, important concepts and exam-oriented practice.",
    },
    {
        "id": "mocks",
        "num": "04",
        "title": "Mock Tests & Final Preparation",
        "short_title": "Mock Tests",
        "description": "Full-length mock examinations, answer-writing practice and final consolidation.",
    },
)

MILESTONE_IDS = tuple(m["id"] for m in MILESTONE_DEFS)
_DEF_BY_ID = {m["id"]: m for m in MILESTONE_DEFS}


def _parse_iso(raw: Any) -> date | None:
    s = str(raw or "").strip()[:10]
    if not s:
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def _clamp(val: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, val))


def _clean_text(val: Any, max_len: int) -> str:
    return str(val or "").strip()[:max_len]


def generate_default_milestones(
    exam_date_iso: str | None,
    today_iso: str | None = None,
) -> list[dict[str, Any]]:
    """Generate realistic backwards CA Final milestone target dates from exam_date.

    Anchors remaining time to today_iso so newly suggested defaults do not begin
    already overdue. Keeps dates strictly monotonic and <= exam_date - 1 day.
    """
    today = _parse_iso(today_iso) or date.today()
    exam = _parse_iso(exam_date_iso)

    if not exam:
        return [
            {
                "id": d["id"],
                "num": d["num"],
                "title": d["title"],
                "short_title": d["short_title"],
                "description": d["description"],
                "target_date": "",
                "completed": False,
                "completed_at": None,
                "notes": "",
            }
            for d in MILESTONE_DEFS
        ]

    span = (exam - today).days
    if span <= 1:
        dates = [exam, exam, exam, exam]
    elif span >= 45:
        final_end = exam - timedelta(days=1)
        mock_days = _clamp(round(span * 0.14), 14, 24)
        rev2_days = _clamp(round(span * 0.17), 12, 35)
        rev1_days = _clamp(round(span * 0.25), 14, 48)

        d4 = final_end
        d3 = exam - timedelta(days=mock_days)
        d2 = d3 - timedelta(days=rev2_days)
        d1 = d2 - timedelta(days=rev1_days)

        # Ensure dates remain >= today and strictly ordered
        if d1 < today:
            d1 = today + timedelta(days=max(1, round(span * 0.35)))
        if d2 < d1:
            d2 = d1
        if d3 < d2:
            d3 = d2
        if d4 < d3:
            d4 = d3
        dates = [min(d, final_end) for d in (d1, d2, d3, d4)]
    else:
        final_end = exam - timedelta(days=1)
        d1 = min(final_end, today + timedelta(days=round(span * 0.40)))
        d2 = min(final_end, max(d1, today + timedelta(days=round(span * 0.68))))
        d3 = min(final_end, max(d2, today + timedelta(days=round(span * 0.86))))
        d4 = final_end
        dates = [d1, d2, d3, d4]

    out: list[dict[str, Any]] = []
    for d, dt in zip(MILESTONE_DEFS, dates):
        out.append({
            "id": d["id"],
            "num": d["num"],
            "title": d["title"],
            "short_title": d["short_title"],
            "description": d["description"],
            "target_date": dt.isoformat(),
            "completed": False,
            "completed_at": None,
            "notes": "",
        })
    return out


def infer_prep_start_date(
    saved_start_iso: str | None,
    earliest_activity_iso: str | None,
    exam_date_iso: str | None,
    today_iso: str | None = None,
) -> str:
    """Resolve preparation start date: explicit user date > earliest activity > today."""
    today = _parse_iso(today_iso) or date.today()
    exam = _parse_iso(exam_date_iso)

    saved = _parse_iso(saved_start_iso)
    if saved:
        return saved.isoformat()

    earliest = _parse_iso(earliest_activity_iso)
    if earliest and earliest <= today:
        if not exam or (exam - earliest).days <= 540:
            return earliest.isoformat()

    return today.isoformat()


def compute_elapsed_time(
    prep_start_iso: str | None,
    exam_date_iso: str | None,
    today_iso: str | None = None,
) -> dict[str, Any]:
    """Compute strictly time-based preparation window progress (NOT syllabus completion)."""
    today = _parse_iso(today_iso) or date.today()
    start = _parse_iso(prep_start_iso) or today
    exam = _parse_iso(exam_date_iso)

    if not exam:
        return {
            "configured": False,
            "prep_start_date": start.isoformat(),
            "exam_date": None,
            "total_days": 0,
            "elapsed_days": 0,
            "remaining_days": None,
            "elapsed_pct": 0,
        }

    if start >= exam:
        elapsed_pct = 100 if today >= exam else 0
        return {
            "configured": True,
            "prep_start_date": start.isoformat(),
            "exam_date": exam.isoformat(),
            "total_days": 0,
            "elapsed_days": 0,
            "remaining_days": (exam - today).days,
            "elapsed_pct": elapsed_pct,
        }

    total_days = (exam - start).days
    raw_elapsed = (today - start).days
    elapsed_days = _clamp(raw_elapsed, 0, total_days)
    remaining_days = max(0, (exam - today).days)
    elapsed_pct = _clamp(round((elapsed_days / total_days) * 100), 0, 100)

    return {
        "configured": True,
        "prep_start_date": start.isoformat(),
        "exam_date": exam.isoformat(),
        "total_days": total_days,
        "elapsed_days": elapsed_days,
        "remaining_days": remaining_days,
        "elapsed_pct": elapsed_pct,
    }


def _merge_milestones(
    stored_list: Any,
    exam_date_iso: str | None,
    today_iso: str,
) -> tuple[list[dict[str, Any]], bool]:
    """Merge user-saved milestones over backwards defaults; returns (milestones, has_custom)."""
    defaults = generate_default_milestones(exam_date_iso, today_iso=today_iso)
    stored_map: dict[str, dict[str, Any]] = {}
    if isinstance(stored_list, list):
        for item in stored_list:
            if isinstance(item, dict) and item.get("id") in _DEF_BY_ID:
                stored_map[str(item["id"])] = item

    has_custom = bool(stored_map)
    merged: list[dict[str, Any]] = []
    for base in defaults:
        saved = stored_map.get(base["id"])
        if saved:
            title = _clean_text(saved.get("title"), 80) or base["title"]
            t_date_obj = _parse_iso(saved.get("target_date"))
            target_date = t_date_obj.isoformat() if t_date_obj else ("" if saved.get("target_date") == "" else base["target_date"])
            completed = bool(saved.get("completed"))
            completed_at = _clean_text(saved.get("completed_at"), 32) or None if completed else None
            notes = _clean_text(saved.get("notes"), 300)
            merged.append({
                "id": base["id"],
                "num": base["num"],
                "title": title,
                "short_title": title if title != base["title"] else base["short_title"],
                "description": base["description"],
                "target_date": target_date,
                "completed": completed,
                "completed_at": completed_at,
                "notes": notes,
                "is_custom": True,
            })
        else:
            merged.append(dict(base, is_custom=False))
    return merged, has_custom


def _compute_linked_metrics(
    checklist: list[dict[str, Any]] | None,
    revisions: list[dict[str, Any]] | None,
    mocks_completed: int = 0,
) -> dict[str, dict[str, Any]]:
    checks = checklist or []
    c_total = len(checks)
    c_done = sum(1 for c in checks if str(c.get("status") or "").lower() in ("completed", "revised"))
    c_pct = round((c_done / c_total) * 100) if c_total > 0 else None

    revs = revisions or []
    r_total = len(revs)
    r1_done = sum(1 for r in revs if str(r.get("status") or "") == "completed" or int(r.get("stage") or 1) >= 2)
    r2_done = sum(1 for r in revs if str(r.get("status") or "") == "completed" or int(r.get("stage") or 1) >= 3)

    return {
        "syllabus": {
            "label": f"{c_done}/{c_total} topics" if c_total > 0 else "",
            "pct": c_pct,
        },
        "revision_1": {
            "label": f"{r1_done}/{r_total} R1" if r_total > 0 else "",
            "pct": round((r1_done / r_total) * 100) if r_total > 0 else None,
        },
        "revision_2": {
            "label": f"{r2_done}/{r_total} R2" if r_total > 0 else "",
            "pct": round((r2_done / r_total) * 100) if r_total > 0 else None,
        },
        "mocks": {
            "label": f"{mocks_completed} mock" if mocks_completed == 1 else (f"{mocks_completed} mocks" if mocks_completed > 0 else ""),
            "pct": None,
        },
    }


def build_mission_payload(
    user_prefs: dict[str, Any],
    exam_date: str | None,
    attempt_label: str = "",
    group_label: str = "both",
    checklist: list[dict[str, Any]] | None = None,
    revisions: list[dict[str, Any]] | None = None,
    mocks_completed: int = 0,
    earliest_activity_iso: str | None = None,
    today_iso: str | None = None,
) -> dict[str, Any]:
    """Assemble full Mission Countdown payload combining elapsed time and 4 milestones."""
    today_s = (_parse_iso(today_iso) or date.today()).isoformat()
    prefs_obj = user_prefs.get("prefs") if isinstance(user_prefs.get("prefs"), dict) else {}
    raw_mp = prefs_obj.get("mission_plan")
    mp = raw_mp if isinstance(raw_mp, dict) else {}

    prep_start = infer_prep_start_date(
        mp.get("prep_start_date"),
        earliest_activity_iso,
        exam_date,
        today_iso=today_s,
    )
    elapsed = compute_elapsed_time(prep_start, exam_date, today_iso=today_s)
    milestones, has_custom = _merge_milestones(mp.get("milestones"), exam_date, today_iso=today_s)
    linked = _compute_linked_metrics(checklist, revisions, mocks_completed=mocks_completed)

    current_assigned = False
    completed_count = 0
    overdue_count = 0
    today_dt = _parse_iso(today_s) or date.today()
    prev_boundary_dt = _parse_iso(prep_start) or today_dt

    for m in milestones:
        m_link = linked.get(m["id"], {})
        m["linked_label"] = m_link.get("label") or ""
        m["linked_pct"] = m_link.get("pct")

        t_dt = _parse_iso(m.get("target_date"))
        if t_dt:
            # Originally Allotted Days = Milestone Target Date - Previous Milestone Date
            # (prep_start_date for milestone 01). Unaffected by changes to today.
            allotted = max(0, (t_dt - prev_boundary_dt).days)
            days_left = (t_dt - today_dt).days
            m["allotted_days"] = allotted
            m["days_left"] = days_left
            m["overdue_days"] = abs(days_left) if (days_left < 0 and not m["completed"]) else 0
            m["prev_boundary_date"] = prev_boundary_dt.isoformat()
            prev_boundary_dt = t_dt
        else:
            m["allotted_days"] = None
            m["days_left"] = None
            m["overdue_days"] = 0
            m["prev_boundary_date"] = prev_boundary_dt.isoformat()

        if m["completed"]:
            m["state"] = "completed"
            m["is_current"] = False
            completed_count += 1
        else:
            is_overdue = bool(t_dt and t_dt.isoformat() < today_s)
            if is_overdue:
                overdue_count += 1
            if not current_assigned:
                m["is_current"] = True
                m["state"] = "overdue" if is_overdue else "current"
                current_assigned = True
            else:
                m["is_current"] = False
                m["state"] = "overdue" if is_overdue else "upcoming"

    return {
        "attempt_label": attempt_label or "",
        "group_label": group_label or "both",
        "exam_date": exam_date or None,
        "prep_start_date": prep_start,
        "prep_start_is_custom": bool(_parse_iso(mp.get("prep_start_date"))),
        "milestones_are_custom": has_custom,
        "elapsed": elapsed,
        "milestones": milestones,
        "completed_count": completed_count,
        "overdue_count": overdue_count,
        "total_milestones": len(milestones),
    }


def apply_mission_action(
    current_mp: dict[str, Any] | None,
    payload: dict[str, Any],
    exam_date: str | None,
    today_iso: str | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Validate and apply a mission update (prep_start, edit milestone, toggle, reset)."""
    today_s = (_parse_iso(today_iso) or date.today()).isoformat()
    base_mp = dict(current_mp) if isinstance(current_mp, dict) else {}
    action = _clean_text(payload.get("action") or "update", 32).lower()

    if action == "reset_defaults":
        base_mp.pop("milestones", None)
        return base_mp, None

    if "prep_start_date" in payload:
        raw_ps = str(payload.get("prep_start_date") or "").strip()[:10]
        if raw_ps == "":
            base_mp.pop("prep_start_date", None)
        else:
            parsed_ps = _parse_iso(raw_ps)
            if not parsed_ps:
                return None, "Preparation start date must be in YYYY-MM-DD format."
            exam_dt = _parse_iso(exam_date)
            if exam_dt and parsed_ps > exam_dt:
                return None, "Preparation start date cannot be after the examination date."
            base_mp["prep_start_date"] = parsed_ps.isoformat()

    if action == "prep_start":
        return base_mp, None

    # Milestone edit / toggle operates on full 4-milestone snapshot to keep edits deterministic
    milestone_id = _clean_text(payload.get("id") or payload.get("milestone_id"), 24).lower()
    if not milestone_id:
        return base_mp, None
    if milestone_id not in _DEF_BY_ID:
        return None, "Invalid milestone identifier."

    merged, _ = _merge_milestones(base_mp.get("milestones"), exam_date, today_iso=today_s)
    now_iso = datetime.now(timezone.utc).date().isoformat()
    for m in merged:
        if m["id"] != milestone_id:
            continue
        if action == "toggle":
            m["completed"] = not m["completed"]
            m["completed_at"] = now_iso if m["completed"] else None
        else:
            if "title" in payload:
                new_title = _clean_text(payload.get("title"), 80)
                if len(new_title) < 2:
                    return None, "Milestone title must be at least 2 characters."
                m["title"] = new_title
            if "target_date" in payload:
                raw_td = str(payload.get("target_date") or "").strip()[:10]
                if raw_td == "":
                    m["target_date"] = ""
                else:
                    parsed_td = _parse_iso(raw_td)
                    if not parsed_td:
                        return None, "Target date must be in YYYY-MM-DD format."
                    m["target_date"] = parsed_td.isoformat()
            if "notes" in payload:
                m["notes"] = _clean_text(payload.get("notes"), 300)
            if "completed" in payload:
                c_flag = bool(payload.get("completed"))
                m["completed"] = c_flag
                m["completed_at"] = (m.get("completed_at") or now_iso) if c_flag else None

    base_mp["milestones"] = [
        {
            "id": m["id"],
            "title": m["title"],
            "target_date": m["target_date"],
            "completed": bool(m["completed"]),
            "completed_at": m["completed_at"] if m["completed"] else None,
            "notes": m.get("notes") or "",
        }
        for m in merged
    ]
    return base_mp, None
