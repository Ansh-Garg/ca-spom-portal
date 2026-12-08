# PrepLedger — CA Final SPOM Practice & Mocks

PrepLedger is an exam-focused study platform for **ICAI CA Final SPOM** (**Set A: Corporate & Economic Laws** and **Set B: Strategic Cost & Performance Management**).

## Key Features
- **Authentication & Isolation:** Guest ID + PBKDF2 password + 8 one-time recovery codes, Google Sign-In, unique `@handle` claiming, server-side HttpOnly sessions, CSRF protection, and strict per-user data isolation.
- **Dashboard & Onboarding:** Exam countdown, daily streak (1 grace day), daily goal ring, 90-day heatmap, weak-chapter 1-click drill, resume-where-you-left-off, and achievements.
- **Practice Engine:** 10 modes, spaced repetition (`1, 3, 7, 21` days), confidence tags (`Sure`/`Unsure`/`Guess`), issue reporting, offline retry queue with idempotency keys, and device-adaptive inline/sheet feedback.
- **CBT Mock Simulator:** ICAI section-weighted mocks, server-authoritative timer & crash resume, palette drawer on phones, 5m/1m warnings, and sectional scorecards.
- **Mistakes Book & Handbook:** Auto-promotion after 3 consecutive correct answers, reason tags, notes, CSV/print export, collapsible handbook, and Admin moderation console.

## Quick Start (Local SQLite)
```bash
pip install -r requirements.txt
python server.py
```
Open `http://localhost:8080`. Set `DATABASE_URL` in `.env` (see `.env.example`) for Neon Postgres.

## Tests & Operations
- Build & Check (Node + Python): `npm run build && npm test && npm run check`
- Unified Python Check: `python scripts/check.py`
- Auth & Security: `python tests/test_auth_and_security.py`
- Reliability & Cache: `python tests/test_reliability_and_cache.py`
- Responsive & Adaptive UI (Playwright): `python tests/test_ui_adaptive.py`
- Operations & Backup Runbook: `docs/RUNBOOK.md`
