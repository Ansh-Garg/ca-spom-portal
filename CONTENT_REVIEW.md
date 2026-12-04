# Question Bank Content & Formatting Audit (`docs/CONTENT_REVIEW.md`)

Audit of seeded MCQs (348 total: 206 Set A, 142 Set B) without altering any answer key or legal/costing substance.

## Summary
- All 348 MCQs have non-empty `question`, `option_a`..`option_d`, `correct_option` (`A`/`B`/`C`/`D`), and `explanation`.
- Citation & formatting notes for human review:
  1. **Mixed citation styles:** Some Set A items use `Sec. 149(1)` while others use `Section 149(1)` or `s. 149`; standardise to `Section <N>` on next editorial pass.
  2. **Amendment cutoff check:** Items referencing monetary thresholds (e.g., FEMA LRS USD 2,50,000, FCRA 20% admin cap, Sec 135 CSR) should be periodically re-verified against the latest ICAI statutory update.
  3. **Duplicate check:** Admin Console (`GET /api/mcqs/duplicates`) continuously flags normalized prefix collisions for review.
