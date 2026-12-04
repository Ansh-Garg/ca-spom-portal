# Prompt Template: Performance Investigation
- **Goal:** Diagnose and reduce latency, query count, or payload size.
- **Context to read first:** `perf-budgets.json`, `docs/PERFORMANCE_REPORT.md`, `/api/admin/system-health`.
- **Constraints:** Measure before & after; revert any change that does not improve the metric.
- **Acceptance criteria:** Endpoint meets `perf-budgets.json` query & latency targets.
- **Test plan:** Benchmark script + `python scripts/check.py`.
- **Rollback plan:** Revert optimization commit.
- **Report format:** Before/after p50, p95, SQL count, payload bytes.
