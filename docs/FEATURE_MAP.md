# PrepLedger Feature Map (`docs/FEATURE_MAP.md`)

| Feature | Backend / Domain | UI Entry Point | Verification |
| :--- | :--- | :--- | :--- |
| **Exam Lock Header** | `syncExamSetLock()` | Slim `#pl-locked-set-banner` (SVG lock, Exit, paper, Q X/Y, timer, star, report) | `tests/test_ui_adaptive.py` (390px & 1440px) |
| **Phone Drill & Feedback Card** | `renderPracticeQuestion()`, `_renderPracticeFeedback()`, `docs/CONTENT_REVIEW.md` | Chapter name chip, collapsed case box, safe-area sticky bar, conditional `Why?` | `tests/test_ui_adaptive.py` |
| **Timed CBT Mock Simulator & Pre-Test** | `create_server_mock_session`, `score_server_mock_session` | `Mocks` tab -> Pre-Test Instructions -> 2x2 palette legend -> Recent Mocks | `tests/test_ui_adaptive.py` (1440x720), `tests/test_e2e_v1.py` |
| **First-Run Dashboard & React 19 UI** | `GET /api/v1/dashboard`, `compute_heatmap_mode` | `public/src/react-app.jsx` (`Start here` checklist, SVG Daily Goal ring, Weak Chapters) | `tests/test_ui_adaptive.py` |
| **Self-Hosted Fonts & Design System** | `public/fonts/fonts.css`, `public/design-system.css` | Lora & Plus Jakarta Sans woff2, SVG icon set, `>= 44px` touch tap targets | `tests/test_ui_adaptive.py` |
| **Speed & Lazy-Loaded Bundles** | `package.json` (`esbuild`), `docs/PERFORMANCE_REPORT.md` | 52.5 KB gz first-load CSS+JS; lazy GSI, React, features, and `/admin` | `docs/PERFORMANCE_REPORT.md` |
| **Legal, Trust & Install Pages** | `app/legal_pages.py`, `server.py` | `/privacy`, `/terms`, `/disclaimer`, `/cookies`, `/delete-account`, `/install`, `/sitemap.xml` | `app/legal_pages.py` smoke check |
| **Production Seed Export & Loader** | `data/*.json`, `scripts/load_seed_data.py` | Full 348 MCQs, 20 chapters, 25 topics, 36 handbook rows | `scripts/verify_seed_counts.py` |
| **Admin User Console** | `admin_list_users()`, `admin_get_user_detail()` | `/admin` Users table (Joined, Last Login, Activity, `⋮` actions menu) | Live Neon Postgres + `tests/test_auth_and_security.py` |
| **CA Final Study Room (3-Zone Desk)** | `app/domain/study_room.py`, `app/domain/mission_plan.py`, `app/domain/personalization.py`, `app/study_room_repo.py` (Migrations `008`–`009`), snapshot cache + `X-Return-Snapshot: 1` | Default landing (`body.sr-workspace-active`), floating top-centre nav notch (`Alt+N`), Left countdown/milestones, Centre Pomodoro/beep/quote, Right isolated `LiveClock` & Calendar (`M/W/D/A` + DnD), vertical rail & drawers | `tests/test_unit_domain.py`, `scripts/check.py`, `tests/test_ui_adaptive.py`, `verify_study_room_v2.py` |
| **CA Final Mission Countdown** | `app/domain/mission_plan.py`, `POST /api/v1/study-room/mission`, `user_preferences.prefs_json.mission_plan` | `MissionCountdown.jsx` (`190–220px` hero, time-elapsed bar, 4-stage milestone journey, modals) | `tests/test_unit_domain.py`, `verify_study_room.py` |
| **ICAI Exam Schedule Bylaws** | `app/domain/icai_schedule.py`, `user_preferences.prefs_json.icai_schedule` | Mission Settings & Timetable modals (official May 2027 timetable + SPOM Set A/B slot dates), Settings & Onboarding | `tests/test_unit_domain.py`, `verify_study_room.py` |
