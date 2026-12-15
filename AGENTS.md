# AGENTS.md — Standing Instructions for PrepLedger Coding Agents

## 1. Project Purpose
PrepLedger (`https://ca-spom-portal.onrender.com/`) is a CA Final & SPOM practice & mock-test portal covering SPOM Set A (`LAW_SPOM`), SPOM Set B (`SCPM_SPOM`), and the 6 CA Final syllabus papers (`FR`, `AFM`, `AUDIT`, `DT`, `IDT`, `IBS`).

## 2. Architecture & Folder Map
- `config.py`: 12-factor environment configuration.
- `server.py`: HTTP server, `/api/v1/*` + legacy `/api/*` router, gzip/ETag caching, CSRF & security headers, `Server-Timing`.
- `database.py`: Dual SQLite/Neon Postgres adapter, versioned migrations (`001`–`007`), repositories.
- `app/domain/`: Pure, strictly typed domain logic (`mastery.py`, `handles.py`, `readiness.py`, `scoring.py`).
- `app/observability/`: `metrics.py` (`Server-Timing`, query counts, slow-query log >100ms, 24h/7d System Health).
- `public/`: Static landing & app shell (`design-system.css`, `adaptive.css`, `app.js`, `features.js`, `strings.json`, `sw.js`).
- `tests/`: Fast unit/property tests (`test_unit_domain.py`), characterization/budget tests (`test_characterization.py`), auth/security (`test_auth_and_security.py`), reliability/cache (`test_reliability_and_cache.py`), E2E V1 (`test_e2e_v1.py`), Playwright adaptive UI (`test_ui_adaptive.py`).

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
