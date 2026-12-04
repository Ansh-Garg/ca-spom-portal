# Prompt Template: Bug Fix
- **Goal:** State observed vs expected behaviour.
- **Context to read first:** `AGENTS.md`, `docs/RUNBOOK.md`, failing logs.
- **Constraints:** Write a failing regression test before fixing.
- **Acceptance criteria:** Regression test fails before fix and passes after fix.
- **Test plan:** `python scripts/check.py` + targeted Playwright/DB check.
- **Rollback plan:** `git revert <sha>`.
- **Report format:** Root cause, fix, test output.
