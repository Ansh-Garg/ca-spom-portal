"""Pure domain logic for the CA Final Study Room.

Covers validation, calendar completion aggregation, study streaks,
spaced revision progression, subject-wise progress rollups, and live countdown math.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

VALID_PERIODS = ("daily", "weekly", "monthly")
VALID_TARGET_STATUSES = ("pending", "completed")
VALID_CHECKLIST_STATUSES = ("not_started", "in_progress", "completed", "revised")
VALID_REPEAT_MODES = ("once", "daily", "weekdays")
VALID_SESSION_MODES = ("focus", "short_break", "long_break")
VALID_SUBJECT_CODES = ("FR", "AFM", "AUDIT", "DT", "IDT", "IBS", "LAW_SPOM", "SCPM_SPOM", "GENERAL")
VALID_EVENT_CATEGORIES = ("study", "revision", "focus", "exam", "custom")
VALID_EVENT_STATUSES = ("scheduled", "completed")

REVISION_INTERVAL_DAYS: dict[int, int] = {
    1: 3,   # R1 -> R2 in 3 days
    2: 7,   # R2 -> R3 in 7 days
    3: 15,  # R3 -> Final (R4) in 15 days
}
MAX_REVISION_STAGE = 4


def _clean_str(val: Any, max_len: int = 200) -> str:
    return str(val or "").strip()[:max_len]


def _parse_iso_date(val: Any) -> str | None:
    s = str(val or "").strip()[:10]
    if not s:
        return None
    try:
        date.fromisoformat(s)
        return s
    except ValueError:
        return None


def _parse_hhmm(val: Any) -> str | None:
    s = str(val or "").strip()
    if len(s) != 5 or s[2] != ":":
        return None
    hh, mm = s[:2], s[3:]
    if not (hh.isdigit() and mm.isdigit()):
        return None
    h, m = int(hh), int(mm)
    if 0 <= h <= 23 and 0 <= m <= 59:
        return f"{h:02d}:{m:02d}"
    return None


def _normalize_subject_code(val: Any) -> str:
    code = _clean_str(val, 24).upper()
    if code in ("A", "SET A"):
        return "LAW_SPOM"
    if code in ("B", "SET B"):
        return "SCPM_SPOM"
    return code if code in VALID_SUBJECT_CODES else "GENERAL"


def validate_target(payload: dict[str, Any], today_iso: str | None = None) -> tuple[dict[str, Any] | None, str | None]:
    title = _clean_str(payload.get("title"), 160)
    if len(title) < 2:
        return None, "Target title must be at least 2 characters."

    period = _clean_str(payload.get("period") or "daily", 16).lower()
    if period not in VALID_PERIODS:
        return None, "Target period must be daily, weekly, or monthly."

    t_date = _parse_iso_date(payload.get("target_date")) or today_iso or date.today().isoformat()
    try:
        minutes = int(payload.get("target_minutes") if payload.get("target_minutes") is not None else 60)
    except (TypeError, ValueError):
        minutes = 60
    minutes = max(5, min(1440, minutes))

    status = _clean_str(payload.get("status") or "pending", 16).lower()
    if status not in VALID_TARGET_STATUSES:
        status = "pending"

    return {
        "subject_code": _normalize_subject_code(payload.get("subject_code")),
        "title": title,
        "notes": _clean_str(payload.get("notes"), 500),
        "period": period,
        "target_date": t_date,
        "target_minutes": minutes,
        "status": status,
    }, None


def validate_checklist_item(payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    title = _clean_str(payload.get("title"), 180)
    if len(title) < 2:
        return None, "Topic title must be at least 2 characters."

    status = _clean_str(payload.get("status") or "not_started", 20).lower()
    if status not in VALID_CHECKLIST_STATUSES:
        return None, "Invalid syllabus status."

    return {
        "subject_code": _normalize_subject_code(payload.get("subject_code") or "FR"),
        "title": title,
        "status": status,
        "target_date": _parse_iso_date(payload.get("target_date")),
        "notes": _clean_str(payload.get("notes"), 500),
        "chapter_code": _clean_str(payload.get("chapter_code"), 40) or None,
    }, None


def validate_reminder(payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    label = _clean_str(payload.get("label"), 140)
    if len(label) < 2:
        return None, "Reminder label must be at least 2 characters."

    remind_time = _parse_hhmm(payload.get("remind_time"))
    if not remind_time:
        return None, "Reminder time must be in HH:MM 24-hour format."

    repeat_mode = _clean_str(payload.get("repeat_mode") or "daily", 16).lower()
    if repeat_mode not in VALID_REPEAT_MODES:
        return None, "Repeat mode must be once, daily, or weekdays."

    specific_date = _parse_iso_date(payload.get("specific_date")) if repeat_mode == "once" else None
    if repeat_mode == "once" and not specific_date:
        specific_date = date.today().isoformat()

    is_enabled = 1 if payload.get("is_enabled", True) else 0
    return {
        "label": label,
        "subject_code": _normalize_subject_code(payload.get("subject_code")),
        "remind_time": remind_time,
        "repeat_mode": repeat_mode,
        "specific_date": specific_date,
        "is_enabled": is_enabled,
    }, None


def validate_pomodoro_session(payload: dict[str, Any], today_iso: str | None = None) -> tuple[dict[str, Any] | None, str | None]:
    mode = _clean_str(payload.get("mode") or "focus", 16).lower()
    if mode not in VALID_SESSION_MODES:
        return None, "Invalid session mode."
    try:
        duration_minutes = int(payload.get("duration_minutes", 25))
    except (TypeError, ValueError):
        return None, "Duration must be a whole number of minutes."
    if duration_minutes < 1 or duration_minutes > 240:
        return None, "Duration must be between 1 and 240 minutes."

    raw_tid = payload.get("target_id")
    target_id = int(raw_tid) if raw_tid not in (None, "", 0, "0") and str(raw_tid).isdigit() else None
    session_date = _parse_iso_date(payload.get("session_date")) or today_iso or date.today().isoformat()

    return {
        "subject_code": _normalize_subject_code(payload.get("subject_code")),
        "mode": mode,
        "duration_minutes": duration_minutes,
        "target_id": target_id,
        "session_date": session_date,
    }, None


def validate_revision_item(payload: dict[str, Any], today_iso: str | None = None) -> tuple[dict[str, Any] | None, str | None]:
    topic_title = _clean_str(payload.get("topic_title"), 180)
    if len(topic_title) < 2:
        return None, "Revision topic must be at least 2 characters."
    try:
        stage = int(payload.get("stage") or 1)
    except (TypeError, ValueError):
        stage = 1
    stage = max(1, min(MAX_REVISION_STAGE, stage))
    due_date = _parse_iso_date(payload.get("due_date")) or today_iso or date.today().isoformat()
    status = _clean_str(payload.get("status") or "scheduled", 16).lower()
    if status not in ("scheduled", "completed"):
        status = "scheduled"
    return {
        "subject_code": _normalize_subject_code(payload.get("subject_code") or "FR"),
        "topic_title": topic_title,
        "stage": stage,
        "due_date": due_date,
        "status": status,
        "notes": _clean_str(payload.get("notes"), 500),
    }, None


def compute_next_revision_stage(current_stage: int, completed_date_iso: str) -> tuple[int, str, str]:
    """Advance revision stage (R1 -> R2 -> R3 -> Final -> completed).

    Returns (next_stage, next_due_date_iso, next_status).
    """
    base = date.fromisoformat(_parse_iso_date(completed_date_iso) or date.today().isoformat())
    stage = max(1, int(current_stage or 1))
    if stage >= MAX_REVISION_STAGE:
        return MAX_REVISION_STAGE, base.isoformat(), "completed"
    interval = REVISION_INTERVAL_DAYS.get(stage, 15)
    return stage + 1, (base + timedelta(days=interval)).isoformat(), "scheduled"


def compute_calendar_status(
    targets: list[dict[str, Any]],
    sessions: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Aggregate per-day target completion and focus minutes into calendar status buckets."""
    days: dict[str, dict[str, Any]] = {}

    def _ensure(d_iso: str) -> dict[str, Any]:
        if d_iso not in days:
            days[d_iso] = {
                "date": d_iso,
                "total_targets": 0,
                "completed_targets": 0,
                "focus_minutes": 0,
                "sessions_count": 0,
                "status": "none",
            }
        return days[d_iso]

    for t in targets:
        d_iso = _parse_iso_date(t.get("target_date"))
        if not d_iso:
            continue
        bucket = _ensure(d_iso)
        bucket["total_targets"] += 1
        if str(t.get("status") or "").lower() == "completed":
            bucket["completed_targets"] += 1

    for s in sessions:
        if str(s.get("mode") or "focus").lower() != "focus":
            continue
        d_iso = _parse_iso_date(s.get("session_date"))
        if not d_iso:
            continue
        bucket = _ensure(d_iso)
        bucket["focus_minutes"] += int(s.get("duration_minutes") or 0)
        bucket["sessions_count"] += 1

    for bucket in days.values():
        tot = bucket["total_targets"]
        done = bucket["completed_targets"]
        mins = bucket["focus_minutes"]
        if tot > 0 and done >= tot:
            bucket["status"] = "complete"
        elif done > 0 or mins > 0:
            bucket["status"] = "partial"
        elif tot > 0:
            bucket["status"] = "planned"
        else:
            bucket["status"] = "none"

    return days


def compute_study_streak(active_dates: set[str] | list[str], today_iso: str | None = None) -> dict[str, Any]:
    """Compute current and longest consecutive study streaks from YYYY-MM-DD active dates."""
    valid_dates = sorted({d for d in (_parse_iso_date(x) for x in active_dates) if d})
    if not valid_dates:
        return {"current_streak": 0, "longest_streak": 0, "active_today": False, "total_active_days": 0}

    date_objs = [date.fromisoformat(d) for d in valid_dates]
    date_set = set(date_objs)
    today = date.fromisoformat(_parse_iso_date(today_iso) or date.today().isoformat())

    # Longest streak scan
    longest = 1
    run = 1
    for i in range(1, len(date_objs)):
        if (date_objs[i] - date_objs[i - 1]).days == 1:
            run += 1
            if run > longest:
                longest = run
        else:
            run = 1

    # Current streak: if today active start at today; else if yesterday active preserve streak
    active_today = today in date_set
    anchor = today if active_today else (today - timedelta(days=1))
    current = 0
    while anchor in date_set:
        current += 1
        anchor -= timedelta(days=1)

    return {
        "current_streak": current,
        "longest_streak": longest,
        "active_today": active_today,
        "total_active_days": len(valid_dates),
    }


def compute_countdown_parts(
    exam_date_iso: str | None,
    now_utc: datetime | None = None,
    start_time_ist: str = "09:00",
) -> dict[str, Any]:
    """Compute countdown parts to exam_date at start_time_ist (IST, UTC+05:30)."""
    parsed = _parse_iso_date(exam_date_iso)
    if not parsed:
        return {"configured": False, "exam_date": None, "days": None, "is_past": False}
    hhmm = _parse_hhmm(start_time_ist) or "09:00"
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    # Use IST (UTC+05:30) date semantics for CA Final India exam scheduling
    ist = timezone(timedelta(hours=5, minutes=30))
    now_ist = now.astimezone(ist)
    target_dt = datetime.fromisoformat(f"{parsed}T{hhmm}:00").replace(tzinfo=ist)
    delta_sec = int((target_dt - now_ist).total_seconds())
    is_past = delta_sec < 0
    abs_sec = abs(delta_sec)
    days = abs_sec // 86400
    hours = (abs_sec % 86400) // 3600
    minutes = (abs_sec % 3600) // 60
    seconds = abs_sec % 60
    return {
        "configured": True,
        "exam_date": parsed,
        "start_time_ist": hhmm,
        "target_iso": target_dt.isoformat(),
        "is_past": is_past,
        "days": days,
        "hours": hours,
        "minutes": minutes,
        "seconds": seconds,
    }


def compute_subject_summary(
    subjects: list[dict[str, Any]],
    targets: list[dict[str, Any]],
    checklist: list[dict[str, Any]],
    sessions: list[dict[str, Any]],
    mcq_progress_by_code: dict[str, dict[str, int]] | None = None,
) -> list[dict[str, Any]]:
    """Roll up target completion, syllabus checklist, study minutes, and real MCQ mastery per subject."""
    mcq_map = mcq_progress_by_code or {}
    out: list[dict[str, Any]] = []
    for subj in subjects:
        code = str(subj.get("code") or "").upper()
        s_targets = [t for t in targets if _normalize_subject_code(t.get("subject_code")) == code]
        s_targets_done = sum(1 for t in s_targets if t.get("status") == "completed")

        s_checks = [c for c in checklist if _normalize_subject_code(c.get("subject_code")) == code]
        s_checks_done = sum(1 for c in s_checks if c.get("status") in ("completed", "revised"))
        s_checks_revised = sum(1 for c in s_checks if c.get("status") == "revised")

        s_focus_mins = sum(
            int(s.get("duration_minutes") or 0)
            for s in sessions
            if _normalize_subject_code(s.get("subject_code")) == code and str(s.get("mode") or "focus") == "focus"
        )

        m_info = mcq_map.get(code, {})
        mcq_total = int(subj.get("mcq_count") or m_info.get("total_mcqs") or 0)
        mcq_mastered = int(m_info.get("mastered_mcqs") or 0)
        mcq_attempted = int(m_info.get("attempted_mcqs") or 0)

        checklist_pct = round((s_checks_done / len(s_checks)) * 100) if s_checks else 0
        target_pct = round((s_targets_done / len(s_targets)) * 100) if s_targets else 0
        mcq_pct = round((mcq_mastered / mcq_total) * 100) if mcq_total > 0 else 0

        # Combined progress prefers checklist + MCQ when both exist
        parts = []
        if s_checks:
            parts.append(checklist_pct)
        if s_targets:
            parts.append(target_pct)
        if mcq_total > 0:
            parts.append(mcq_pct)
        overall_pct = round(sum(parts) / len(parts)) if parts else 0

        out.append({
            "id": subj.get("id"),
            "code": code,
            "name": subj.get("name"),
            "paper_number": subj.get("paper_number"),
            "is_published": bool(subj.get("is_published")),
            "targets_total": len(s_targets),
            "targets_completed": s_targets_done,
            "target_pct": target_pct,
            "checklist_total": len(s_checks),
            "checklist_completed": s_checks_done,
            "checklist_revised": s_checks_revised,
            "checklist_pct": checklist_pct,
            "focus_minutes": s_focus_mins,
            "mcq_total": mcq_total,
            "mcq_attempted": mcq_attempted,
            "mcq_mastered": mcq_mastered,
            "mcq_pct": mcq_pct,
            "overall_pct": overall_pct,
        })
    return out


def validate_calendar_event(payload: dict[str, Any], today_iso: str | None = None) -> tuple[dict[str, Any] | None, str | None]:
    """Validate a custom/scheduled calendar event for Study Room."""
    title = _clean_str(payload.get("title"), 160)
    if len(title) < 2:
        return None, "Event title must be at least 2 characters."

    category = _clean_str(payload.get("category") or "study", 20).lower()
    if category not in VALID_EVENT_CATEGORIES:
        return None, "Event category must be study, revision, focus, exam, or custom."

    event_date = _parse_iso_date(payload.get("event_date")) or today_iso or date.today().isoformat()
    start_time = _parse_hhmm(payload.get("start_time")) if payload.get("start_time") else None
    end_time = _parse_hhmm(payload.get("end_time")) if payload.get("end_time") else None

    try:
        dur = int(payload.get("duration_minutes") if payload.get("duration_minutes") is not None else 60)
    except (TypeError, ValueError):
        dur = 60
    dur = max(5, min(720, dur))

    status = _clean_str(payload.get("status") or "scheduled", 16).lower()
    if status not in VALID_EVENT_STATUSES:
        status = "scheduled"

    return {
        "title": title,
        "category": category,
        "subject_code": _normalize_subject_code(payload.get("subject_code")),
        "chapter_code": _clean_str(payload.get("chapter_code"), 48) or "",
        "event_date": event_date,
        "start_time": start_time,
        "end_time": end_time,
        "duration_minutes": dur,
        "notes": _clean_str(payload.get("notes"), 500),
        "status": status,
    }, None
