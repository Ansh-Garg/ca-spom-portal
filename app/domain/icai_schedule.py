"""Pure ICAI examination schedule rules for CA Final & SPOM Sets A/B.

Grounded in official ICAI New Scheme guidelines:
- CA Final exams are held twice a year (May and November) per ICAI Council
  announcement dated 6 April 2026 (Foundation & Intermediate follow Jan/May/Sep).
- CA Final May 2027 official timetable released by ICAI on 21 December 2026:
  Group I: P1 FR (03 May), P2 AFM (05 May), P3 Audit (07 May) — 14:00 to 17:00 IST.
  Group II: P4 DT (09 May), P5 IDT (11 May) — 14:00 to 17:00 IST;
            P6 IBS (13 May) — 14:00 to 18:00 IST (4 hours, open-book case study).
- SPOM Set A (Corporate & Economic Laws) and Set B (SCPM) are on-demand
  computer-based Self-Paced Module Tests (SPMT) booked on any available date
  via spmt.icai.org after completing 40 learning hours on lms.icai.org
  (100 marks, 3 hours, 50% passing marks, no negative marking).
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from app.domain.study_room import compute_countdown_parts

SPOM_CODES = ("LAW_SPOM", "SCPM_SPOM")
VALID_CA_FINAL_GROUPS = ("both", "group_1", "group_2")

EXAM_CYCLE_NOTE = (
    "Per ICAI Council announcement (6 April 2026), CA Final exams are held twice a year "
    "(May and November). Foundation and Intermediate follow the thrice-yearly Jan/May/Sep cycle."
)

ICAI_DISCLAIMER = (
    "Independent study aid, not affiliated with ICAI. Always verify exam dates, "
    "application deadlines, and syllabus applicability on icai.org."
)

SPOM_MODULE_SPECS: dict[str, dict[str, Any]] = {
    "LAW_SPOM": {
        "code": "LAW_SPOM",
        "short_label": "SPOM Set A",
        "name": "Corporate and Economic Laws",
        "lms_hours": 40,
        "duration_hours": 3,
        "total_marks": 100,
        "pass_marks": 50,
        "negative_marking": False,
        "booking_mode": "any_date",
        "lms_portal": "lms.icai.org",
        "booking_portal": "spmt.icai.org",
        "note": "On-demand CBT conducted daily (except public holidays) after completing 40 LMS hours. Select your booked date.",
    },
    "SCPM_SPOM": {
        "code": "SCPM_SPOM",
        "short_label": "SPOM Set B",
        "name": "Strategic Cost and Performance Management",
        "lms_hours": 40,
        "duration_hours": 3,
        "total_marks": 100,
        "pass_marks": 50,
        "negative_marking": False,
        "booking_mode": "any_date",
        "lms_portal": "lms.icai.org",
        "booking_portal": "spmt.icai.org",
        "note": "On-demand CBT conducted daily (except public holidays) after completing 40 LMS hours. Select your booked date.",
    },
}

CA_FINAL_ATTEMPTS: tuple[dict[str, Any], ...] = (
    {
        "label": "May 2027",
        "cycle": "May",
        "year": 2027,
        "status": "official",
        "announced_on": "2026-12-21",
        "source_note": "Official ICAI timetable released 21 Dec 2026. Verify updates on icai.org.",
        "application_window": {
            "start": "2027-03-03",
            "last_without_late_fee": "2027-03-16",
            "last_with_late_fee": "2027-03-19",
            "correction_start": "2027-03-20",
            "correction_end": "2027-03-22",
        },
        "papers": [
            {
                "paper_number": 1,
                "code": "FR",
                "name": "Financial Reporting",
                "group": "group_1",
                "date": "2027-05-03",
                "start_time_ist": "14:00",
                "end_time_ist": "17:00",
                "duration_hours": 3,
            },
            {
                "paper_number": 2,
                "code": "AFM",
                "name": "Advanced Financial Management",
                "group": "group_1",
                "date": "2027-05-05",
                "start_time_ist": "14:00",
                "end_time_ist": "17:00",
                "duration_hours": 3,
            },
            {
                "paper_number": 3,
                "code": "AUDIT",
                "name": "Advanced Auditing, Assurance & Professional Ethics",
                "group": "group_1",
                "date": "2027-05-07",
                "start_time_ist": "14:00",
                "end_time_ist": "17:00",
                "duration_hours": 3,
            },
            {
                "paper_number": 4,
                "code": "DT",
                "name": "Direct Tax Laws & International Taxation",
                "group": "group_2",
                "date": "2027-05-09",
                "start_time_ist": "14:00",
                "end_time_ist": "17:00",
                "duration_hours": 3,
            },
            {
                "paper_number": 5,
                "code": "IDT",
                "name": "Indirect Tax Laws",
                "group": "group_2",
                "date": "2027-05-11",
                "start_time_ist": "14:00",
                "end_time_ist": "17:00",
                "duration_hours": 3,
            },
            {
                "paper_number": 6,
                "code": "IBS",
                "name": "Integrated Business Solutions (Multidisciplinary Case Study)",
                "group": "group_2",
                "date": "2027-05-13",
                "start_time_ist": "14:00",
                "end_time_ist": "18:00",
                "duration_hours": 4,
            },
        ],
    },
    {
        "label": "Nov 2027",
        "cycle": "November",
        "year": 2027,
        "status": "tentative",
        "announced_on": None,
        "source_note": "Official ICAI dates awaited (typically released a few months prior on icai.org).",
        "application_window": None,
        "papers": [],
    },
    {
        "label": "May 2028",
        "cycle": "May",
        "year": 2028,
        "status": "tentative",
        "announced_on": None,
        "source_note": "Official ICAI dates awaited (typically released a few months prior on icai.org).",
        "application_window": None,
        "papers": [],
    },
    {
        "label": "Nov 2028",
        "cycle": "November",
        "year": 2028,
        "status": "tentative",
        "announced_on": None,
        "source_note": "Official ICAI dates awaited (typically released a few months prior on icai.org).",
        "application_window": None,
        "papers": [],
    },
)

_ATTEMPT_BY_LABEL: dict[str, dict[str, Any]] = {a["label"]: a for a in CA_FINAL_ATTEMPTS}
DEFAULT_CA_FINAL_ATTEMPT = "May 2027"
DEFAULT_CA_FINAL_GROUP = "both"


def _parse_iso_date(raw: Any) -> str | None:
    s = str(raw or "").strip()[:10]
    if not s:
        return None
    try:
        date.fromisoformat(s)
        return s
    except ValueError:
        return None


def is_spom_subject(code: str | None) -> bool:
    return str(code or "").strip().upper() in SPOM_CODES


def list_ca_final_attempts() -> list[dict[str, Any]]:
    return [dict(a, papers=[dict(p) for p in a["papers"]]) for a in CA_FINAL_ATTEMPTS]


def get_attempt_spec(attempt_label: str | None) -> dict[str, Any] | None:
    key = str(attempt_label or "").strip()
    if key in _ATTEMPT_BY_LABEL:
        a = _ATTEMPT_BY_LABEL[key]
        return dict(a, papers=[dict(p) for p in a["papers"]])
    return None


def normalize_ca_final_group(raw: Any) -> str:
    g = str(raw or "both").strip().lower().replace(" ", "_").replace("-", "_")
    if g in ("1", "g1", "group1", "group_i", "group_1"):
        return "group_1"
    if g in ("2", "g2", "group2", "group_ii", "group_2"):
        return "group_2"
    return "both"


def validate_ca_final_attempt(raw: Any) -> tuple[str | None, str | None]:
    label = str(raw or "").strip()
    if not label:
        return "", None
    if label in _ATTEMPT_BY_LABEL:
        return label, None
    # Helpful domain-specific message for retired thrice-yearly CA Final cycles
    low = label.lower()
    if low.startswith(("sep", "jan")):
        return None, (
            "CA Final is conducted twice a year (May and November) per ICAI announcement dated 6 April 2026. "
            "Select May 2027, Nov 2027, May 2028, or Nov 2028."
        )
    allowed = ", ".join(a["label"] for a in CA_FINAL_ATTEMPTS)
    return None, f"Unsupported CA Final attempt. Choose one of: {allowed}."


def validate_spom_date(raw: Any) -> tuple[str | None, str | None]:
    s = str(raw or "").strip()[:10]
    if not s:
        return "", None
    parsed = _parse_iso_date(s)
    if not parsed:
        return None, "SPOM booked date must be in YYYY-MM-DD format."
    return parsed, None


def filter_papers_for_group(attempt_spec: dict[str, Any] | None, group: str = "both") -> list[dict[str, Any]]:
    if not attempt_spec:
        return []
    g = normalize_ca_final_group(group)
    papers = attempt_spec.get("papers") or []
    if g == "both":
        return list(papers)
    return [p for p in papers if p.get("group") == g]


def resolve_ca_final_exam_date(
    attempt_label: str | None,
    group: str = "both",
) -> tuple[str | None, str, str]:
    """Return (first_paper_date_iso, start_time_ist, schedule_status) for a CA Final attempt."""
    spec = get_attempt_spec(attempt_label)
    if not spec:
        return None, "14:00", "unconfigured"
    if spec["status"] != "official":
        return None, "14:00", "tentative"
    papers = filter_papers_for_group(spec, group)
    if not papers:
        return None, "14:00", spec["status"]
    first = min(papers, key=lambda p: p["date"])
    return first["date"], first.get("start_time_ist", "14:00"), "official"


def normalize_icai_schedule(
    prefs_json_obj: dict[str, Any] | None,
    target_attempt: str = "",
    exam_date: str = "",
) -> dict[str, Any]:
    """Extract normalized ICAI schedule state from user_preferences fields."""
    raw_sched = (prefs_json_obj or {}).get("icai_schedule")
    sched = raw_sched if isinstance(raw_sched, dict) else {}

    raw_attempt = str(sched.get("ca_final_attempt") or target_attempt or "").strip()
    ca_attempt = raw_attempt if raw_attempt in _ATTEMPT_BY_LABEL else ""
    ca_group = normalize_ca_final_group(sched.get("ca_final_group") or DEFAULT_CA_FINAL_GROUP)

    raw_spom = sched.get("spom_dates") if isinstance(sched.get("spom_dates"), dict) else {}
    spom_dates: dict[str, str] = {}
    for code in SPOM_CODES:
        spom_dates[code] = _parse_iso_date(raw_spom.get(code)) or ""

    # Derive effective CA Final date strictly from official ICAI timetable when configured
    derived_date, start_time_ist, status = resolve_ca_final_exam_date(ca_attempt, ca_group)
    if not ca_attempt and _parse_iso_date(exam_date):
        # Preserve legacy custom date if user had one prior to ICAI attempt selection
        derived_date = _parse_iso_date(exam_date)
        status = "custom"

    return {
        "ca_final_attempt": ca_attempt,
        "ca_final_group": ca_group,
        "ca_final_exam_date": derived_date or "",
        "ca_final_start_time_ist": start_time_ist,
        "ca_final_status": status,
        "spom_dates": spom_dates,
    }


def build_schedule_payload(
    user_prefs: dict[str, Any],
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Build complete UI-ready ICAI schedule payload from user preferences."""
    now = now_utc or datetime.now(timezone.utc)
    prefs_json_obj = user_prefs.get("prefs") if isinstance(user_prefs.get("prefs"), dict) else {}
    legacy_attempt = str(user_prefs.get("target_attempt") or "").strip()
    legacy_date = str(user_prefs.get("exam_date") or "").strip()

    state = normalize_icai_schedule(prefs_json_obj, target_attempt=legacy_attempt, exam_date=legacy_date)
    spec = get_attempt_spec(state["ca_final_attempt"])
    group = state["ca_final_group"]
    papers = filter_papers_for_group(spec, group)

    ca_date = state["ca_final_exam_date"] or None
    ca_countdown = compute_countdown_parts(
        ca_date,
        now_utc=now,
        start_time_ist=state["ca_final_start_time_ist"],
    )

    spom_out: list[dict[str, Any]] = []
    for code in SPOM_CODES:
        meta = dict(SPOM_MODULE_SPECS[code])
        booked = state["spom_dates"].get(code) or None
        meta["booked_date"] = booked
        meta["countdown"] = compute_countdown_parts(booked, now_utc=now, start_time_ist="09:00")
        spom_out.append(meta)

    return {
        "exam_cycle_note": EXAM_CYCLE_NOTE,
        "disclaimer": ICAI_DISCLAIMER,
        "attempts": list_ca_final_attempts(),
        "selected_attempt": state["ca_final_attempt"],
        "selected_group": group,
        "legacy_attempt_notice": (
            f'"{legacy_attempt}" is not a CA Final cycle. CA Final is held in May and November only.'
            if legacy_attempt and legacy_attempt not in _ATTEMPT_BY_LABEL
            else ""
        ),
        "ca_final": {
            "attempt": state["ca_final_attempt"],
            "group": group,
            "status": state["ca_final_status"],
            "exam_date": ca_date,
            "start_time_ist": state["ca_final_start_time_ist"],
            "countdown": ca_countdown,
            "source_note": spec["source_note"] if spec else EXAM_CYCLE_NOTE,
            "application_window": spec.get("application_window") if spec else None,
            "papers": papers,
            "all_papers": spec.get("papers", []) if spec else [],
        },
        "spom": spom_out,
        "spom_dates": state["spom_dates"],
    }
