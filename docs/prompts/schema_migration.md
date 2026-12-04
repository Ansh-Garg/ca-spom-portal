# Prompt Template: Schema Migration
- **Goal:** Add/modify tables, columns, or indexes.
- **Context to read first:** `database.py` (`run_migrations`), `docs/ARCHITECTURE.md`.
- **Constraints:** Always run `python scripts/backup_restore.py backup` first; must be idempotent on SQLite and Neon Postgres; use `get_direct_db_connection()`.
- **Acceptance criteria:** Migration applies cleanly to both SQLite and Postgres with zero data loss.
- **Test plan:** Backup -> migrate -> `python scripts/check.py`.
- **Rollback plan:** Restore from `backups/prepledger_backup_*.json`.
- **Report format:** Backup path, DDL summary, verification output.
