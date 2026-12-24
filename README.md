# PrepLedger — CA Final & SPOM Study & Mock-Test Platform

PrepLedger is a productivity, practice, and CBT mock-test platform covering **SPOM Set A** (`LAW_SPOM`), **SPOM Set B** (`SCPM_SPOM`), and all **6 CA Final papers** (`FR`, `AFM`, `AUDIT`, `DT`, `IDT`, `IBS`) with `748` curated MCQs, case scenarios, and a focused Study Room.

## Key Modules
- **Dashboard & Command Palette (`Ctrl+K`):** Daily goal ring, streak tracker, adaptive exam countdown/heatmap, weak-chapter 1-click drill, resume-where-you-left-off, post-exam result check-in, and fast keyboard navigation across papers, drills, Study Room, and themes.
- **Practice & CBT Mock Engine:** 10 practice modes, spaced repetition (`1, 3, 7, 21` days), confidence tracking, linked case-study groups, server-authoritative timers & grading, section-weighted mocks, and offline retry queue.
- **Study Room (Lazy-Loaded Workspace):** Three-zone desk with countdown & editable milestones, Pomodoro timer with chimes, Google Calendar-style Day/Week/Month/Agenda views, targets, syllabus checklist, revision planner, and reminder watcher.
- **Security & Admin Console (`/admin`):** HttpOnly sessions, CSRF, PBKDF2 passwords, Google Sign-In, TOTP 2FA, owner/admin RBAC hierarchy, step-up verification, encrypted/redacted backups, user/session management, and full MCQ edit/delete/report/audit workflows (`mcq_versions` archival).

## Architecture Overview
See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full module diagram and data-flow map.
- `server.py` (thin entrypoint) + `app/http/{runtime,helpers,routes_get,routes_post}.py`
- `database.py` (thin compatibility facade) + `app/db/{connection,schema,auth_repo,content_repo,learning_repo,admin_repo}.py`
- `app/domain/` — pure typed business rules (`mastery`, `readiness`, `scoring`, `permissions`, `totp`, `content_audit`, `icai_schedule`, `mission_plan`, `study_room`, etc.)
- `public/src/` — code-split React 19 UI (`react-app.jsx` core shell + lazy `study-room-entry.jsx` workspace) built via `esbuild` in `<150ms`
- `private_admin/` — isolated Admin Console assets (served exclusively via permission-checked `/admin` routes)

## Quick Start (Local SQLite)
```bash
pip install -r requirements.txt
npm install
npm run build
python server.py
```
Open `http://localhost:8080`. Set `DATABASE_URL` in `.env` (see `.env.example`) for Neon PostgreSQL.

## Quality Gate & Verification
```bash
npm run build && npm run check
```
Runs 11 automated gates + secrets scan (compile checks across all modules, unit/property tests, PostgreSQL adapter tests, query budgets, guest identity, auth/CSRF/IDOR, reliability/cache, E2E V1 journey, 43-check Admin Security Audit, Playwright adaptive UI across 7 viewports, and bundle-size/CSS hygiene).
