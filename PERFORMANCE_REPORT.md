# PrepLedger Performance & Reliability Report

## Architecture & Budgets (`perf-budgets.json`)
- **Static assets:** `0` DB queries, gzipped, cached with `ETag` (`304 Not Modified`) and Service Worker (`prepledger-static-v20261204b`).
- **Health endpoint (`/healthz`):** `0` DB queries (`200 OK` fast path for Render).
- **Dashboard screen:** Uses `2` parallel API calls (`/api/v1/dashboard` + `/api/v1/today`), within the `<= 3` API calls/screen budget.
- **Dashboard caching:** `_TTLCache` (`45s` TTL per `(user_id, set_name)`), invalidated immediately on any write (`attempt`, `bookmark`, `notes`, `preferences`).
- **Query-count & latency instrumentation:** `app/observability/metrics.py` emits `Server-Timing` headers on every response and logs slow queries `> 100ms`, exposed to admins at `/api/admin/system-health`.

## Latest Measured Verification
- `python scripts/check.py` (SQLite characterization & budgets):
  - `tests/test_unit_domain.py`: `8/8` passed in `0.014s`.
  - `tests/test_characterization.py`: `2/2` passed in `1.626s` (verifying `/healthz`, `/api/config/public`, `/api/landing/stats`, `/api/v1/dashboard`, `Server-Timing`, and N+1 query budgets).
