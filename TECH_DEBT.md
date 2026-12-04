# PrepLedger Technical Debt Register (`docs/TECH_DEBT.md`)

Ranked by **Impact × Risk** (updated 2026-12-04).

| Rank | Severity | Area | Finding & Evidence | Remediation Plan |
|---|---|---|---|---|
| 1 | 🔴 High | Oversized Monoliths | `database.py` (~4,150 lines), `server.py` (~2,130 lines), `public/app.js` (~4,260 lines), `public/styles.css` (~3,480 lines). Hard to navigate and review diffs. | Incrementally extract pure domain logic into `app/domain/*` and observability into `app/observability/*` without breaking existing imports/URLs. |
| 2 | 🔴 High | Missing Fast Unit & Characterization Safety Net | Existing tests were integration-heavy against live Neon (~2–3 min each); no <1s pure unit tests for mastery, handle validation, readiness, or scoring. | Add `tests/test_unit_domain.py` (with property-style fuzzing) and `tests/test_characterization.py` locking API response contracts. |
| 3 | 🟠 Medium | Observability & Budget Enforcement | No `Server-Timing` header, slow-query logging (`>100ms`), or automated query-count budget gate in CI. | Add `app/observability/metrics.py`, `Server-Timing`, `/api/admin/system-health`, and `perf-budgets.json` assertions. |
| 4 | 🟠 Medium | Inline User-Facing Strings & Copy Drift | User-facing strings scattered across `index.html`, `app.js`, and `features.js` with occasional exclamation marks / promotional phrasing / emoji icons. | Centralize strings in `public/strings.json`, document `docs/CONTENT_STYLE.md`, audit MCQs in `docs/CONTENT_REVIEW.md`. |
| 5 | 🟡 Low | Missing Type Hints & CI Tooling Config | Legacy functions in `database.py` lack type annotations; repo lacked `pyproject.toml`, `.editorconfig`, `.pre-commit-config.yaml`, Dependabot. | Add strict type hints on new `app/` modules, tooling configs, and `scripts/check.py` unified runner. |
| 6 | 🟡 Low | Local Tooling Gaps | `git`, `node`, `ruff`, `mypy`, `pytest`, `mutmut`, `webkit` binary not installed in local Windows shell. | Configure full toolchain in `.github/workflows/ci.yml` + `pyproject.toml`, and provide stdlib-compatible `scripts/check.py` locally. |
