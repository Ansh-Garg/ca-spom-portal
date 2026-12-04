# PrepLedger Efficiency & Self-Improvement Report (`docs/reports/efficiency-2026-12-04.md`)

## 5-Iteration Self-Improvement Loop (Measure -> Test -> Fix -> Re-measure)

| Iteration | Target Bottleneck / Defect | Metric Before | Change Applied | Metric After | Kept? |
|---|---|---|---|---|---|
| 1 | Static assets (`/`, `/styles.css`, `/app.js`) hitting DB auth & uncached | `1,934–2,260 ms`, 3 SQL, no gzip/ETag | Bypass DB auth on static files + gzip + ETag + `max-age=86400` | **4.6–6.8 ms**, `0` SQL, ~80% smaller | ✅ Yes |
| 2 | Mock submit (`save_attempt`) opening 101 connections + `AmbiguousColumn` on re-attempt | Crash on re-attempt / >30s timeout | 1-transaction atomic `save_attempt` + qualified `ON CONFLICT` columns | **1 transaction**, `0` errors, idempotent | ✅ Yes |
| 3 | `get_stats()` (10 SQL) & `get_bank_coverage()` (5 SQL) + redundant auth JOIN | `5,258 ms` / 13 SQL | Consolidated `get_stats` (3 SQL), `get_bank_coverage` (1 SQL), `get_session_and_profile` (1 JOIN) + TTL cache | **1,062 ms** (1 SQL auth check) / `0` SQL cached | ✅ Yes |
| 4 | Mobile duplicate action bars & obscured options on `<768px` | 2 action rows + hidden check button | Single sticky bottom bar (`#btn-practice-primary-mobile`), inline 1-line feedback, `0px` overflow | **6/6 viewports PASS**, `0px` overflow | ✅ Yes |
| 5 | SQLite `INSERT INTO ... SELECT ... ON CONFLICT` syntax error in Migration 004 + missing `Server-Timing` | `sqlite3.OperationalError` in `test_characterization.py` | `INSERT OR IGNORE INTO ... SELECT` + `app/observability/metrics.py` (`Server-Timing` + query budgets) | **5/5 unit + 2/2 characterization PASS in 1.07s** | ✅ Yes |

## Standing Rule Added to `AGENTS.md`
Every new domain rule is extracted into `app/domain/*` with `from __future__ import annotations` and covered by fast `<1s` unit tests in `tests/test_unit_domain.py` before wiring into `database.py` or `server.py`.
