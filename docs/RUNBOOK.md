# PrepLedger Operations Runbook (`docs/RUNBOOK.md`)

## 1. Checking Database & Server Health

### Live HTTP Checks
- **App liveness (zero DB hit):** `GET https://ca-spom-portal.onrender.com/healthz` → expects `200 OK` (`OK`).
- **Database connectivity (Neon `SELECT 1`):** `GET https://ca-spom-portal.onrender.com/api/db/ping` → expects `200 OK` (`{"success": true, "db": "ok"}`). Returns `503` if Neon is unreachable or pool is exhausted.

### Local CLI Integrity Check
Run from the project root (with `.env` containing `DATABASE_URL`):
```bash
python -c "import database; print(database.get_landing_stats())"
```
Verify:
- `total_mcqs` matches expected question bank count (`348+`).
- `schema_version` includes version `2` (`002_constraints_and_indexes`).

---

## 2. Backing Up & Restoring Neon Postgres

### Create a Full JSON Backup
```bash
python scripts/backup_restore.py backup
```
Creates a timestamped file in `backups/prepledger_backup_YYYYMMDD_HHMMSS.json` containing all global content and user tables.

*(Admins can also download a live backup via `GET /api/admin/backup` while signed in as an admin.)*

### Restore From Backup
```bash
python scripts/backup_restore.py restore backups/prepledger_backup_YYYYMMDD_HHMMSS.json
```
`backup_restore.py` restores rows idempotently and automatically resynchronizes PostgreSQL `SERIAL` sequences via `setval(...)` so subsequent inserts do not hit `UniqueViolation`.

### Migrations
- `DATABASE_URL` should point to the **Neon pooled endpoint** (`...-pooler...sslmode=require`).
- Optional `DIRECT_DATABASE_URL` (unpooled Neon endpoint) is used automatically by `run_migrations()` / `init_db()` for DDL and constraint changes when set.

---

## 3. Clearing the In-Memory Server Cache

The server maintains a thread-safe in-memory TTL cache (`_CACHE` in `server.py`):
- **Global read-mostly data** (`landing_stats`, `chapters`, `handbook`): 5-minute TTL, automatically invalidated on any MCQ add/edit/delete/upload/approve.
- **Per-user dashboard aggregates** (`stats`, `question-bank-coverage`, `readiness`, `bookmarks`): 45-second TTL, automatically invalidated on any user progress write.

### Manual Cache Clear
- **Via Admin API** (requires admin session + CSRF token):
  `POST /api/admin/cache/clear` → `{"success": true, "message": "Server cache cleared"}`
- **Via Render:** Restart/redeploy the web service in the Render Dashboard (clears in-memory cache and re-warms global cache on startup).
