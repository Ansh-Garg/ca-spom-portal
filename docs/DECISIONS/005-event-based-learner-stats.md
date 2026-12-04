# ADR-005: Event-Based Learner Stats (`attempt_events` + `question_state` + `daily_stats`)
- **Context:** Separate counters across practice, mocks, and Mistakes Book risked drift and inconsistent cohort counts.
- **Decision:** Record every attempt in append-only `attempt_events`, derive `question_state` (with canonical `mastered` = `>=3` correct streak & not `'Guess'`) and `daily_stats`, and serve `/api/v1/dashboard` from one source of truth.
- **Consequences:** All screens agree on counts, streaks, mastery, and readiness.
