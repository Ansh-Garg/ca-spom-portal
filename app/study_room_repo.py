"""Repository layer for the CA Final Study Room.

All user-scoped reads and writes support both SQLite and Neon Postgres via database.db_conn().
Uses pure domain logic from app/domain/study_room.py.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

import config
from app.domain.icai_schedule import (
    SPOM_CODES,
    build_schedule_payload,
    normalize_ca_final_group,
    validate_ca_final_attempt,
    validate_spom_date,
)
from app.domain.mission_plan import apply_mission_action, build_mission_payload
from app.domain.personalization import (
    get_personalized_subjects,
    merge_sr_settings,
    normalize_sr_settings,
)
from app.domain.recommendations import compute_next_recommendations
from app.domain.study_room import (
    compute_calendar_status,
    compute_countdown_parts,
    compute_next_revision_stage,
    compute_study_streak,
    compute_subject_summary,
    validate_calendar_event,
    validate_checklist_item,
    validate_pomodoro_session,
    validate_reminder,
    validate_revision_item,
    validate_target,
)


STUDY_ROOM_TABLES = (
    "study_targets",
    "study_checklist",
    "study_reminders",
    "study_sessions",
    "study_revisions",
    "study_events",
)


def ensure_schema(cursor: Any, pk_auto: str | None = None) -> None:
    """Create Study Room tables and user_id indexes idempotently (Migration 008)."""
    pk = pk_auto or ("SERIAL PRIMARY KEY" if config.IS_POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT")

    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS study_targets (
        id {pk},
        user_id TEXT NOT NULL,
        subject_code TEXT NOT NULL DEFAULT 'GENERAL',
        title TEXT NOT NULL,
        notes TEXT NOT NULL DEFAULT '',
        period TEXT NOT NULL DEFAULT 'daily',
        target_date TEXT NOT NULL,
        target_minutes INTEGER NOT NULL DEFAULT 60,
        status TEXT NOT NULL DEFAULT 'pending',
        completed_at TIMESTAMP,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_study_targets_user_date ON study_targets(user_id, target_date)")

    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS study_checklist (
        id {pk},
        user_id TEXT NOT NULL,
        subject_code TEXT NOT NULL,
        title TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'not_started',
        target_date TEXT,
        notes TEXT NOT NULL DEFAULT '',
        chapter_code TEXT,
        sort_order INTEGER NOT NULL DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_study_checklist_user_subj ON study_checklist(user_id, subject_code)")

    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS study_reminders (
        id {pk},
        user_id TEXT NOT NULL,
        label TEXT NOT NULL,
        subject_code TEXT NOT NULL DEFAULT 'GENERAL',
        remind_time TEXT NOT NULL,
        repeat_mode TEXT NOT NULL DEFAULT 'daily',
        specific_date TEXT,
        is_enabled INTEGER NOT NULL DEFAULT 1,
        last_fired_date TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_study_reminders_user ON study_reminders(user_id)")

    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS study_sessions (
        id {pk},
        user_id TEXT NOT NULL,
        subject_code TEXT NOT NULL DEFAULT 'GENERAL',
        mode TEXT NOT NULL DEFAULT 'focus',
        duration_minutes INTEGER NOT NULL DEFAULT 25,
        target_id INTEGER,
        session_date TEXT NOT NULL,
        completed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_study_sessions_user_date ON study_sessions(user_id, session_date)")

    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS study_revisions (
        id {pk},
        user_id TEXT NOT NULL,
        subject_code TEXT NOT NULL DEFAULT 'FR',
        topic_title TEXT NOT NULL,
        stage INTEGER NOT NULL DEFAULT 1,
        due_date TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'scheduled',
        notes TEXT NOT NULL DEFAULT '',
        last_completed_at TIMESTAMP,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_study_revisions_user_due ON study_revisions(user_id, due_date)")

    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS study_events (
        id {pk},
        user_id TEXT NOT NULL,
        title TEXT NOT NULL,
        category TEXT NOT NULL DEFAULT 'study',
        subject_code TEXT NOT NULL DEFAULT 'GENERAL',
        chapter_code TEXT NOT NULL DEFAULT '',
        event_date TEXT NOT NULL,
        start_time TEXT,
        end_time TEXT,
        duration_minutes INTEGER NOT NULL DEFAULT 60,
        notes TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'scheduled',
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_study_events_user_date ON study_events(user_id, event_date)")


def _iso_row(row: Any) -> dict[str, Any]:
    d = dict(row)
    for k, v in list(d.items()):
        if isinstance(v, (datetime, date)):
            d[k] = v.isoformat()
    return d


def _get_mcq_progress_by_code(cursor: Any, user_id: str) -> dict[str, dict[str, int]]:
    """Aggregate real single-source-of-truth MCQ mastery per subject code."""
    cursor.execute("""
        SELECT s.code AS code,
               COUNT(DISTINCT m.id) AS total_mcqs,
               COUNT(DISTINCT CASE WHEN qs.attempts > 0 THEN m.id END) AS attempted_mcqs,
               COUNT(DISTINCT CASE WHEN qs.mastery = 'mastered' THEN m.id END) AS mastered_mcqs
        FROM subjects s
        LEFT JOIN mcqs m ON m.subject_id = s.id AND (m.visibility = 'global' OR m.visibility IS NULL)
        LEFT JOIN question_state qs ON qs.question_id = m.id AND qs.user_id = ?
        GROUP BY s.code
    """, (user_id,))
    out: dict[str, dict[str, int]] = {}
    for r in cursor.fetchall():
        d = dict(r)
        out[str(d["code"] or "").upper()] = {
            "total_mcqs": int(d.get("total_mcqs") or 0),
            "attempted_mcqs": int(d.get("attempted_mcqs") or 0),
            "mastered_mcqs": int(d.get("mastered_mcqs") or 0),
        }
    return out


def _get_daily_stats_active_dates(cursor: Any, user_id: str) -> set[str]:
    try:
        cursor.execute("SELECT stat_date FROM daily_stats WHERE user_id = ? AND questions_answered > 0", (user_id,))
        return {str(dict(r).get("stat_date") or "")[:10] for r in cursor.fetchall()}
    except Exception:
        return set()


def get_unified_recommendations(
    cursor: Any,
    user_id: str,
    revisions: list[dict[str, Any]],
    active_subject_codes: list[str] | None = None,
    today_iso: str | None = None,
) -> dict[str, Any]:
    """Build recommendations strictly from canonical question_state, attempt_events, daily_stats & study_revisions."""
    cursor.execute("""
        SELECT
            s.code AS subject_code,
            COALESCE(c.code, m.chapter_code) AS chapter_code,
            COALESCE(c.name, m.chapter_code) AS chapter_name,
            COALESCE(CAST(c.weightage AS TEXT), '10') AS weightage,
            COUNT(DISTINCT m.id) AS total_mcqs,
            COUNT(DISTINCT CASE WHEN qs.attempts > 0 THEN m.id END) AS attempted,
            COUNT(DISTINCT CASE WHEN qs.last_result = 'correct' THEN m.id END) AS correct,
            COUNT(DISTINCT CASE WHEN qs.attempts > 0 AND qs.due_at IS NOT NULL AND qs.due_at <= CURRENT_TIMESTAMP THEN m.id END) AS due_count,
            COUNT(DISTINCT CASE WHEN qs.mastery = 'needs_practice' THEN m.id END) AS needs_practice,
            COUNT(DISTINCT CASE WHEN qs.attempts > 0 AND (qs.confidence_trend LIKE '%Guess%' OR qs.confidence_trend LIKE '%Unsure%') THEN m.id END) AS guess_flagged
        FROM mcqs m
        LEFT JOIN subjects s ON s.id = m.subject_id
        LEFT JOIN chapters c ON c.id = m.chapter_id
        LEFT JOIN question_state qs ON qs.question_id = m.id AND qs.user_id = ?
        WHERE (m.visibility = 'global' OR m.visibility IS NULL)
        GROUP BY s.code, COALESCE(c.code, m.chapter_code), COALESCE(c.name, m.chapter_code), COALESCE(CAST(c.weightage AS TEXT), '10')
    """, (user_id,))
    signals = [dict(r) for r in cursor.fetchall()]

    cursor.execute("""
        SELECT
            COUNT(*) AS tracked_questions,
            SUM(CASE WHEN mastery = 'mastered' THEN 1 ELSE 0 END) AS mastered,
            SUM(CASE WHEN mastery = 'needs_practice' THEN 1 ELSE 0 END) AS needs_practice,
            SUM(CASE WHEN attempts > 0 AND due_at IS NOT NULL AND due_at <= CURRENT_TIMESTAMP THEN 1 ELSE 0 END) AS due_questions
        FROM question_state
        WHERE user_id = ?
    """, (user_id,))
    t_row = dict(cursor.fetchone() or {})

    total_attempts = 0
    try:
        cursor.execute("SELECT COALESCE(SUM(questions_answered), 0) AS c FROM daily_stats WHERE user_id = ?", (user_id,))
        ds_row = cursor.fetchone()
        total_attempts = int(dict(ds_row).get("c") or 0) if ds_row else 0
    except Exception:
        total_attempts = 0

    totals = {
        "total_attempts": total_attempts,
        "tracked_questions": int(t_row.get("tracked_questions") or 0),
        "mastered": int(t_row.get("mastered") or 0),
        "needs_practice": int(t_row.get("needs_practice") or 0),
        "due_questions": int(t_row.get("due_questions") or 0),
    }

    return compute_next_recommendations(
        chapter_signals=signals,
        revisions=revisions,
        learner_totals=totals,
        active_subject_codes=active_subject_codes,
        today_iso=today_iso,
        limit=4,
    )


def _fetch_pg_snapshot_bundle(cur: Any, user_id: str, include_chapters: bool) -> dict[str, Any]:
    """Fetch all Study Room data in ONE PostgreSQL network round-trip (~270ms vs ~3,300ms)."""
    ch_sql = (
        "COALESCE((SELECT json_agg(t) FROM (SELECT id, code, name, set_name, subject_id, weightage, order_seq FROM chapters ORDER BY order_seq ASC, id ASC) t), '[]'::json)"
        if include_chapters
        else "NULL"
    )
    sql = f"""
        SELECT json_build_object(
            'targets', COALESCE((SELECT json_agg(t) FROM (
                SELECT * FROM study_targets WHERE user_id = ?
                ORDER BY CASE status WHEN 'pending' THEN 0 ELSE 1 END, target_date ASC, id DESC
            ) t), '[]'::json),
            'checklist', COALESCE((SELECT json_agg(t) FROM (
                SELECT * FROM study_checklist WHERE user_id = ?
                ORDER BY subject_code ASC, sort_order ASC, id ASC
            ) t), '[]'::json),
            'reminders', COALESCE((SELECT json_agg(t) FROM (
                SELECT * FROM study_reminders WHERE user_id = ?
                ORDER BY is_enabled DESC, remind_time ASC, id ASC
            ) t), '[]'::json),
            'sessions', COALESCE((SELECT json_agg(t) FROM (
                SELECT * FROM study_sessions WHERE user_id = ?
                ORDER BY completed_at DESC, id DESC LIMIT 200
            ) t), '[]'::json),
            'revisions', COALESCE((SELECT json_agg(t) FROM (
                SELECT * FROM study_revisions WHERE user_id = ?
                ORDER BY CASE status WHEN 'scheduled' THEN 0 ELSE 1 END, due_date ASC, stage ASC, id ASC
            ) t), '[]'::json),
            'events', COALESCE((SELECT json_agg(t) FROM (
                SELECT * FROM study_events WHERE user_id = ?
                ORDER BY event_date ASC, COALESCE(start_time, '23:59') ASC, id ASC
            ) t), '[]'::json),
            'mcq_map', COALESCE((SELECT json_agg(t) FROM (
                SELECT s.code AS code,
                       COUNT(DISTINCT m.id) AS total_mcqs,
                       COUNT(DISTINCT CASE WHEN qs.attempts > 0 THEN m.id END) AS attempted_mcqs,
                       COUNT(DISTINCT CASE WHEN qs.mastery = 'mastered' THEN m.id END) AS mastered_mcqs
                FROM subjects s
                LEFT JOIN mcqs m ON m.subject_id = s.id AND (m.visibility = 'global' OR m.visibility IS NULL)
                LEFT JOIN question_state qs ON qs.question_id = m.id AND qs.user_id = ?
                GROUP BY s.code
            ) t), '[]'::json),
            'daily_dates', COALESCE((SELECT json_agg(t.stat_date) FROM (
                SELECT stat_date FROM daily_stats WHERE user_id = ? AND questions_answered > 0
            ) t), '[]'::json),
            'mocks_completed', COALESCE((SELECT COUNT(*) FROM mock_sessions WHERE user_id = ? AND status = 'submitted'), 0),
            'chapter_signals', COALESCE((SELECT json_agg(t) FROM (
                SELECT
                    s.code AS subject_code,
                    COALESCE(c.code, m.chapter_code) AS chapter_code,
                    COALESCE(c.name, m.chapter_code) AS chapter_name,
                    COALESCE(CAST(c.weightage AS TEXT), '10') AS weightage,
                    COUNT(DISTINCT m.id) AS total_mcqs,
                    COUNT(DISTINCT CASE WHEN qs.attempts > 0 THEN m.id END) AS attempted,
                    COUNT(DISTINCT CASE WHEN qs.last_result = 'correct' THEN m.id END) AS correct,
                    COUNT(DISTINCT CASE WHEN qs.attempts > 0 AND qs.due_at IS NOT NULL AND qs.due_at <= CURRENT_TIMESTAMP THEN m.id END) AS due_count,
                    COUNT(DISTINCT CASE WHEN qs.mastery = 'needs_practice' THEN m.id END) AS needs_practice,
                    COUNT(DISTINCT CASE WHEN qs.attempts > 0 AND (qs.confidence_trend LIKE '%Guess%' OR qs.confidence_trend LIKE '%Unsure%') THEN m.id END) AS guess_flagged
                FROM mcqs m
                LEFT JOIN subjects s ON s.id = m.subject_id
                LEFT JOIN chapters c ON c.id = m.chapter_id
                LEFT JOIN question_state qs ON qs.question_id = m.id AND qs.user_id = ?
                WHERE (m.visibility = 'global' OR m.visibility IS NULL)
                GROUP BY s.code, COALESCE(c.code, m.chapter_code), COALESCE(c.name, m.chapter_code), COALESCE(CAST(c.weightage AS TEXT), '10')
            ) t), '[]'::json),
            'qs_totals', (SELECT json_build_object(
                'tracked_questions', COUNT(*),
                'mastered', COALESCE(SUM(CASE WHEN mastery = 'mastered' THEN 1 ELSE 0 END), 0),
                'needs_practice', COALESCE(SUM(CASE WHEN mastery = 'needs_practice' THEN 1 ELSE 0 END), 0),
                'due_questions', COALESCE(SUM(CASE WHEN attempts > 0 AND due_at IS NOT NULL AND due_at <= CURRENT_TIMESTAMP THEN 1 ELSE 0 END), 0)
            ) FROM question_state WHERE user_id = ?),
            'total_attempts', COALESCE((SELECT SUM(questions_answered) FROM daily_stats WHERE user_id = ?), 0),
            'chapters', {ch_sql}
        ) AS bundle
    """
    cur.execute(sql, (user_id,) * 12)
    row = cur.fetchone()
    b = dict(row)["bundle"] if row else {}
    return b if isinstance(b, dict) else {}


def get_study_room_snapshot(
    database_mod: Any,
    user_id: str,
    cached_chapters: list[dict[str, Any]] | None = None,
    cached_subjects: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Single aggregated read for the entire CA Final Study Room (zero N+1, reuses global caches)."""
    today_iso = date.today().isoformat()
    prefs = database_mod.get_user_preferences(user_id)
    subjects = cached_subjects if cached_subjects is not None else database_mod.get_subjects(user_id=user_id)
    exam_date = prefs.get("exam_date") or None

    with database_mod.db_conn() as conn:
        cur = conn.cursor()
        if config.IS_POSTGRES:
            b = _fetch_pg_snapshot_bundle(cur, user_id, include_chapters=cached_chapters is None)
            targets = [_iso_row(r) for r in (b.get("targets") or [])]
            checklist = [_iso_row(r) for r in (b.get("checklist") or [])]
            reminders = [_iso_row(r) for r in (b.get("reminders") or [])]
            for rem in reminders:
                rem["is_enabled"] = bool(rem.get("is_enabled"))
            sessions = [_iso_row(r) for r in (b.get("sessions") or [])]
            revisions = [_iso_row(r) for r in (b.get("revisions") or [])]
            events = [_iso_row(r) for r in (b.get("events") or [])]
            mcq_map = {
                str(d.get("code") or "").upper(): {
                    "total_mcqs": int(d.get("total_mcqs") or 0),
                    "attempted_mcqs": int(d.get("attempted_mcqs") or 0),
                    "mastered_mcqs": int(d.get("mastered_mcqs") or 0),
                }
                for d in (b.get("mcq_map") or [])
            }
            portal_active_dates = {str(x)[:10] for x in (b.get("daily_dates") or []) if x}
            db_chapters = cached_chapters if cached_chapters is not None else [_iso_row(r) for r in (b.get("chapters") or [])]
            mocks_completed = int(b.get("mocks_completed") or 0)
            qt = b.get("qs_totals") or {}
            recommendations_base = compute_next_recommendations(
                chapter_signals=b.get("chapter_signals") or [],
                revisions=revisions,
                learner_totals={
                    "total_attempts": int(b.get("total_attempts") or 0),
                    "tracked_questions": int(qt.get("tracked_questions") or 0),
                    "mastered": int(qt.get("mastered") or 0),
                    "needs_practice": int(qt.get("needs_practice") or 0),
                    "due_questions": int(qt.get("due_questions") or 0),
                },
                active_subject_codes=None,
                today_iso=today_iso,
                limit=4,
            )
        else:
            cur.execute(
                "SELECT * FROM study_targets WHERE user_id = ? ORDER BY CASE status WHEN 'pending' THEN 0 ELSE 1 END, target_date ASC, id DESC",
                (user_id,),
            )
            targets = [_iso_row(r) for r in cur.fetchall()]

            cur.execute(
                "SELECT * FROM study_checklist WHERE user_id = ? ORDER BY subject_code ASC, sort_order ASC, id ASC",
                (user_id,),
            )
            checklist = [_iso_row(r) for r in cur.fetchall()]

            cur.execute(
                "SELECT * FROM study_reminders WHERE user_id = ? ORDER BY is_enabled DESC, remind_time ASC, id ASC",
                (user_id,),
            )
            reminders = [_iso_row(r) for r in cur.fetchall()]
            for rem in reminders:
                rem["is_enabled"] = bool(rem.get("is_enabled"))

            cur.execute(
                "SELECT * FROM study_sessions WHERE user_id = ? ORDER BY completed_at DESC, id DESC LIMIT 200",
                (user_id,),
            )
            sessions = [_iso_row(r) for r in cur.fetchall()]

            cur.execute(
                "SELECT * FROM study_revisions WHERE user_id = ? ORDER BY CASE status WHEN 'scheduled' THEN 0 ELSE 1 END, due_date ASC, stage ASC, id ASC",
                (user_id,),
            )
            revisions = [_iso_row(r) for r in cur.fetchall()]

            events = []
            try:
                cur.execute(
                    "SELECT * FROM study_events WHERE user_id = ? ORDER BY event_date ASC, COALESCE(start_time, '23:59') ASC, id ASC",
                    (user_id,),
                )
                events = [_iso_row(r) for r in cur.fetchall()]
            except Exception:
                events = []

            mcq_map = _get_mcq_progress_by_code(cur, user_id)
            portal_active_dates = _get_daily_stats_active_dates(cur, user_id)

            if cached_chapters is not None:
                db_chapters = cached_chapters
            else:
                cur.execute("SELECT id, code, name, set_name, subject_id, weightage, order_seq FROM chapters ORDER BY order_seq ASC, id ASC")
                db_chapters = [_iso_row(r) for r in cur.fetchall()]

            mocks_completed = 0
            try:
                cur.execute("SELECT COUNT(*) AS c FROM mock_sessions WHERE user_id = ? AND status = 'submitted'", (user_id,))
                m_row = cur.fetchone()
                mocks_completed = int(dict(m_row)["c"]) if m_row else 0
            except Exception:
                mocks_completed = 0

            recommendations_base = get_unified_recommendations(
                cur, user_id, revisions=revisions, active_subject_codes=None, today_iso=today_iso
            )

    calendar = compute_calendar_status(targets, sessions)

    active_dates = set(portal_active_dates)
    for t in targets:
        if t.get("status") == "completed":
            comp = str(t.get("completed_at") or t.get("target_date") or "")[:10]
            if comp:
                active_dates.add(comp)
    for s in sessions:
        if str(s.get("mode") or "focus") == "focus" and s.get("session_date"):
            active_dates.add(str(s["session_date"])[:10])

    earliest_activity_iso = min(active_dates) if active_dates else None

    streaks = compute_study_streak(active_dates, today_iso=today_iso)
    now_utc = datetime.now(timezone.utc)
    icai_schedule = build_schedule_payload(prefs, now_utc=now_utc)
    ca_final_info = icai_schedule.get("ca_final") or {}
    effective_exam_date = ca_final_info.get("exam_date") or exam_date
    mission = build_mission_payload(
        prefs,
        exam_date=effective_exam_date,
        attempt_label=ca_final_info.get("attempt") or prefs.get("target_attempt") or "",
        group_label=ca_final_info.get("group") or "both",
        checklist=checklist,
        revisions=revisions,
        mocks_completed=mocks_completed,
        earliest_activity_iso=earliest_activity_iso,
        today_iso=today_iso,
    )
    countdown = compute_countdown_parts(
        effective_exam_date,
        now_utc=now_utc,
        start_time_ist=ca_final_info.get("start_time_ist") or "14:00",
    )
    subject_progress = compute_subject_summary(subjects, targets, checklist, sessions, mcq_progress_by_code=mcq_map)
    prefs_obj = prefs.get("prefs") if isinstance(prefs.get("prefs"), dict) else {}
    sr_settings = normalize_sr_settings(prefs_obj)
    personalization = get_personalized_subjects(
        ca_final_group=ca_final_info.get("group") or "both",
        spom_status=sr_settings.get("spom_status"),
    )
    active_code_set = set(personalization["active_codes"])
    for sp in subject_progress:
        sp["is_active"] = sp["code"] in active_code_set
        if sp["code"] in sr_settings["spom_status"]:
            sp["spom_status"] = sr_settings["spom_status"][sp["code"]]

    filtered_queue = [
        item for item in (recommendations_base.get("queue") or [])
        if not item.get("subject_code") or item["subject_code"] in active_code_set
    ]
    recommendations = {
        "next_action": filtered_queue[0] if filtered_queue else None,
        "queue": filtered_queue,
        "learner_state": recommendations_base.get("learner_state") or {},
    }

    today_focus_mins = sum(
        int(s.get("duration_minutes") or 0)
        for s in sessions
        if s.get("mode") == "focus" and str(s.get("session_date") or "")[:10] == today_iso
    )
    today_focus_sessions = sum(
        1 for s in sessions
        if s.get("mode") == "focus" and str(s.get("session_date") or "")[:10] == today_iso
    )
    today_targets_done = sum(1 for t in targets if t.get("period") == "daily" and t.get("target_date") == today_iso and t.get("status") == "completed")
    today_targets_total = sum(1 for t in targets if t.get("period") == "daily" and t.get("target_date") == today_iso)
    revisions_due_today = sum(1 for r in revisions if r.get("status") == "scheduled" and str(r.get("due_date") or "")[:10] <= today_iso)

    return {
        "today": today_iso,
        "exam_date": effective_exam_date,
        "target_attempt": ca_final_info.get("attempt") or prefs.get("target_attempt") or "",
        "icai_schedule": icai_schedule,
        "mission": mission,
        "settings": sr_settings,
        "personalization": personalization,
        "countdown": countdown,
        "streaks": streaks,
        "stats": {
            "today_focus_minutes": today_focus_mins,
            "today_focus_sessions": today_focus_sessions,
            "today_targets_done": today_targets_done,
            "today_targets_total": today_targets_total,
            "revisions_due_today": revisions_due_today,
            "total_targets": len(targets),
            "completed_targets": sum(1 for t in targets if t.get("status") == "completed"),
            "active_reminders": sum(1 for rem in reminders if rem.get("is_enabled")),
            "mocks_completed": mocks_completed,
        },
        "subjects": subject_progress,
        "db_chapters": db_chapters,
        "targets": targets,
        "events": events,
        "calendar": calendar,
        "checklist": checklist,
        "reminders": reminders,
        "sessions": sessions,
        "revisions": revisions,
        "recommendations": recommendations,
    }


def save_mission_update(database_mod: Any, user_id: str, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """Validate and persist Mission Countdown prep start date & 4-stage milestones inside prefs_json."""
    prefs = database_mod.get_user_preferences(user_id)
    prefs_obj = prefs.get("prefs") if isinstance(prefs.get("prefs"), dict) else {}
    cur_mp = prefs_obj.get("mission_plan") if isinstance(prefs_obj.get("mission_plan"), dict) else {}
    icai_sched = build_schedule_payload(prefs)
    ca_final_info = icai_sched.get("ca_final") or {}
    effective_exam_date = ca_final_info.get("exam_date") or prefs.get("exam_date") or None

    next_mp, err = apply_mission_action(cur_mp, payload, exam_date=effective_exam_date, today_iso=date.today().isoformat())
    if err:
        return None, err
    updated_prefs = database_mod.save_user_preferences(user_id, {"prefs": {"mission_plan": next_mp}})
    return updated_prefs.get("prefs", {}).get("mission_plan", next_mp), None


def upsert_target(database_mod: Any, user_id: str, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    clean, err = validate_target(payload)
    if err or not clean:
        return None, err or "Invalid target."
    item_id = payload.get("id")
    now_iso = datetime.now(timezone.utc).isoformat()
    comp_at = now_iso if clean["status"] == "completed" else None

    with database_mod.db_conn() as conn:
        cur = conn.cursor()
        if item_id:
            cur.execute("""
                UPDATE study_targets
                SET subject_code = ?, title = ?, notes = ?, period = ?, target_date = ?,
                    target_minutes = ?, status = ?, completed_at = ?, updated_at = ?
                WHERE id = ? AND user_id = ?
            """, (
                clean["subject_code"], clean["title"], clean["notes"], clean["period"],
                clean["target_date"], clean["target_minutes"], clean["status"],
                comp_at, now_iso, int(item_id), user_id,
            ))
            if cur.rowcount == 0:
                return None, "Target not found."
            tid = int(item_id)
        else:
            if config.IS_POSTGRES:
                cur.execute("""
                    INSERT INTO study_targets (user_id, subject_code, title, notes, period, target_date, target_minutes, status, completed_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    RETURNING id
                """, (
                    user_id, clean["subject_code"], clean["title"], clean["notes"], clean["period"],
                    clean["target_date"], clean["target_minutes"], clean["status"], comp_at,
                ))
                ret_row = cur.fetchone()
                if not ret_row:
                    raise RuntimeError("Failed to read inserted target id.")
                tid = int(dict(ret_row)["id"])
            else:
                cur.execute("""
                    INSERT INTO study_targets (user_id, subject_code, title, notes, period, target_date, target_minutes, status, completed_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    user_id, clean["subject_code"], clean["title"], clean["notes"], clean["period"],
                    clean["target_date"], clean["target_minutes"], clean["status"], comp_at,
                ))
                tid = int(cur.lastrowid)
        conn.commit()
        cur.execute("SELECT * FROM study_targets WHERE id = ? AND user_id = ?", (tid, user_id))
        row = cur.fetchone()
        return (_iso_row(row) if row else None), None


def toggle_target(database_mod: Any, user_id: str, target_id: int) -> tuple[dict[str, Any] | None, str | None]:
    now_iso = datetime.now(timezone.utc).isoformat()
    with database_mod.db_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT status FROM study_targets WHERE id = ? AND user_id = ?", (int(target_id), user_id))
        row = cur.fetchone()
        if not row:
            return None, "Target not found."
        curr = str(dict(row).get("status") or "pending")
        nxt = "pending" if curr == "completed" else "completed"
        comp_at = now_iso if nxt == "completed" else None
        cur.execute(
            "UPDATE study_targets SET status = ?, completed_at = ?, updated_at = ? WHERE id = ? AND user_id = ?",
            (nxt, comp_at, now_iso, int(target_id), user_id),
        )
        conn.commit()
        cur.execute("SELECT * FROM study_targets WHERE id = ? AND user_id = ?", (int(target_id), user_id))
        updated = cur.fetchone()
        return (_iso_row(updated) if updated else None), None


def delete_target(database_mod: Any, user_id: str, target_id: int) -> bool:
    with database_mod.db_conn() as conn:
        cur = conn.cursor()
        cur.execute("DELETE FROM study_targets WHERE id = ? AND user_id = ?", (int(target_id), user_id))
        ok = cur.rowcount > 0
        conn.commit()
        return ok


def upsert_checklist_item(database_mod: Any, user_id: str, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    clean, err = validate_checklist_item(payload)
    if err or not clean:
        return None, err or "Invalid topic."
    item_id = payload.get("id")
    now_iso = datetime.now(timezone.utc).isoformat()
    with database_mod.db_conn() as conn:
        cur = conn.cursor()
        if item_id:
            cur.execute("""
                UPDATE study_checklist
                SET subject_code = ?, title = ?, status = ?, target_date = ?, notes = ?, chapter_code = ?, updated_at = ?
                WHERE id = ? AND user_id = ?
            """, (
                clean["subject_code"], clean["title"], clean["status"],
                clean["target_date"], clean["notes"], clean["chapter_code"],
                now_iso, int(item_id), user_id,
            ))
            if cur.rowcount == 0:
                return None, "Checklist item not found."
            cid = int(item_id)
        else:
            if config.IS_POSTGRES:
                cur.execute("""
                    INSERT INTO study_checklist (user_id, subject_code, title, status, target_date, notes, chapter_code)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    RETURNING id
                """, (
                    user_id, clean["subject_code"], clean["title"], clean["status"],
                    clean["target_date"], clean["notes"], clean["chapter_code"],
                ))
                cid = int(dict(cur.fetchone())["id"])
            else:
                cur.execute("""
                    INSERT INTO study_checklist (user_id, subject_code, title, status, target_date, notes, chapter_code)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    user_id, clean["subject_code"], clean["title"], clean["status"],
                    clean["target_date"], clean["notes"], clean["chapter_code"],
                ))
                cid = int(cur.lastrowid)
        conn.commit()
        cur.execute("SELECT * FROM study_checklist WHERE id = ? AND user_id = ?", (cid, user_id))
        row = cur.fetchone()
        return (_iso_row(row) if row else None), None


def import_subject_chapters_to_checklist(database_mod: Any, user_id: str, subject_code: str) -> int:
    """Import real DB chapters for a subject into the user's Study Room checklist (idempotent)."""
    code = str(subject_code or "").strip().upper()
    with database_mod.db_conn() as conn:
        cur = conn.cursor()
        cur.execute("""
            SELECT c.code, c.name, c.order_seq
            FROM chapters c
            LEFT JOIN subjects s ON s.id = c.subject_id
            WHERE UPPER(COALESCE(s.code, c.set_name)) = ?
               OR (UPPER(c.set_name) = 'A' AND ? = 'LAW_SPOM')
               OR (UPPER(c.set_name) = 'B' AND ? = 'SCPM_SPOM')
            ORDER BY c.order_seq ASC, c.id ASC
        """, (code, code, code))
        chapters = [dict(r) for r in cur.fetchall()]
        if not chapters:
            return 0
        cur.execute("SELECT chapter_code, title FROM study_checklist WHERE user_id = ? AND subject_code = ?", (user_id, code))
        existing_rows = [dict(r) for r in cur.fetchall()]
        existing_codes = {str(r.get("chapter_code") or "").upper() for r in existing_rows if r.get("chapter_code")}
        existing_titles = {str(r.get("title") or "").strip().lower() for r in existing_rows}

        inserted = 0
        for ch in chapters:
            ch_code = str(ch.get("code") or "")
            ch_name = str(ch.get("name") or ch_code).strip()
            if ch_code.upper() in existing_codes or ch_name.lower() in existing_titles:
                continue
            cur.execute("""
                INSERT INTO study_checklist (user_id, subject_code, title, status, chapter_code, sort_order)
                VALUES (?, ?, ?, 'not_started', ?, ?)
            """, (user_id, code, ch_name[:180], ch_code[:40], int(ch.get("order_seq") or 0)))
            inserted += 1
        conn.commit()
        return inserted


def bulk_add_checklist_items(database_mod: Any, user_id: str, subject_code: str, lines: list[str]) -> int:
    """Add multiple user-supplied syllabus topics cleanly for any subject."""
    inserted = 0
    with database_mod.db_conn() as conn:
        cur = conn.cursor()
        for idx, raw_title in enumerate(lines[:100]):
            clean, err = validate_checklist_item({"subject_code": subject_code, "title": raw_title, "status": "not_started"})
            if err or not clean:
                continue
            cur.execute("""
                INSERT INTO study_checklist (user_id, subject_code, title, status, sort_order)
                VALUES (?, ?, ?, 'not_started', ?)
            """, (user_id, clean["subject_code"], clean["title"], idx))
            inserted += 1
        conn.commit()
    return inserted


def delete_checklist_item(database_mod: Any, user_id: str, item_id: int) -> bool:
    with database_mod.db_conn() as conn:
        cur = conn.cursor()
        cur.execute("DELETE FROM study_checklist WHERE id = ? AND user_id = ?", (int(item_id), user_id))
        ok = cur.rowcount > 0
        conn.commit()
        return ok


def upsert_reminder(database_mod: Any, user_id: str, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    # Support quick mark-fired action
    if payload.get("action") == "fired" and payload.get("id"):
        today_iso = date.today().isoformat()
        with database_mod.db_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                "UPDATE study_reminders SET last_fired_date = ? WHERE id = ? AND user_id = ?",
                (today_iso, int(payload["id"]), user_id),
            )
            conn.commit()
            cur.execute("SELECT * FROM study_reminders WHERE id = ? AND user_id = ?", (int(payload["id"]), user_id))
            row = cur.fetchone()
            if not row:
                return None, "Reminder not found."
            d = _iso_row(row)
            d["is_enabled"] = bool(d.get("is_enabled"))
            return d, None

    if payload.get("action") == "toggle" and payload.get("id"):
        with database_mod.db_conn() as conn:
            cur = conn.cursor()
            cur.execute("SELECT is_enabled FROM study_reminders WHERE id = ? AND user_id = ?", (int(payload["id"]), user_id))
            row = cur.fetchone()
            if not row:
                return None, "Reminder not found."
            nxt = 0 if bool(dict(row).get("is_enabled")) else 1
            cur.execute("UPDATE study_reminders SET is_enabled = ? WHERE id = ? AND user_id = ?", (nxt, int(payload["id"]), user_id))
            conn.commit()
            cur.execute("SELECT * FROM study_reminders WHERE id = ? AND user_id = ?", (int(payload["id"]), user_id))
            updated = cur.fetchone()
            d = _iso_row(updated)
            d["is_enabled"] = bool(d.get("is_enabled"))
            return d, None

    clean, err = validate_reminder(payload)
    if err or not clean:
        return None, err or "Invalid reminder."
    item_id = payload.get("id")
    with database_mod.db_conn() as conn:
        cur = conn.cursor()
        if item_id:
            cur.execute("""
                UPDATE study_reminders
                SET label = ?, subject_code = ?, remind_time = ?, repeat_mode = ?, specific_date = ?, is_enabled = ?
                WHERE id = ? AND user_id = ?
            """, (
                clean["label"], clean["subject_code"], clean["remind_time"],
                clean["repeat_mode"], clean["specific_date"], clean["is_enabled"],
                int(item_id), user_id,
            ))
            if cur.rowcount == 0:
                return None, "Reminder not found."
            rid = int(item_id)
        else:
            if config.IS_POSTGRES:
                cur.execute("""
                    INSERT INTO study_reminders (user_id, label, subject_code, remind_time, repeat_mode, specific_date, is_enabled)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    RETURNING id
                """, (
                    user_id, clean["label"], clean["subject_code"], clean["remind_time"],
                    clean["repeat_mode"], clean["specific_date"], clean["is_enabled"],
                ))
                rid = int(dict(cur.fetchone())["id"])
            else:
                cur.execute("""
                    INSERT INTO study_reminders (user_id, label, subject_code, remind_time, repeat_mode, specific_date, is_enabled)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    user_id, clean["label"], clean["subject_code"], clean["remind_time"],
                    clean["repeat_mode"], clean["specific_date"], clean["is_enabled"],
                ))
                rid = int(cur.lastrowid)
        conn.commit()
        cur.execute("SELECT * FROM study_reminders WHERE id = ? AND user_id = ?", (rid, user_id))
        row = cur.fetchone()
        if not row:
            return None, "Reminder not found."
        d = _iso_row(row)
        d["is_enabled"] = bool(d.get("is_enabled"))
        return d, None


def delete_reminder(database_mod: Any, user_id: str, reminder_id: int) -> bool:
    with database_mod.db_conn() as conn:
        cur = conn.cursor()
        cur.execute("DELETE FROM study_reminders WHERE id = ? AND user_id = ?", (int(reminder_id), user_id))
        ok = cur.rowcount > 0
        conn.commit()
        return ok


def log_pomodoro_session(database_mod: Any, user_id: str, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    clean, err = validate_pomodoro_session(payload)
    if err or not clean:
        return None, err or "Invalid session."
    with database_mod.db_conn() as conn:
        cur = conn.cursor()
        if config.IS_POSTGRES:
            cur.execute("""
                INSERT INTO study_sessions (user_id, subject_code, mode, duration_minutes, target_id, session_date)
                VALUES (?, ?, ?, ?, ?, ?)
                RETURNING id
            """, (
                user_id, clean["subject_code"], clean["mode"],
                clean["duration_minutes"], clean["target_id"], clean["session_date"],
            ))
            sid = int(dict(cur.fetchone())["id"])
        else:
            cur.execute("""
                INSERT INTO study_sessions (user_id, subject_code, mode, duration_minutes, target_id, session_date)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                user_id, clean["subject_code"], clean["mode"],
                clean["duration_minutes"], clean["target_id"], clean["session_date"],
            ))
            sid = int(cur.lastrowid)
        conn.commit()
        cur.execute("SELECT * FROM study_sessions WHERE id = ? AND user_id = ?", (sid, user_id))
        row = cur.fetchone()
        return (_iso_row(row) if row else None), None


def upsert_revision_item(database_mod: Any, user_id: str, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    if payload.get("action") == "advance" and payload.get("id"):
        today_iso = date.today().isoformat()
        now_iso = datetime.now(timezone.utc).isoformat()
        with database_mod.db_conn() as conn:
            cur = conn.cursor()
            cur.execute("SELECT stage FROM study_revisions WHERE id = ? AND user_id = ?", (int(payload["id"]), user_id))
            row = cur.fetchone()
            if not row:
                return None, "Revision item not found."
            nxt_stage, nxt_due, nxt_status = compute_next_revision_stage(int(dict(row).get("stage") or 1), today_iso)
            cur.execute("""
                UPDATE study_revisions
                SET stage = ?, due_date = ?, status = ?, last_completed_at = ?
                WHERE id = ? AND user_id = ?
            """, (nxt_stage, nxt_due, nxt_status, now_iso, int(payload["id"]), user_id))
            conn.commit()
            cur.execute("SELECT * FROM study_revisions WHERE id = ? AND user_id = ?", (int(payload["id"]), user_id))
            updated = cur.fetchone()
            return (_iso_row(updated) if updated else None), None

    clean, err = validate_revision_item(payload)
    if err or not clean:
        return None, err or "Invalid revision item."
    item_id = payload.get("id")
    with database_mod.db_conn() as conn:
        cur = conn.cursor()
        if item_id:
            cur.execute("""
                UPDATE study_revisions
                SET subject_code = ?, topic_title = ?, stage = ?, due_date = ?, status = ?, notes = ?
                WHERE id = ? AND user_id = ?
            """, (
                clean["subject_code"], clean["topic_title"], clean["stage"],
                clean["due_date"], clean["status"], clean["notes"],
                int(item_id), user_id,
            ))
            if cur.rowcount == 0:
                return None, "Revision item not found."
            rid = int(item_id)
        else:
            if config.IS_POSTGRES:
                cur.execute("""
                    INSERT INTO study_revisions (user_id, subject_code, topic_title, stage, due_date, status, notes)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    RETURNING id
                """, (
                    user_id, clean["subject_code"], clean["topic_title"],
                    clean["stage"], clean["due_date"], clean["status"], clean["notes"],
                ))
                rid = int(dict(cur.fetchone())["id"])
            else:
                cur.execute("""
                    INSERT INTO study_revisions (user_id, subject_code, topic_title, stage, due_date, status, notes)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    user_id, clean["subject_code"], clean["topic_title"],
                    clean["stage"], clean["due_date"], clean["status"], clean["notes"],
                ))
                rid = int(cur.lastrowid)
        conn.commit()
        cur.execute("SELECT * FROM study_revisions WHERE id = ? AND user_id = ?", (rid, user_id))
        row = cur.fetchone()
        return (_iso_row(row) if row else None), None


def delete_revision_item(database_mod: Any, user_id: str, item_id: int) -> bool:
    with database_mod.db_conn() as conn:
        cur = conn.cursor()
        cur.execute("DELETE FROM study_revisions WHERE id = ? AND user_id = ?", (int(item_id), user_id))
        ok = cur.rowcount > 0
        conn.commit()
        return ok


def upsert_calendar_event(database_mod: Any, user_id: str, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None, int]:
    """Create or update a calendar event with optional optimistic concurrency check."""
    clean, err = validate_calendar_event(payload)
    if err or not clean:
        return None, (err or "Invalid calendar event."), 400
    item_id = payload.get("id")
    expected_updated_at = str(payload.get("expected_updated_at") or "").strip()
    now_iso = datetime.now(timezone.utc).isoformat()

    with database_mod.db_conn() as conn:
        cur = conn.cursor()
        if item_id:
            if expected_updated_at:
                cur.execute("SELECT updated_at FROM study_events WHERE id = ? AND user_id = ?", (int(item_id), user_id))
                existing = cur.fetchone()
                if not existing:
                    return None, "Event not found.", 404
                cur_ts = _iso_row(existing).get("updated_at") or ""
                if str(cur_ts)[:19] != expected_updated_at[:19]:
                    return None, "This event was updated on another device. Refresh and retry.", 409
            cur.execute("""
                UPDATE study_events
                SET title = ?, category = ?, subject_code = ?, chapter_code = ?,
                    event_date = ?, start_time = ?, end_time = ?, duration_minutes = ?,
                    notes = ?, status = ?, updated_at = ?
                WHERE id = ? AND user_id = ?
            """, (
                clean["title"], clean["category"], clean["subject_code"], clean["chapter_code"],
                clean["event_date"], clean["start_time"], clean["end_time"], clean["duration_minutes"],
                clean["notes"], clean["status"], now_iso, int(item_id), user_id,
            ))
            if cur.rowcount == 0:
                return None, "Event not found.", 404
            eid = int(item_id)
        else:
            if config.IS_POSTGRES:
                cur.execute("""
                    INSERT INTO study_events (user_id, title, category, subject_code, chapter_code, event_date, start_time, end_time, duration_minutes, notes, status, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    RETURNING id
                """, (
                    user_id, clean["title"], clean["category"], clean["subject_code"], clean["chapter_code"],
                    clean["event_date"], clean["start_time"], clean["end_time"], clean["duration_minutes"],
                    clean["notes"], clean["status"], now_iso,
                ))
                eid = int(dict(cur.fetchone())["id"])
            else:
                cur.execute("""
                    INSERT INTO study_events (user_id, title, category, subject_code, chapter_code, event_date, start_time, end_time, duration_minutes, notes, status, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    user_id, clean["title"], clean["category"], clean["subject_code"], clean["chapter_code"],
                    clean["event_date"], clean["start_time"], clean["end_time"], clean["duration_minutes"],
                    clean["notes"], clean["status"], now_iso,
                ))
                eid = int(cur.lastrowid)
        conn.commit()
        cur.execute("SELECT * FROM study_events WHERE id = ? AND user_id = ?", (eid, user_id))
        row = cur.fetchone()
        return (_iso_row(row) if row else None), None, 200


def move_calendar_event(database_mod: Any, user_id: str, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None, int]:
    """Reschedule an event's date/time (drag-and-drop)."""
    item_id = payload.get("id")
    if not item_id or not str(item_id).isdigit():
        return None, "Event id is required.", 400
    raw_date = str(payload.get("event_date") or "").strip()[:10]
    try:
        date.fromisoformat(raw_date)
    except ValueError:
        return None, "event_date must be YYYY-MM-DD.", 400
    start_time = payload.get("start_time")
    end_time = payload.get("end_time")
    now_iso = datetime.now(timezone.utc).isoformat()
    with database_mod.db_conn() as conn:
        cur = conn.cursor()
        if "start_time" in payload or "end_time" in payload:
            cur.execute("""
                UPDATE study_events
                SET event_date = ?, start_time = ?, end_time = ?, updated_at = ?
                WHERE id = ? AND user_id = ?
            """, (raw_date, start_time or None, end_time or None, now_iso, int(item_id), user_id))
        else:
            cur.execute("""
                UPDATE study_events
                SET event_date = ?, updated_at = ?
                WHERE id = ? AND user_id = ?
            """, (raw_date, now_iso, int(item_id), user_id))
        if cur.rowcount == 0:
            return None, "Event not found.", 404
        conn.commit()
        cur.execute("SELECT * FROM study_events WHERE id = ? AND user_id = ?", (int(item_id), user_id))
        row = cur.fetchone()
        return (_iso_row(row) if row else None), None, 200


def delete_calendar_event(database_mod: Any, user_id: str, item_id: int) -> bool:
    with database_mod.db_conn() as conn:
        cur = conn.cursor()
        cur.execute("DELETE FROM study_events WHERE id = ? AND user_id = ?", (int(item_id), user_id))
        ok = cur.rowcount > 0
        conn.commit()
        return ok


def save_study_room_settings(database_mod: Any, user_id: str, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """Persist personalized Study Room settings + optional CA Final group/attempt + SPOM dates atomically."""
    prefs = database_mod.get_user_preferences(user_id)
    prefs_obj = prefs.get("prefs") if isinstance(prefs.get("prefs"), dict) else {}
    cur_sr = normalize_sr_settings(prefs_obj)
    next_sr, err = merge_sr_settings(cur_sr, payload)
    if err:
        return None, err

    save_patch: dict[str, Any] = {"prefs": {"study_room_settings": next_sr}}
    if "ca_final_attempt" in payload:
        att_ok, att_err = validate_ca_final_attempt(payload.get("ca_final_attempt"))
        if att_err:
            return None, att_err
        save_patch["ca_final_attempt"] = att_ok
        save_patch["sync_attempt_date"] = True
    if "ca_final_group" in payload:
        save_patch["ca_final_group"] = normalize_ca_final_group(payload.get("ca_final_group"))
        save_patch["sync_attempt_date"] = True
    if isinstance(payload.get("spom_dates"), dict):
        spom_clean: dict[str, str] = {}
        for code in SPOM_CODES:
            if code in payload["spom_dates"]:
                d_ok, d_err = validate_spom_date(payload["spom_dates"].get(code))
                if d_err:
                    return None, d_err
                spom_clean[code] = d_ok or ""
        save_patch["spom_dates"] = spom_clean

    if "prep_start_date" in payload:
        cur_mp = prefs_obj.get("mission_plan") if isinstance(prefs_obj.get("mission_plan"), dict) else {}
        icai_sched = build_schedule_payload(prefs)
        ca_final_info = icai_sched.get("ca_final") or {}
        eff_date = ca_final_info.get("exam_date") or prefs.get("exam_date") or None
        next_mp, mp_err = apply_mission_action(
            cur_mp,
            {"action": "prep_start", "prep_start_date": payload.get("prep_start_date")},
            exam_date=eff_date,
            today_iso=date.today().isoformat(),
        )
        if mp_err:
            return None, mp_err
        save_patch["prefs"]["mission_plan"] = next_mp

    updated = database_mod.save_user_preferences(user_id, save_patch)
    return updated, None
