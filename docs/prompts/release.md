# Prompt Template: Release
- **Goal:** Prepare and verify a production release.
- **Context to read first:** `AGENTS.md`, `docs/CHANGELOG.md`, `docs/RUNBOOK.md`.
- **Constraints:** Backup Neon DB, run full `make check`, update `CHANGELOG.md` (Keep a Changelog + SemVer) and `docs/PERFORMANCE_REPORT.md`.
- **Acceptance criteria:** All checks green, tag created, Render deploy verified via `/healthz` and `/api/db/ping`.
- **Test plan:** `python scripts/check.py` + load test.
- **Rollback plan:** Rollback Render deploy + restore DB backup if schema changed.
- **Report format:** Version tag, test summary, live health status.
