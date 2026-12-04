# PrepLedger — Neon Postgres & Full-Stack Performance Audit (`docs/DB_AUDIT.md`)

**Date:** 2026-12-04  
**Target:** `https://ca-spom-portal.onrender.com/` + Neon Postgres (`us-east-2`)  
**Audit Scope:** Config, Write Path, Read Path, User Management, Performance (`EXPLAIN ANALYZE` + 20-user load test), Data Integrity.

---

## 1. Configuration & Region Audit

| Item | Observed Evidence | Status |
|---|---|---|
| Active DB Driver | `config.IS_POSTGRES = True` when `DATABASE_URL` is set (`ep-dawn-dawn-bdhsjvll-pooler.c-8.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require`) | ✅ Pooled URL (`-pooler.`) with `sslmode=require` |
| Direct URL for migrations | No separate `DIRECT_DATABASE_URL` configured; `init_db()` & migrations run through the pooled URL | ⚠️ **Medium** — Add `DIRECT_DATABASE_URL` support for migrations/DDL |
| Pool configuration | `ConnectionPool(min_size=1, max_size=20, timeout=15.0, max_idle=120.0, max_lifetime=600.0)` | ⚠️ **Medium** — Lacks `check=ConnectionPool.check_connection` for Neon scale-to-zero idle drops; earlier deploy had `max_size=10`, no `timeout` on `getconn()`, and no `__del__` cleanup causing `502` after 30.34s `PoolTimeout` |
| Local DB leftovers | `spom.db` (0 bytes) and `spom_portal.db` (1.4 MB) exist locally; ignored in prod when `DATABASE_URL` is set | ℹ️ Clean up 0-byte `spom.db`; ensure `.gitignore` excludes `*.db` |
| Render vs Neon Region | Neon is `us-east-2` (AWS Ohio); Render service responds via Cloudflare (`CF-RAY: ...-DEL` from India, `SimpleHTTP/0.6 Python/3.14.10`). Verify Render web service region is **Ohio (`us-east-2`)** or **Virginia (`us-east-1`)** (if Render is in Oregon `us-west-2`, every SQL round-trip adds ~65 ms cross-US latency). | ⚠️ **Check Render Dashboard** |

---

## 2. Write Path Audit (Progress Saving)

| Flow | Root Cause & Evidence | Severity | Planned Fix |
|---|---|---|---|
| **Re-attempting MCQs (`record_mistake`, `record_question_progress`)** | `ON CONFLICT(user_id, mcq_id) DO UPDATE SET incorrect_count = incorrect_count + 1` and `attempt_count = attempt_count + 1` fail on Postgres with `AmbiguousColumn: column reference "incorrect_count" is ambiguous` / `column reference "attempt_count" is ambiguous` (verified live on Neon). | 🔴 **Critical** | Qualify target table columns (`mistakes_book.incorrect_count`, `question_progress.attempt_count`, etc.) |
| **Mock submission (`save_attempt`)** | Inserts `attempts`, commits & closes, then loops over up to 50 questions opening **2 separate connections/transactions per question** (~101 connections total). Any mid-loop failure leaves partial state; causes >30s timeouts. | 🔴 **Critical** | Perform entire `save_attempt` + `mistakes_book` + `question_progress` in **one single transaction** using batched `executemany` / bulk upserts |
| **Practice attempt UI (`app.js:2765`)** | Fire-and-forget `this.apiFetch('/api/record-practice-attempt', ...).then(...)` does not check `res.ok`, shows no `Saving / Saved / Failed, retrying` state, has no idempotency key, and loses progress if offline/503. | 🔴 **Critical** | Add explicit save-status indicator, idempotency key (`client_event_id`), and persistent `localStorage` retry queue |
| **Other writes (`toggleBookmark`, `markFlashcardProgress`, `updateMistakeStatus`, `toggleTopicRevised`)** | Functions in `database.py` lack `try / except / rollback / finally: conn.close()`, and `app.js` doesn't queue failed writes on transient 5xx/offline. | 🟠 **High** | Wrap all DB writes in explicit `try / commit / except rollback / finally close` + client retry queue |
| **Mock in-progress state** | Mock answers are only saved on final submit, not periodically/on question change. | 🟠 **High** | Batch-save mock draft progress to `localStorage` + debounced server sync on question change / every few seconds |

---

## 3. Read Path Audit

| Issue | Evidence | Severity | Planned Fix |
|---|---|---|---|
| **Static files hit the DB!** | `GET /`, `GET /styles.css`, `GET /app.js` each opened **2 DB connections and ran 3 SQL queries** (`get_authenticated_session()` ran at the top of `do_GET` before checking static files!). | 🔴 **Critical** | Skip `get_authenticated_session()` for static files, `/health*`, `/api/config/public`, and `/api/landing/stats` |
| **Per-request session write + 2nd conn** | `get_session_by_token()` runs `UPDATE sessions SET last_seen_at = CURRENT_TIMESTAMP` + `commit()` on **every single authenticated GET**, followed by a 2nd connection in `get_user_profile()`. | 🔴 **Critical** | Combine session + user lookup into **1 JOIN query**, and throttle `last_seen_at` updates (only update if >5 minutes old) |
| **`get_stats()` runs 10 queries** | 4 separate `COUNT(*)` on `mcqs`, 3 separate queries on `attempts`, plus `bookmarks`, `mistakes_book`, `topics`. | 🟠 **High** | Consolidate into 2–3 aggregate queries using `COUNT(*) FILTER (WHERE ...)` / `SUM(CASE WHEN ...)` + 30–60s per-user cache |
| **`get_bank_coverage()` runs 5 queries** | Runs 4 separate `JOIN` counts and then a 5th `GROUP BY` query that already computes all chapter totals. | 🟠 **High** | Compute totals directly from the single `GROUP BY` query |
| **`/api/user/me` duplicates `/api/stats`** | `/api/user/me` calls `get_stats()`, and `bootstrapAuthenticatedApp()` immediately calls `/api/stats` again. | 🟡 **Medium** | Use per-user short-TTL cache and avoid redundant fetches |

---

## 4. User Management Audit

| Issue | Evidence | Severity | Planned Fix |
|---|---|---|---|
| **`get_user_profile()` & `login_with_credentials()` omit `handle`, `role`, `is_active`** | Both functions select only `user_id, username, auth_type, password_hash, email, name, picture, created_at, last_login_at`. Consequently `profile.get("role")` is always `None` on reload/login (breaking admin access), `is_active` is never enforced, and `handle` is missing. | 🔴 **Critical** | Select all user columns via shared `_USER_SELECT_COLS` / `SELECT *` and `_format_user_row()` |
| **No `UNIQUE` constraint on `users.handle_lower`** | `idx_users_handle_lower` is a non-unique index (`pg_indexes`), allowing race conditions to create duplicate handles if not caught. | 🟠 **High** | Add `CREATE UNIQUE INDEX IF NOT EXISTS uq_users_handle_lower ON users(handle_lower) WHERE handle_lower IS NOT NULL` |
| **Test/bad row in `users`** | `users` contains `user_id = 'StrongPass123!'` from an earlier CLI test; `attempts`/`mistakes_book`/`question_progress` have `'default'` user legacy rows (7 attempts, 43 mistakes, 71 qprog). | 🟡 **Medium** | Clean bad test row in migration; keep `'default'` user row in `users` (or preserve legacy claim) so FK constraints succeed |
| **Missing Foreign Keys & `NOT NULL`** | `attempts.user_id`, `bookmarks.user_id`, `mistakes_book.user_id` allow `NULL`; child tables lack `FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE`. | 🟠 **High** | Backfill/ensure `'default'` user exists, enforce `NOT NULL`, add FK constraints with `ON DELETE CASCADE` |

---

## 5. Performance & `EXPLAIN ANALYZE` Baseline (Before Fixes)

Measured locally against live Neon Postgres (`us-east-2`, ~550 ms RTT from India) and on Render (`https://ca-spom-portal.onrender.com/`):

- **Neon cold/initial connection:** `2021.2 ms` | `SELECT 1`: `551.3 ms`
- **Render warm `/healthz`:** `284–340 ms` | Render cold start (free tier spin-down): ~30–50s (external).

### Top 10 Slowest Endpoints (Baseline, Local -> Neon)

| Rank | Endpoint | Time (ms) | Payload (B) | DB Conns | SQL Queries | Encoding / Cache |
|---|---|---:|---:|---:|---:|---|
| 1 | `GET /api/user/me` | 6,904.5 | 838 | 4 | 17 | `none` / `no-cache` |
| 2 | `GET /api/intelligence/dashboard?set=A` | 5,816.9 | 7,819 | 5 | 11 | `none` / `no-cache` |
| 3 | `GET /api/stats` | 5,258.8 | 372 | 3 | 13 | `none` / `no-cache` |
| 4 | `GET /api/mock-test?set=A&mode=full_mock_50` | 4,439.8 | 81,820 | 4 | 5 | `none` / `no-cache` |
| 5 | `GET /api/readiness?set=A` | 3,868.8 | 476 | 3 | 8 | `none` / `no-cache` |
| 6 | `GET /api/question-bank-coverage?set=A` | 3,866.4 | 4,092 | 3 | 8 | `none` / `no-cache` |
| 7 | `GET /api/landing/stats` | 3,114.2 | 157 | 3 | 5 | `none` / `no-cache` |
| 8 | `GET /api/handbook?set=A` | 2,770.7 | 53,127 | 3 | 4 | `none` / `no-cache` |
| 9 | `GET /api/practice/questions?set=A&mode=mixed&count=10` | 2,770.7 | 21,929 | 3 | 4 | `none` / `no-cache` |
| 10 | `GET /` (HTML) | 2,259.6 | 113,407 | 2 | 3 | `none` / `no-cache` |

*(Static `/styles.css` = 1,938.4 ms, 74,535 B, 2 conns, 3 SQL; `/app.js` = 1,934.1 ms, 168,979 B, 2 conns, 3 SQL.)*

### `EXPLAIN ANALYZE` Findings
- `mcqs` by `set_name, visibility`: **`Seq Scan on mcqs`** (missing composite index `idx_mcqs_set_vis`).
- `question_progress` by `user_id, set_name`: **`Seq Scan on question_progress`** (missing composite index `idx_qprog_user_set`).
- `sessions` by `token_hash, expires_at`: **`Seq Scan on sessions`** (needs index on `(token_hash)` / `expires_at`).
- `mistakes_book` by `user_id, set_name`: Bitmap scan on `user_id` then filters `set_name` (needs composite `(user_id, set_name, revision_status)`).

### Baseline 20-User Concurrent Load Test (Before Fixes)
- **Total wall time:** `30.77s` | **Errors:** `0`
- `POST /api/auth/login` (`n=20`): **p50 = 20,222.4 ms** | **p95 = 21,055.4 ms**
- `GET /api/practice/questions` (`n=20`): **p50 = 4,268.0 ms** | **p95 = 4,580.4 ms**
- `GET /api/mock-test` (`n=20`): **p50 = 5,268.4 ms** | **p95 = 5,510.9 ms**

---

## 6. Data Integrity Audit

| Check | Neon Count | Backup Count (`2026-11-29`) | Notes |
|---|---:|---:|---|
| `chapters` | 20 | 20 | Match |
| `mcqs` | 348 | 348 | Match |
| `topics` | 25 | 25 | Match |
| `handbook_content` | 36 | 36 | Match |
| `research_records` | 9 | 9 | Match |
| `syllabus_versions` | 2 | 2 | Match |
| `attempts` | 10 | 7 | 7 `default` + 3 Google user |
| `mistakes_book` | 43 | 43 | All `default` |
| `question_progress` | 71 | 71 | All `default` |
| `flashcard_progress` | 2 | 1 | +1 new |
| Orphan rows (`mistakes`, `qprog`, `bookmarks`, `sessions`, `recovery`) | **0** | — | Clean |
| `NULL user_id` rows | **0** | — | Clean, but schema lacks `NOT NULL` |
| Duplicate `handle_lower` | **0** | — | Clean, but lacks `UNIQUE` index |
| Expired sessions | **0** | — | Needs periodic/startup cleanup |

---

## 7. After Fixes (Verified Results)

All fixes applied and verified against **live Neon Postgres** (`us-east-2`), with pre-migration backup saved at `backups/prepledger_backup_20261204_081249.json` and migration `002_constraints_and_indexes` applied.

### Before vs After Endpoint Comparison (Local -> Neon, `Accept-Encoding: gzip`)

| Endpoint | Before (ms / conns / SQL / B) | After 2nd Cached Pass (ms / conns / SQL / B) | Improvement |
|---|---|---|---|
| `GET /` | 2,259.6 ms / 2 / 3 / 113,407 B | **6.1 ms** / 0 / 0 / 22,490 B (`gzip`) | **~370x faster**, 0 DB hits |
| `GET /styles.css` | 1,938.4 ms / 2 / 3 / 74,535 B | **4.6 ms** / 0 / 0 / 12,976 B (`gzip`, `max-age=86400`, `ETag`) | **~420x faster**, 0 DB hits |
| `GET /app.js` | 1,934.1 ms / 2 / 3 / 168,979 B | **6.8 ms** / 0 / 0 / 37,094 B (`gzip`, `max-age=86400`, `ETag`) | **~284x faster**, 0 DB hits |
| `GET /api/landing/stats` | 3,114.2 ms / 3 / 5 / 157 B | **1.7 ms** / 0 / 0 / 127 B (`max-age=60`, `ETag`) | **~1,830x faster**, 0 DB hits |
| `GET /api/stats` | 5,258.8 ms / 3 / 13 / 372 B | **1,062.8 ms** / 1 / 1 / 312 B | SQL 13 → 1 (only auth check) |
| `GET /api/chapters?set=A` | 2,764.2 ms / 3 / 4 / 9,621 B | **1,064.2 ms** / 1 / 1 / 3,000 B (`gzip`) | SQL 4 → 1, 69% smaller |
| `GET /api/question-bank-coverage?set=A` | 3,866.4 ms / 3 / 8 / 4,092 B | **1,077.2 ms** / 1 / 1 / 746 B (`gzip`) | SQL 8 → 1, 82% smaller |
| `GET /api/readiness?set=A` | 3,868.8 ms / 3 / 8 / 476 B | **1,071.6 ms** / 1 / 1 / 416 B | SQL 8 → 1 |
| `GET /api/bookmarks` | 2,758.2 ms / 3 / 4 / 76 B | **1,065.9 ms** / 1 / 1 / 66 B | SQL 4 → 1 |
| `GET /api/handbook?set=A` | 2,770.7 ms / 3 / 4 / 53,127 B | **1,067.7 ms** / 1 / 1 / 9,623 B (`gzip`) | SQL 4 → 1, 82% smaller |

*(Note: Local-to-Neon single-query RTT from India is ~550 ms, so the 1 remaining auth-check round-trip takes ~1,060 ms locally vs ~20–50 ms on Render in US-East.)*

### 20-User Concurrent Load Test (Before vs After)

| Operation (`n=20`) | Before p50 / p95 | After p50 / p95 | Errors |
|---|---|---|---|
| `POST /api/auth/login` | 20,222.4 ms / 21,055.4 ms | 22,803.3 ms / 23,944.7 ms *(600k PBKDF2 CPU-bound)* | 0 |
| `GET /api/practice/questions` | 4,268.0 ms / 4,580.4 ms | **3,181.4 ms / 3,559.6 ms** | 0 |
| `GET /api/mock-test` | 5,268.4 ms / 5,510.9 ms | **4,822.4 ms / 5,649.7 ms** | 0 |

### Automated Reliability Suite (`tests/test_reliability_and_cache.py`)
- **8/8 PASSED** against live Neon Postgres:
  1. Save, re-attempt (`ON CONFLICT DO UPDATE`), idempotent retry (`client_event_id`) & reload
  2. Atomic mock submit & idempotent retry
  3. Strict cross-user isolation
  4. Concurrent saves (5/5 persisted, zero loss/duplication)
  5. Expired session rejected with `401`
  6. Handle uniqueness under race condition (1 winner out of 5)
  7. Cache invalidation after admin MCQ create/delete
  8. HTTP `gzip`, `ETag` & `Cache-Control` on static assets
