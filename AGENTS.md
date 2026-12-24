# AGENTS.md — Standing Instructions for PrepLedger Coding Agents

## 1. Project Purpose
PrepLedger (`https://ca-spom-portal.onrender.com/`) is a CA Final & SPOM practice & mock-test portal covering SPOM Set A (`LAW_SPOM`), SPOM Set B (`SCPM_SPOM`), and the 6 CA Final syllabus papers (`FR`, `AFM`, `AUDIT`, `DT`, `IDT`, `IBS`).

## 2. Architecture & Folder Map
- `config.py`: 12-factor environment configuration.
- `server.py` + `app/http/`: Thin entrypoint over `runtime.py` (TTL cache, admin rate limiter), `helpers.py` (auth/CSRF/RBAC/step-up, gzip/ETag/immutable chunk serving), `routes_get.py`, and `routes_post.py`.
- `database.py` + `app/db/`: Thin compatibility facade over `connection.py` (dual SQLite/Neon Postgres adapter, pool, retries, backups), `schema.py` (migrations `001`–`007`), `auth_repo.py`, `content_repo.py`, `learning_repo.py`, and `admin_repo.py`.
- `app/study_room_repo.py`, `app/backup_service.py`, `app/legal_pages.py`: Feature-specific services.
- `app/domain/`: Pure, strictly typed domain logic (`mastery.py`, `handles.py`, `readiness.py`, `scoring.py`, `permissions.py`, `totp.py`, `content_audit.py`, `study_room.py`, `icai_schedule.py`, `mission_plan.py`, `recommendations.py`, etc.).
- `app/observability/`: `metrics.py` (`Server-Timing`, query counts, slow-query log >100ms, 24h/7d System Health).
- `public/`: Static landing & app shell (`design-system.css`, `adaptive.css`, `app.js`, `features.js`, `strings.json`, `sw.js`) + code-split React 19 UI in `public/src/` (`react-app.jsx` core shell + lazy `study-room-entry.jsx` workspace) built into `public/dist/` via `esbuild`.
- `private_admin/`: Isolated Admin Console (`admin.html`, `admin.js`, `admin.css`), unreachable by static serving.
- `data/` + `scripts/seed_subject_banks.py`: Single source of truth for all 8 paper question banks (`748` MCQs), auto-seeded idempotently on startup.
- `tests/`: Fast unit/property tests (`test_unit_domain.py`), PG adapter (`test_pg_adapter.py`), characterization/budget (`test_characterization.py`), guest identity (`test_guest_identity.py`), auth/security (`test_auth_and_security.py`), reliability/cache (`test_reliability_and_cache.py`), E2E V1 (`test_e2e_v1.py`), Admin security audit (`test_admin_security_audit.py`), Playwright adaptive UI (`test_ui_adaptive.py`).

## 3. Commands
- Run locally (SQLite): `python server.py`
- Run unified check (`make check`): `python scripts/check.py`
- Run fast unit tests: `python tests/test_unit_domain.py`
- Backup Neon DB: `python scripts/backup_restore.py backup`

## 4. Coding, Security & Performance Rules
- **Single source of truth:** All learner attempts write to `attempt_events`, `question_state`, and `daily_stats`. Never invent parallel counters.
- **Security:** Every protected `/api/*` route requires HttpOnly session auth (`401`) and CSRF (`403` on POST/DELETE); admin/bulk routes enforce `is_admin` (`403`). Never expose stack traces or secrets.
- **Performance budgets (`perf-budgets.json`):** Static files = `0` DB queries; `/healthz` = `0` DB queries; cached global endpoints = `0` DB queries; warm API `p95 < 300ms`.
- **Content style (`docs/CONTENT_STYLE.md`):** British/Indian English, `en-IN` numbers/dates, neutral tone, no exclamation marks or hype, independent study aid disclaimer.
- **Self-improvement rule (Iter 1–5):** Every new domain rule goes in `app/domain/*` with `from __future__ import annotations` and unit tests in `tests/test_unit_domain.py` before wiring into `database.py` or `server.py`.

## 5. Definition of Done
- [ ] Unit, characterization, and relevant Playwright/E2E tests pass (`python scripts/check.py`).
- [ ] DB backed up before any schema migration.
- [ ] No console errors, no horizontal overflow on mobile (`360px`–`1280px`), tap targets `>= 44px`.
- [ ] `docs/CHANGELOG.md` and relevant `docs/` updated.
