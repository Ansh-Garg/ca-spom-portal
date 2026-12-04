# Prompt Template: New Feature
- **Goal:** Describe the user-visible capability.
- **Context to read first:** `AGENTS.md`, `docs/ARCHITECTURE.md`, `docs/FEATURE_MAP.md`.
- **Constraints:** No breaking existing routes/data; follow `docs/CONTENT_STYLE.md` and `perf-budgets.json`.
- **Acceptance criteria:** Input -> persistence -> visible output -> unit & integration tests.
- **Test plan:** Add unit test in `tests/test_unit_domain.py` + E2E in `tests/test_e2e_v1.py` + `python scripts/check.py`.
- **Rollback plan:** Revert commit or feature-flag endpoint/UI.
- **Report format:** Files changed, tests run, budget impact, docs updated.
