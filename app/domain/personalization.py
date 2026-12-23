"""Pure personalization & Study Room settings domain rules.

Enforces context-aware filtering so users only see CA Final papers matching
their selected group (Group I / Group II / Both) and only pending SPOM sets
(cleared or exempt SPOM sets move to history and stay out of active dropdowns).
"""
from __future__ import annotations

from typing import Any

from app.domain.icai_schedule import SPOM_CODES, normalize_ca_final_group

CA_FINAL_PAPERS: tuple[dict[str, Any], ...] = (
    {"code": "FR", "paper_number": 1, "group": "group_1", "short_label": "P1 · FR", "name": "Financial Reporting"},
    {"code": "AFM", "paper_number": 2, "group": "group_1", "short_label": "P2 · AFM", "name": "Advanced Financial Management"},
    {"code": "AUDIT", "paper_number": 3, "group": "group_1", "short_label": "P3 · Audit", "name": "Advanced Auditing, Assurance & Professional Ethics"},
    {"code": "DT", "paper_number": 4, "group": "group_2", "short_label": "P4 · DT", "name": "Direct Tax Laws & International Taxation"},
    {"code": "IDT", "paper_number": 5, "group": "group_2", "short_label": "P5 · IDT", "name": "Indirect Tax Laws"},
    {"code": "IBS", "paper_number": 6, "group": "group_2", "short_label": "P6 · IBS", "name": "Integrated Business Solutions"},
)

SPOM_SETS: tuple[dict[str, Any], ...] = (
    {"code": "LAW_SPOM", "short_label": "SPOM Set A", "name": "Corporate and Economic Laws"},
    {"code": "SCPM_SPOM", "short_label": "SPOM Set B", "name": "Strategic Cost and Performance Management"},
)

VALID_SPOM_STATUSES = ("pending", "cleared", "exempt")
VALID_CLOCK_FORMATS = ("12h", "24h")
VALID_CALENDAR_VIEWS = ("month", "week", "day", "agenda")
VALID_LANDING_PAGES = ("home", "study-room")

DEFAULT_SR_SETTINGS: dict[str, Any] = {
    "profile_configured": False,
    "spom_status": {"LAW_SPOM": "pending", "SCPM_SPOM": "pending"},
    "pomo_durations": {"focus": 25, "short_break": 5, "long_break": 15},
    "start_beep_enabled": True,
    "complete_chime_enabled": True,
    "clock_format": "12h",
    "calendar_view": "month",
    "quote_index": 0,
    "show_top_nav": False,
    "default_landing": "home",
}


def _clamp_int(val: Any, lo: int, hi: int, fallback: int) -> int:
    try:
        n = int(val)
    except (TypeError, ValueError):
        return fallback
    return max(lo, min(hi, n))


def normalize_spom_status(raw: Any) -> dict[str, str]:
    src = raw if isinstance(raw, dict) else {}
    out: dict[str, str] = {}
    for code in SPOM_CODES:
        st = str(src.get(code) or "pending").strip().lower()
        out[code] = st if st in VALID_SPOM_STATUSES else "pending"
    return out


def normalize_sr_settings(prefs_json_obj: dict[str, Any] | None) -> dict[str, Any]:
    raw = (prefs_json_obj or {}).get("study_room_settings")
    src = raw if isinstance(raw, dict) else {}
    durs_raw = src.get("pomo_durations") if isinstance(src.get("pomo_durations"), dict) else {}

    clock_fmt = str(src.get("clock_format") or "12h").strip().lower()
    if clock_fmt not in VALID_CLOCK_FORMATS:
        clock_fmt = "12h"

    cal_view = str(src.get("calendar_view") or "month").strip().lower()
    if cal_view not in VALID_CALENDAR_VIEWS:
        cal_view = "month"

    def_landing = str(src.get("default_landing") or "home").strip().lower()
    if def_landing not in VALID_LANDING_PAGES:
        def_landing = "home"

    return {
        "profile_configured": bool(src.get("profile_configured", False)),
        "spom_status": normalize_spom_status(src.get("spom_status")),
        "pomo_durations": {
            "focus": _clamp_int(durs_raw.get("focus"), 1, 180, 25),
            "short_break": _clamp_int(durs_raw.get("short_break"), 1, 60, 5),
            "long_break": _clamp_int(durs_raw.get("long_break"), 1, 60, 15),
        },
        "start_beep_enabled": bool(src.get("start_beep_enabled", True)),
        "complete_chime_enabled": bool(src.get("complete_chime_enabled", True)),
        "clock_format": clock_fmt,
        "calendar_view": cal_view,
        "quote_index": _clamp_int(src.get("quote_index"), 0, 1000, 0),
        "show_top_nav": bool(src.get("show_top_nav", False)),
        "default_landing": def_landing,
    }


def merge_sr_settings(current: dict[str, Any], patch: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    """Validate and merge a partial settings update onto normalized current settings."""
    nxt = normalize_sr_settings({"study_room_settings": current})

    if "profile_configured" in patch:
        nxt["profile_configured"] = bool(patch.get("profile_configured"))

    if "spom_status" in patch:
        if not isinstance(patch["spom_status"], dict):
            return nxt, "spom_status must be an object."
        merged_spom = dict(nxt["spom_status"])
        for code, val in patch["spom_status"].items():
            c_up = str(code or "").strip().upper()
            if c_up not in SPOM_CODES:
                return nxt, f"Unknown SPOM code: {c_up}."
            st = str(val or "").strip().lower()
            if st not in VALID_SPOM_STATUSES:
                return nxt, "SPOM status must be pending, cleared, or exempt."
            merged_spom[c_up] = st
        nxt["spom_status"] = merged_spom

    if "pomo_durations" in patch and isinstance(patch["pomo_durations"], dict):
        d = dict(nxt["pomo_durations"])
        if "focus" in patch["pomo_durations"]:
            d["focus"] = _clamp_int(patch["pomo_durations"]["focus"], 1, 180, d["focus"])
        if "short_break" in patch["pomo_durations"]:
            d["short_break"] = _clamp_int(patch["pomo_durations"]["short_break"], 1, 60, d["short_break"])
        if "long_break" in patch["pomo_durations"]:
            d["long_break"] = _clamp_int(patch["pomo_durations"]["long_break"], 1, 60, d["long_break"])
        nxt["pomo_durations"] = d

    if "start_beep_enabled" in patch:
        nxt["start_beep_enabled"] = bool(patch["start_beep_enabled"])
    if "complete_chime_enabled" in patch:
        nxt["complete_chime_enabled"] = bool(patch["complete_chime_enabled"])

    if "clock_format" in patch:
        cf = str(patch["clock_format"] or "").strip().lower()
        if cf not in VALID_CLOCK_FORMATS:
            return nxt, "clock_format must be 12h or 24h."
        nxt["clock_format"] = cf

    if "calendar_view" in patch:
        cv = str(patch["calendar_view"] or "").strip().lower()
        if cv not in VALID_CALENDAR_VIEWS:
            return nxt, "calendar_view must be month, week, day, or agenda."
        nxt["calendar_view"] = cv

    if "quote_index" in patch:
        nxt["quote_index"] = _clamp_int(patch["quote_index"], 0, 1000, nxt["quote_index"])

    if "show_top_nav" in patch:
        nxt["show_top_nav"] = bool(patch["show_top_nav"])

    if "default_landing" in patch:
        dl = str(patch.get("default_landing") or "").strip().lower()
        if dl not in VALID_LANDING_PAGES:
            return nxt, "default_landing must be home or study-room."
        nxt["default_landing"] = dl

    return nxt, None


def get_personalized_subjects(
    ca_final_group: str = "both",
    spom_status: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Return active subjects (strictly filtered by group + pending SPOM) and completed SPOM history."""
    grp = normalize_ca_final_group(ca_final_group)
    st_map = normalize_spom_status(spom_status)

    ca_papers = [
        dict(p) for p in CA_FINAL_PAPERS
        if grp == "both" or p["group"] == grp
    ]
    pending_spom: list[dict[str, Any]] = []
    completed_spom: list[dict[str, Any]] = []
    for s in SPOM_SETS:
        st = st_map.get(s["code"], "pending")
        item = dict(s, status=st)
        if st == "pending":
            pending_spom.append(item)
        else:
            completed_spom.append(item)

    active_codes = [p["code"] for p in ca_papers] + [s["code"] for s in pending_spom]
    all_spom_completed = len(pending_spom) == 0

    return {
        "group": grp,
        "ca_final_papers": ca_papers,
        "pending_spom": pending_spom,
        "completed_spom": completed_spom,
        "active_codes": active_codes,
        "all_spom_completed": all_spom_completed,
        "spom_status": st_map,
    }
