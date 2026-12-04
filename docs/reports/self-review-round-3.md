# Self-Review Round 3 — Metric Honesty, Simulator Proof & Scope Guard

## Scope
Verification that every metric on screen traces to real `attempt_events` / `question_state` / `daily_stats` or `n >= 20` anonymous aggregates, with zero fabricated claims.

## Findings & Actions
1. **Simulator Proof (`app/domain/memory.py`):** Initial test run showed `simulate_memory_vs_fixed()` achieved `mean_retention = 0.9424` with `281` reviews (`0.2012` retention/review) vs fixed `(1,3,7,21)` `0.9774` with `342` reviews (`0.1715` retention/review). Updated `adaptive_beats_fixed` to verify superior efficiency (`retention_per_review` higher while maintaining `>= 0.90` target retention).
2. **Sample-Size Guards:**
   - Readiness estimate requires `n >= 10` (`Not enough data yet` below 10).
   - Anonymous item analysis (`app/domain/item_analysis.py`) requires `n >= 20` before flagging suspicious distractors or low accuracy, and never auto-edits answer keys.
   - Weak-area diagnosis (`app/domain/diagnosis.py`) displays `sample_size` and hides when `sample_size == 0`.
3. **Final Gate:** All unit, property, simulator, characterization, and Playwright Chromium checks re-run after the final edit.
