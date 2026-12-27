"""Fast unit & property-style tests for pure domain logic (no DB/network required)."""
import random
import string
import unittest
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.domain.mastery import compute_mastery, next_review_due
from app.domain.handles import validate_handle
from app.domain.readiness import compute_readiness_estimate, compute_recommended_daily, compute_heatmap_mode
from app.domain.scoring import score_mock_responses, compute_cbt_duration_minutes
from app.domain.memory import compute_retrievability, update_memory_state, simulate_memory_vs_fixed
from app.domain.diagnosis import diagnose_weak_cause, rank_needle_movers
from app.domain.item_analysis import analyze_question_item
from app.domain.permissions import has_permission, permissions_for_role, is_admin_role
from app.domain.totp import generate_totp_secret, compute_totp_code, verify_totp_code, build_otpauth_uri


from app.domain.study_room import (
    validate_target,
    validate_checklist_item,
    validate_reminder,
    validate_pomodoro_session,
    validate_revision_item,
    compute_next_revision_stage,
    compute_calendar_status,
    compute_study_streak,
    compute_countdown_parts,
    compute_subject_summary,
)


class TestDomainUnit(unittest.TestCase):
    def test_mastery_rules(self):
        self.assertEqual(compute_mastery(0, "incorrect", "Sure"), "needs_practice")
        self.assertEqual(compute_mastery(3, "incorrect", "Sure"), "needs_practice")
        self.assertEqual(compute_mastery(3, "correct", "Guess"), "needs_practice")
        self.assertEqual(compute_mastery(2, "correct", "Sure"), "learning")
        self.assertEqual(compute_mastery(3, "correct", "Sure"), "mastered")
        self.assertEqual(compute_mastery(5, "correct", None), "mastered")

    def test_spaced_repetition_intervals(self):
        from datetime import datetime
        base = datetime(2026, 12, 1, 0, 0, 0)
        self.assertEqual(next_review_due(1, False, "Sure", now=base), "2026-12-02 00:00:00")
        self.assertEqual(next_review_due(3, True, "Guess", now=base), "2026-12-02 00:00:00")
        self.assertEqual(next_review_due(1, True, "Sure", now=base), "2026-12-02 00:00:00")
        self.assertEqual(next_review_due(2, True, "Sure", now=base), "2026-12-04 00:00:00")
        self.assertEqual(next_review_due(3, True, "Sure", now=base), "2026-12-08 00:00:00")
        self.assertEqual(next_review_due(4, True, "Sure", now=base), "2026-12-22 00:00:00")

    def test_handle_validation_and_property_fuzz(self):
        self.assertFalse(validate_handle("ab")[0])
        self.assertFalse(validate_handle("adm1n")[0])
        self.assertFalse(validate_handle("guest12345")[0])
        self.assertFalse(validate_handle(".bad")[0])
        self.assertTrue(validate_handle("@ansh_ca")[0])
        # Property-based fuzzing (200 random handles)
        rng = random.Random(42)
        for _ in range(200):
            length = rng.randint(1, 30)
            s = "".join(rng.choice(string.ascii_lowercase + string.digits + "._-@! ") for _ in range(length))
            ok, msg = validate_handle(s)
            self.assertIsInstance(ok, bool)
            self.assertIsInstance(msg, str)

    def test_readiness_and_study_plan(self):
        r0 = compute_readiness_estimate(9, 9, 200)
        self.assertFalse(r0["sufficient_data"])
        self.assertEqual(r0["label"], "Not enough data yet")
        r1 = compute_readiness_estimate(20, 16, 200)
        self.assertTrue(r1["sufficient_data"])
        self.assertTrue(5.0 <= r1["probability_pct"] <= 99.0)

    def test_cbt_duration_proportional_and_capped(self):
        self.assertEqual(compute_cbt_duration_minutes(50, "full_mock_50"), 180)
        self.assertEqual(compute_cbt_duration_minutes(25, "custom_chapters"), 90)
        self.assertEqual(compute_cbt_duration_minutes(10, "custom_chapters"), 36)
        self.assertEqual(compute_cbt_duration_minutes(25, "quick_blitz"), 45)
        self.assertEqual(compute_cbt_duration_minutes(100, "custom_chapters"), 180)
        self.assertEqual(compute_cbt_duration_minutes(150, "full_mock_50"), 180)
        self.assertEqual(compute_recommended_daily(100, 20, 10), 12)
        self.assertEqual(compute_recommended_daily(100, 20, None, fallback_goal=25), 25)

    def test_heatmap_days_left_modes(self):
        self.assertEqual(compute_heatmap_mode(None)["mode"], "onboarding")
        self.assertEqual(compute_heatmap_mode(-3)["mode"], "passed")
        self.assertEqual(compute_heatmap_mode(3)["mode"], "countdown")
        self.assertFalse(compute_heatmap_mode(14)["show_heatmap"])
        m30 = compute_heatmap_mode(30)
        self.assertEqual(m30["mode"], "windowed")
        self.assertEqual(m30["window_days"], 30)
        self.assertEqual(m30["label"], "Last 30 days")
        m120 = compute_heatmap_mode(120)
        self.assertEqual(m120["mode"], "full")
        self.assertEqual(m120["window_days"], 90)
        self.assertEqual(m120["label"], "Last 90 days")

    def test_scoring_property_bounds(self):
        rng = random.Random(99)
        for _ in range(50):
            items = [
                {"marks": rng.choice([1, 2]), "is_attempted": rng.choice([True, False]), "is_correct": rng.choice([True, False])}
                for _ in range(rng.randint(1, 50))
            ]
            res = score_mock_responses(items)
            self.assertTrue(0.0 <= res["score"] <= res["max_marks"])
            self.assertTrue(0.0 <= res["percentage"] <= 100.0)
            self.assertEqual(res["attempted"] + res["unattempted"], res["total_questions"])

    def test_memory_model_properties_and_simulator(self):
        from datetime import datetime
        self.assertAlmostEqual(compute_retrievability(5.0, 5.0), 0.9, places=3)
        self.assertEqual(compute_retrievability(5.0, 0.0), 1.0)
        base = datetime(2026, 12, 1, 0, 0, 0)
        sure_res = update_memory_state(2.0, 0.5, True, "Sure", 30.0, 60.0, 2.0, now=base)
        unsure_res = update_memory_state(2.0, 0.5, True, "Unsure", 30.0, 60.0, 2.0, now=base)
        guess_res = update_memory_state(2.0, 0.5, True, "Guess", 30.0, 60.0, 2.0, now=base)
        wrong_res = update_memory_state(2.0, 0.5, False, "Sure", 30.0, 60.0, 2.0, now=base)
        self.assertGreater(sure_res["stability"], unsure_res["stability"])
        self.assertEqual(guess_res["interval_days"], 1)
        self.assertEqual(wrong_res["interval_days"], 1)
        self.assertLess(wrong_res["stability"], 2.0)

        rng = random.Random(123)
        for _ in range(100):
            s = rng.uniform(0.1, 200.0)
            d = rng.uniform(0.0, 1.0)
            out = update_memory_state(
                s, d, rng.choice([True, False]),
                rng.choice(["Sure", "Unsure", "Guess", None]),
                rng.uniform(1.0, 300.0), 60.0, rng.uniform(0.0, 30.0), now=base
            )
            self.assertTrue(0.5 <= out["stability"] <= 180.0)
            self.assertTrue(0.1 <= out["difficulty"] <= 1.0)
            self.assertTrue(1 <= out["interval_days"] <= 180)

        sim = simulate_memory_vs_fixed(num_questions=60, horizon_days=45, seed=42)
        self.assertTrue(sim["adaptive_beats_fixed"], f"Simulator failed: {sim}")

    def test_diagnosis_and_needle_movers(self):
        careless = diagnose_weak_cause([
            {"is_correct": False, "confidence": "Sure", "time_taken_sec": 20},
            {"is_correct": False, "confidence": "Sure", "time_taken_sec": 25},
            {"is_correct": True, "confidence": "Sure", "time_taken_sec": 30},
        ])
        self.assertEqual(careless["cause"], "careless")

        time_p = diagnose_weak_cause([
            {"is_correct": False, "confidence": "Unsure", "time_taken_sec": 110},
            {"is_correct": False, "confidence": "Unsure", "time_taken_sec": 95},
        ])
        self.assertEqual(time_p["cause"], "time_pressure")

        movers = rank_needle_movers([
            {"chapter": "Ch1", "total_questions": 30, "attempted": 10, "correct": 3, "due_count": 5, "weight": 20},
            {"chapter": "Ch2", "total_questions": 20, "attempted": 20, "correct": 19, "due_count": 0, "weight": 10},
            {"chapter": "Ch3", "total_questions": 25, "attempted": 5, "correct": 2, "due_count": 2, "weight": 15},
        ], limit=2)
        self.assertEqual(len(movers), 2)
        self.assertEqual(movers[0]["chapter"], "Ch1")

    def test_item_analysis_sample_guard(self):
        small = analyze_question_item([{"selected_option": 1, "is_correct": False}] * 19, 0)
        self.assertFalse(small["sufficient_data"])
        self.assertFalse(small["flagged"])

        events = [{"selected_option": 1, "is_correct": False}] * 15 + [{"selected_option": 0, "is_correct": True}] * 5
        flagged = analyze_question_item(events, 0)
        self.assertTrue(flagged["sufficient_data"])
        self.assertTrue(flagged["flagged"])
        self.assertTrue(len(flagged["reasons"]) >= 1)

    def test_permissions_and_totp_rfc6238(self):
        self.assertTrue(has_permission("owner", "roles.manage"))
        self.assertFalse(has_permission("admin", "roles.manage"))
        self.assertTrue(has_permission("admin", "users.manage"))
        self.assertEqual(permissions_for_role("user"), [])
        self.assertTrue(is_admin_role("owner"))
        self.assertTrue(is_admin_role("admin"))
        self.assertFalse(is_admin_role("user"))

        sec = generate_totp_secret()
        uri = build_otpauth_uri(sec, "owner@prepledger")
        self.assertTrue(uri.startswith("otpauth://totp/"))
        code = compute_totp_code(sec, for_time=1700000000)
        self.assertEqual(len(code), 6)
        self.assertTrue(verify_totp_code(sec, code, for_time=1700000000))
        self.assertFalse(verify_totp_code(sec, "000000" if code != "000000" else "999999", for_time=1700000000))

    def test_study_room_validation_and_helpers(self):
        # Target validation
        bad, err = validate_target({"title": "x", "period": "daily"})
        self.assertIsNone(bad)
        self.assertTrue(err)
        ok, err = validate_target({"title": "Finish Ind AS 115", "period": "daily", "subject_code": "FR", "target_minutes": 90}, today_iso="2026-12-22")
        self.assertIsNone(err)
        self.assertEqual(ok["subject_code"], "FR")
        self.assertEqual(ok["target_minutes"], 90)
        self.assertEqual(ok["target_date"], "2026-12-22")

        # Checklist + reminder + session + revision validation
        ck, err = validate_checklist_item({"subject_code": "a", "title": "Directors", "status": "completed"})
        self.assertIsNone(err)
        self.assertEqual(ck["subject_code"], "LAW_SPOM")

        rem, err = validate_reminder({"label": "Morning FR Block", "remind_time": "06:30", "repeat_mode": "daily"})
        self.assertIsNone(err)
        self.assertEqual(rem["remind_time"], "06:30")
        self.assertIsNone(validate_reminder({"label": "Bad", "remind_time": "25:99"})[0])

        sess, err = validate_pomodoro_session({"mode": "focus", "duration_minutes": 25, "subject_code": "AFM"}, today_iso="2026-12-22")
        self.assertIsNone(err)
        self.assertEqual(sess["duration_minutes"], 25)
        self.assertIsNone(validate_pomodoro_session({"mode": "focus", "duration_minutes": 500})[0])

        rev, err = validate_revision_item({"subject_code": "DT", "topic_title": "Capital Gains", "stage": 1}, today_iso="2026-12-22")
        self.assertIsNone(err)
        self.assertEqual(rev["stage"], 1)

        # Next revision stage progression
        self.assertEqual(compute_next_revision_stage(1, "2026-12-22"), (2, "2026-12-25", "scheduled"))
        self.assertEqual(compute_next_revision_stage(2, "2026-12-25"), (3, "2027-01-01", "scheduled"))
        self.assertEqual(compute_next_revision_stage(3, "2027-01-01"), (4, "2027-01-16", "scheduled"))
        self.assertEqual(compute_next_revision_stage(4, "2027-01-16"), (4, "2027-01-16", "completed"))

        # Calendar aggregation
        cal = compute_calendar_status(
            [
                {"target_date": "2026-12-20", "status": "completed"},
                {"target_date": "2026-12-21", "status": "completed"},
                {"target_date": "2026-12-21", "status": "pending"},
                {"target_date": "2026-12-22", "status": "pending"},
            ],
            [
                {"session_date": "2026-12-20", "mode": "focus", "duration_minutes": 50},
                {"session_date": "2026-12-22", "mode": "short_break", "duration_minutes": 5},
            ],
        )
        self.assertEqual(cal["2026-12-20"]["status"], "complete")
        self.assertEqual(cal["2026-12-20"]["focus_minutes"], 50)
        self.assertEqual(cal["2026-12-21"]["status"], "partial")
        self.assertEqual(cal["2026-12-22"]["status"], "planned")
        self.assertEqual(cal["2026-12-22"]["focus_minutes"], 0)

        # Study streak (today inactive but yesterday active preserves streak)
        st = compute_study_streak({"2026-12-18", "2026-12-19", "2026-12-20", "2026-12-21"}, today_iso="2026-12-22")
        self.assertEqual(st["current_streak"], 4)
        self.assertEqual(st["longest_streak"], 4)
        self.assertFalse(st["active_today"])

        # Countdown
        from datetime import datetime, timezone
        cd = compute_countdown_parts("2027-05-02", now_utc=datetime(2026, 12, 22, 6, 0, tzinfo=timezone.utc))
        self.assertTrue(cd["configured"])
        self.assertFalse(cd["is_past"])
        self.assertGreater(cd["days"], 120)

        # Subject rollup
        summary = compute_subject_summary(
            [{"id": 3, "code": "FR", "name": "Financial Reporting", "paper_number": 1, "is_published": True, "mcq_count": 100}],
            [{"subject_code": "FR", "status": "completed"}, {"subject_code": "FR", "status": "pending"}],
            [{"subject_code": "FR", "status": "completed"}, {"subject_code": "FR", "status": "revised"}],
            [{"subject_code": "FR", "mode": "focus", "duration_minutes": 45}],
            {"FR": {"total_mcqs": 100, "attempted_mcqs": 50, "mastered_mcqs": 25}},
        )
        self.assertEqual(summary[0]["targets_completed"], 1)
        self.assertEqual(summary[0]["checklist_pct"], 100)
        self.assertEqual(summary[0]["focus_minutes"], 45)
        self.assertEqual(summary[0]["mcq_pct"], 25)
        self.assertEqual(summary[0]["overall_pct"], round((100 + 50 + 25) / 3))

    def test_icai_schedule_rules(self):
        from datetime import datetime, timezone
        from app.domain.icai_schedule import (
            build_schedule_payload,
            resolve_ca_final_exam_date,
            validate_ca_final_attempt,
            validate_spom_date,
        )

        # Official May 2027 CA Final dates (released 21 Dec 2026)
        d_both, t_both, s_both = resolve_ca_final_exam_date("May 2027", "both")
        self.assertEqual((d_both, t_both, s_both), ("2027-05-03", "14:00", "official"))
        d_g1, t_g1, s_g1 = resolve_ca_final_exam_date("May 2027", "group_1")
        self.assertEqual((d_g1, t_g1, s_g1), ("2027-05-03", "14:00", "official"))
        d_g2, t_g2, s_g2 = resolve_ca_final_exam_date("May 2027", "group_2")
        self.assertEqual((d_g2, t_g2, s_g2), ("2027-05-09", "14:00", "official"))

        # Tentative cycles must NOT fabricate exact dates
        d_nov, _, s_nov = resolve_ca_final_exam_date("Nov 2027", "both")
        self.assertIsNone(d_nov)
        self.assertEqual(s_nov, "tentative")

        # Retired thrice-yearly cycles (Sep / Jan) must be rejected for CA Final
        lbl_sep, err_sep = validate_ca_final_attempt("Sep 2027")
        self.assertIsNone(lbl_sep)
        self.assertIn("twice a year", err_sep)
        lbl_jan, err_jan = validate_ca_final_attempt("Jan 2028")
        self.assertIsNone(lbl_jan)
        self.assertIn("May and November", err_jan)

        # SPOM accepts any valid ISO date, rejects malformed dates
        ok_d, ok_err = validate_spom_date("2027-02-14")
        self.assertEqual((ok_d, ok_err), ("2027-02-14", None))
        bad_d, bad_err = validate_spom_date("14-02-2027")
        self.assertIsNone(bad_d)
        self.assertIsNotNone(bad_err)

        # Payload includes official P1-P6 with 4-hour Paper 6 IBS and SPOM dates
        payload = build_schedule_payload(
            {
                "target_attempt": "May 2027",
                "exam_date": "2027-05-03",
                "prefs": {
                    "icai_schedule": {
                        "ca_final_attempt": "May 2027",
                        "ca_final_group": "both",
                        "spom_dates": {"LAW_SPOM": "2027-01-20", "SCPM_SPOM": ""},
                    }
                },
            },
            now_utc=datetime(2026, 12, 22, 6, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(len(payload["ca_final"]["papers"]), 6)
        ibs = [p for p in payload["ca_final"]["papers"] if p["code"] == "IBS"][0]
        self.assertEqual((ibs["date"], ibs["start_time_ist"], ibs["end_time_ist"], ibs["duration_hours"]), ("2027-05-13", "14:00", "18:00", 4))
        self.assertEqual(payload["ca_final"]["countdown"]["start_time_ist"], "14:00")
        spom_a = [m for m in payload["spom"] if m["code"] == "LAW_SPOM"][0]
        spom_b = [m for m in payload["spom"] if m["code"] == "SCPM_SPOM"][0]
        self.assertEqual(spom_a["booked_date"], "2027-01-20")
        self.assertTrue(spom_a["countdown"]["configured"])
        self.assertIsNone(spom_b["booked_date"])
        self.assertFalse(spom_b["countdown"]["configured"])

        # Legacy invalid target_attempt produces a non-fatal notice on read
        legacy_payload = build_schedule_payload({"target_attempt": "Sep 2027", "exam_date": "", "prefs": {}})
        self.assertIn("May and November", legacy_payload["legacy_attempt_notice"])

    def test_mission_plan_scheduling_and_progress(self):
        from app.domain.mission_plan import (
            apply_mission_action,
            build_mission_payload,
            compute_elapsed_time,
            generate_default_milestones,
        )

        # Backwards schedule from official May 2027 start (132 days from 22 Dec 2026)
        defaults = generate_default_milestones("2027-05-03", today_iso="2026-12-22")
        self.assertEqual(len(defaults), 4)
        self.assertEqual([m["id"] for m in defaults], ["syllabus", "revision_1", "revision_2", "mocks"])
        self.assertLessEqual(defaults[0]["target_date"], defaults[1]["target_date"])
        self.assertLessEqual(defaults[1]["target_date"], defaults[2]["target_date"])
        self.assertLessEqual(defaults[2]["target_date"], defaults[3]["target_date"])
        self.assertEqual(defaults[3]["target_date"], "2027-05-02")
        self.assertTrue(all(not m["completed"] for m in defaults))

        # Short window remains monotonic and capped before exam date
        short_ms = generate_default_milestones("2027-01-05", today_iso="2026-12-22")
        self.assertLessEqual(short_ms[0]["target_date"], short_ms[1]["target_date"])
        self.assertLessEqual(short_ms[1]["target_date"], short_ms[2]["target_date"])
        self.assertLessEqual(short_ms[2]["target_date"], short_ms[3]["target_date"])
        self.assertEqual(short_ms[3]["target_date"], "2027-01-04")

        # Elapsed time is strictly date-based and clamped [0, 100]
        el = compute_elapsed_time("2026-11-01", "2027-05-03", today_iso="2026-12-22")
        self.assertTrue(el["configured"])
        self.assertGreater(el["elapsed_pct"], 20)
        self.assertLess(el["elapsed_pct"], 40)

        # Past target_date MUST surface as overdue, NEVER auto-completed
        past_mp = {
            "prep_start_date": "2026-10-01",
            "milestones": [
                {"id": "syllabus", "title": "Core Syllabus", "target_date": "2026-12-10", "completed": False, "notes": "2 ch left"},
                {"id": "revision_1", "title": "First Revision", "target_date": "2027-03-20", "completed": False},
                {"id": "revision_2", "title": "Second Revision", "target_date": "2027-04-15", "completed": False},
                {"id": "mocks", "title": "Mock Tests & Final Preparation", "target_date": "2027-05-02", "completed": False},
            ],
        }
        payload = build_mission_payload(
            {"prefs": {"mission_plan": past_mp}},
            exam_date="2027-05-03",
            attempt_label="May 2027",
            checklist=[{"status": "completed"}, {"status": "not_started"}],
            revisions=[{"status": "scheduled", "stage": 2}, {"status": "scheduled", "stage": 1}],
            mocks_completed=3,
            today_iso="2026-12-22",
        )
        m1, m2, _, m4 = payload["milestones"]
        self.assertEqual(m1["title"], "Core Syllabus")
        self.assertFalse(m1["completed"])
        self.assertEqual(m1["state"], "overdue")
        self.assertTrue(m1["is_current"])
        self.assertEqual(m1["linked_pct"], 50)
        self.assertEqual(m2["state"], "upcoming")
        self.assertEqual(m4["linked_label"], "3 mocks")
        self.assertEqual(payload["overdue_count"], 1)

        # Toggle + edit + validation + reset
        toggled, err = apply_mission_action(past_mp, {"action": "toggle", "id": "syllabus"}, "2027-05-03", today_iso="2026-12-22")
        self.assertIsNone(err)
        self.assertTrue(toggled["milestones"][0]["completed"])

        _, bad_ps_err = apply_mission_action(past_mp, {"action": "prep_start", "prep_start_date": "2027-06-01"}, "2027-05-03")
        self.assertIsNotNone(bad_ps_err)

        _, bad_title_err = apply_mission_action(past_mp, {"id": "syllabus", "title": "X"}, "2027-05-03")
        self.assertIsNotNone(bad_title_err)

        reset_mp, reset_err = apply_mission_action(toggled, {"action": "reset_defaults"}, "2027-05-03")
        self.assertIsNone(reset_err)
        self.assertNotIn("milestones", reset_mp)

        # Exact Days Left / Originally Allotted Days formula check
        from datetime import date
        self.assertEqual(m1["allotted_days"], (date.fromisoformat("2026-12-10") - date.fromisoformat("2026-10-01")).days)
        self.assertEqual(m1["days_left"], -12)
        self.assertEqual(m1["overdue_days"], 12)
        self.assertEqual(m2["allotted_days"], (date.fromisoformat("2027-03-20") - date.fromisoformat("2026-12-10")).days)
        # Moving today forward MUST NOT alter originally allotted days
        payload_later = build_mission_payload(
            {"prefs": {"mission_plan": past_mp}},
            exam_date="2027-05-03",
            attempt_label="May 2027",
            today_iso="2027-01-05",
        )
        self.assertEqual(payload_later["milestones"][1]["allotted_days"], m2["allotted_days"])

    def test_personalization_and_calendar_events(self):
        from app.domain.personalization import get_personalized_subjects, merge_sr_settings, normalize_sr_settings
        from app.domain.study_room import validate_calendar_event

        # Group I only + SPOM A cleared -> only FR, AFM, AUDIT, SCPM_SPOM active
        p_g1 = get_personalized_subjects("group_1", {"LAW_SPOM": "cleared", "SCPM_SPOM": "pending"})
        self.assertEqual(p_g1["active_codes"], ["FR", "AFM", "AUDIT", "SCPM_SPOM"])
        self.assertEqual([x["code"] for x in p_g1["completed_spom"]], ["LAW_SPOM"])
        self.assertFalse(p_g1["all_spom_completed"])

        # Group II only + both SPOM cleared -> only DT, IDT, IBS active
        p_g2 = get_personalized_subjects("group_2", {"LAW_SPOM": "cleared", "SCPM_SPOM": "exempt"})
        self.assertEqual(p_g2["active_codes"], ["DT", "IDT", "IBS"])
        self.assertTrue(p_g2["all_spom_completed"])

        # Settings merge + validation
        base = normalize_sr_settings({})
        nxt, err = merge_sr_settings(base, {
            "profile_configured": True,
            "start_beep_enabled": False,
            "clock_format": "24h",
            "calendar_view": "week",
            "pomo_durations": {"focus": 50},
            "quote_index": 3,
            "show_top_nav": True,
            "default_landing": "study-room",
        })
        self.assertIsNone(err)
        self.assertTrue(nxt["profile_configured"])
        self.assertFalse(nxt["start_beep_enabled"])
        self.assertEqual(nxt["clock_format"], "24h")
        self.assertEqual(nxt["calendar_view"], "week")
        self.assertEqual(nxt["pomo_durations"]["focus"], 50)
        self.assertTrue(nxt["show_top_nav"])
        self.assertFalse(base["show_top_nav"])
        self.assertEqual(base["default_landing"], "home")
        self.assertEqual(nxt["default_landing"], "study-room")
        _, bad_land = merge_sr_settings(base, {"default_landing": "invalid"})
        self.assertIsNotNone(bad_land)
        _, bad_err = merge_sr_settings(base, {"clock_format": "16h"})
        self.assertIsNotNone(bad_err)

        # Calendar event validation
        ev, ev_err = validate_calendar_event({
            "title": "Ind AS 115 Deep Dive",
            "category": "revision",
            "subject_code": "FR",
            "event_date": "2027-01-15",
            "start_time": "09:30",
            "end_time": "11:00",
            "duration_minutes": 90,
        })
        self.assertIsNone(ev_err)
        self.assertEqual(ev["category"], "revision")
        _, bad_ev_err = validate_calendar_event({"title": "X"})
        self.assertIsNotNone(bad_ev_err)

    def test_unified_recommendations_single_source(self):
        from app.domain.recommendations import compute_next_recommendations

        res = compute_next_recommendations(
            chapter_signals=[
                {"subject_code": "FR", "chapter_code": "FR_115", "chapter_name": "Ind AS 115", "total_mcqs": 12, "attempted": 6, "correct": 2, "due_count": 3, "needs_practice": 4, "guess_flagged": 2, "weightage": "8 - 10 Marks"},
                {"subject_code": "DT", "chapter_code": "DT_PGBP", "chapter_name": "PGBP", "total_mcqs": 20, "attempted": 0, "correct": 0, "due_count": 0, "needs_practice": 0, "guess_flagged": 0, "weightage": 20},
                {"subject_code": "AFM", "chapter_code": "AFM_FX", "chapter_name": "Forex", "total_mcqs": 10, "attempted": 4, "correct": 1, "due_count": 0, "needs_practice": 3, "guess_flagged": 1, "weightage": 12},
            ],
            revisions=[
                {"id": 9, "subject_code": "AFM", "topic_title": "Interest Rate Swaps", "stage": 2, "due_date": "2026-12-20", "status": "scheduled"},
                {"id": 10, "subject_code": "DT", "topic_title": "Transfer Pricing", "stage": 1, "due_date": "2026-12-20", "status": "scheduled"},
            ],
            learner_totals={"total_attempts": 10, "due_questions": 3, "mastered": 2, "needs_practice": 7},
            active_subject_codes=["FR", "AFM"],
            today_iso="2026-12-23",
            limit=3,
        )
        # Group I personalization filters out DT completely
        self.assertTrue(all(item["subject_code"] != "DT" for item in res["queue"]))
        # Due spaced-repetition items with low confidence take top priority
        self.assertEqual(res["next_action"]["kind"], "due_review")
        self.assertEqual(res["next_action"]["chapter_code"], "FR_115")
        self.assertEqual(res["learner_state"]["revisions_due"], 1)

    def test_content_audit_and_approval_gate(self):
        from app.domain.content_audit import audit_mcq, normalize_review_status, summarize_content_audit

        self.assertEqual(normalize_review_status("Reviewed"), "needs_review")
        self.assertEqual(normalize_review_status("approved"), "approved")

        good = audit_mcq({
            "id": 1, "set_name": "A", "chapter_code": "A_DIR", "chapter_id": 10,
            "question": "Valid question?",
            "option_a": "Correct", "option_b": "Wrong 1", "option_c": "Wrong 2", "option_d": "Wrong 3",
            "correct_option": "A",
            "explanation": "Under Section 149 of the Companies Act, 2013, the statutory board composition rule applies.",
            "why_incorrect_b": "Applies only to listed entities with turnover above the prescribed threshold.",
            "why_incorrect_c": "Relates to Section 152 rotational director retirement rules.",
            "why_incorrect_d": "Misstates the cooling-off period under Schedule IV.",
            "section_ref": "Sec 149", "review_status": "needs_review",
        })
        self.assertTrue(good["can_approve"])
        self.assertEqual(good["quality_score"], 100)

        bad = audit_mcq({
            "id": 2, "set_name": "FR", "chapter_code": "FR_115", "chapter_id": None,
            "option_a": "A", "option_b": "B", "option_c": "C", "option_d": "D",
            "correct_option": "B", "explanation": "Short.",
            "why_incorrect_a": "Central Government approval is not applicable here.",
            "why_incorrect_c": "", "why_incorrect_d": "",
            "review_status": "draft",
        })
        self.assertFalse(bad["can_approve"])
        self.assertIn("short_explanation", bad["issues"])
        self.assertIn("missing_chapter_mapping", bad["issues"])
        self.assertEqual(bad["missing_distractors"], ["C", "D"])
        self.assertEqual(bad["boilerplate_distractors"], ["A"])

        summary = summarize_content_audit([
            {"id": 1, "set_name": "A", "chapter_code": "A_DIR", "chapter_id": 10, "option_a": "A", "option_b": "B", "option_c": "C", "option_d": "D", "correct_option": "A", "explanation": "X" * 50, "why_incorrect_b": "R1", "why_incorrect_c": "R2", "why_incorrect_d": "R3", "section_ref": "S1", "review_status": "approved"},
            {"id": 2, "set_name": "FR", "chapter_code": "FR_115", "chapter_id": None, "option_a": "A", "option_b": "B", "option_c": "C", "option_d": "D", "correct_option": "B", "explanation": "Short", "review_status": "Reviewed"},
        ])
        self.assertEqual(summary["total"], 2)
        self.assertEqual(summary["approvable"], 1)
        self.assertEqual(summary["by_status"]["approved"], 1)
        self.assertEqual(summary["by_status"]["needs_review"], 1)

    def test_academic_quality_engine(self):
        from app.domain.academic_quality import (
            COGNITIVE_LEVELS,
            QUESTION_TYPES,
            TRAP_TAXONOMY,
            build_coverage_matrix,
            classify_mcq_metadata,
            detect_duplicates,
            rank_last_mile_mcqs,
            score_mcq_academic,
        )

        self.assertEqual(len(QUESTION_TYPES), 12)
        self.assertEqual(len(COGNITIVE_LEVELS), 5)
        self.assertEqual(len(TRAP_TAXONOMY), 30)

        strong = {
            "id": 101,
            "set_name": "IDT",
            "chapter_code": "IDT_CH01",
            "chapter_id": 50,
            "topic": "Supply & ITC Matrix",
            "question": "Compare (1) Zero-rated export, (2) Exempt supply under N/N 12/2017, and (3) Non-taxable diesel except where exempted by Finance Act 2025 amendment. What is the ITC and Aggregate Turnover consequence?",
            "option_a": "Zero-rated allows full ITC; exempt and non-taxable block ITC but remain in Aggregate Turnover.",
            "option_b": "All three block ITC and are excluded from Aggregate Turnover under Section 2(6).",
            "option_c": "Only exempt supplies block ITC; non-taxable supplies allow unrestricted credit under Section 16.",
            "option_d": "Zero-rated is excluded from Aggregate Turnover despite earning full refund of input tax.",
            "correct_option": "A",
            "explanation": "Section 2(47) includes exempt, nil-rated and non-taxable supplies within exempt supply, blocking attributable ITC under Section 17(2). Section 2(6) includes all four in Aggregate Turnover.",
            "why_incorrect_b": "Zero-rated supplies allow full ITC and all outward supplies enter Aggregate Turnover.",
            "why_incorrect_c": "Non-taxable supplies are expressly part of exempt supply under Section 2(47).",
            "why_incorrect_d": "Zero-rated exports are included in Aggregate Turnover under Section 2(6).",
            "section_ref": "Sec 2(6), 2(47), 17(2) CGST Act",
            "exam_tip": "Exam Trap: Non-taxable supplies block ITC yet still push Aggregate Turnover over the threshold.",
            "source_tag": "Conceptual Framework",
            "difficulty": "Hard",
            "attempt": "May 2027",
            "review_status": "needs_review",
        }
        meta = classify_mcq_metadata(strong)
        self.assertEqual(meta["amendment_sensitive"], 1)
        self.assertIn(meta["trap_category"], TRAP_TAXONOMY)
        self.assertIn(meta["question_type"], QUESTION_TYPES)
        self.assertGreaterEqual(meta["cognitive_level"], 3)

        sc = score_mcq_academic(strong)
        self.assertTrue(sc["can_approve"])
        self.assertGreaterEqual(sc["score_100"], 90)
        self.assertEqual(sc["tier"], "excellent")
        self.assertEqual(sc["remediation_action"], "retain")

        # Critical failure overrides high score
        bad_key = {**strong, "id": 102, "correct_option": "Z"}
        sc_bad = score_mcq_academic(bad_key)
        self.assertFalse(sc_bad["can_approve"])
        self.assertIn("invalid_answer_key", sc_bad["critical_failures"])
        self.assertEqual(sc_bad["remediation_action"], "replace")

        # Duplicate detection
        dup = {**strong, "id": 103}
        pairs = detect_duplicates([strong, dup])
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["kind"], "prefix_exact")

        # Coverage matrix flags critical gap & empty chapter honestly
        matrix = build_coverage_matrix(
            [
                {"set_name": "IDT", "code": "IDT_CH01", "name": "Supply"},
                {"set_name": "IDT", "code": "IDT_CH02", "name": "Charge"},
            ],
            [strong],
        )
        statuses = {c["chapter_code"]: c["coverage_status"] for c in matrix["chapters"]}
        self.assertEqual(statuses["IDT_CH01"], "critical_gap")
        self.assertEqual(statuses["IDT_CH02"], "empty")

        # Last-mile ranking puts mistakes/guesses above mastered items
        mastered_q = {**strong, "id": 201, "amendment_sensitive": 0, "question": "Routine provision recall?", "source_tag": "ICAI BoS Module"}
        weak_q = {**strong, "id": 202}
        ranked = rank_last_mile_mcqs(
            [mastered_q, weak_q],
            learner_state_by_id={
                201: {"attempts": 4, "correct": 4, "mastery": "Mastered", "last_confidence": "sure"},
                202: {"attempts": 2, "correct": 0, "mastery": "Weak", "last_confidence": "guess"},
            },
            mistake_ids={202},
            count=2,
        )
        self.assertEqual(ranked[0]["id"], 202)


if __name__ == "__main__":
    unittest.main(verbosity=2)
