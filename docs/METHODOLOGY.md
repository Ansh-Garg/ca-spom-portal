# PrepLedger Methodology, Sources & Scoring

> **Independent Study Aid Disclaimer:** PrepLedger is an independent CA Final SPOM practice tool and is not affiliated with, endorsed by, or sponsored by ICAI or TCS iON.

## 1. Spaced-Repetition Memory Model (`app/domain/memory.py`)
Each `(user_id, question_id)` pair in `question_state` tracks:
- **Stability ($S$, days):** Expected time for recall probability (retrievability) to decay from `1.0` to `0.90` (`0.5` to `180.0` days).
- **Difficulty ($D$, `0.1`–`1.0`):** Item-specific difficulty for the learner, initialized at `0.5`.
- **Retrievability ($R$):** Power-law forgetting curve $R = (1 + t / (9S))^{-1}$ where $t$ is elapsed days since last review.
- **Inputs:** Correctness, confidence (`Sure` / `Unsure` / `Guess`), response time vs `60s` typical target, and elapsed days.
- **Safety rules:**
  - Incorrect answers reset the interval to `1` day and multiply stability by `0.35`.
  - Correct answers marked `Guess` are capped at a `1`-day review interval so lucky guesses never mark a question as mastered.
- **Verification:** `simulate_memory_vs_fixed()` in `app/domain/memory.py` (asserted in `tests/test_unit_domain.py`) proves the adaptive model achieves higher retention per review than fixed `(1, 3, 7, 21)`-day intervals while maintaining `>= 90%` mean retention.

## 2. Weak-Area Cause Diagnosis & Needle Movers (`app/domain/diagnosis.py`)
- **Causes:** `concept_gap`, `careless` (fast `Sure` errors), `time_pressure` (`> 1.35x` typical time on missed items), and `trap` (`>= 40%` `Guess`/`Unsure` rate).
- **What Moves the Needle Most:** Ranks chapters by expected marks gained per study hour using chapter weightage, current error rate, and remaining unseen/due items.

## 3. Readiness Estimate (`app/domain/readiness.py`)
- Requires at least `10` answered questions (`MIN_READINESS_ATTEMPTS = 10`). Below `10`, displays `"Not enough data yet"`.
- Above `10`, computes `75% * accuracy + 25% * syllabus_coverage`, always labelled as an `(Estimate)`.

## 4. Sources, Faculty Attribution & Quality Controls
- **Sources:** ICAI Board of Studies (BoS) SPOM modules, TCS iON exam recalls, and publicly referenced CA Final faculty materials including **CA Harsh Gupta**, **CA Shubham Singhal**, and **CA Sankalp Kanstiya**.
- **Review Status:** Questions carry `review_status` (`Draft`, `Reviewed`, `Verified`) plus `amendment_date` / `amendment_note` for statutory updates.
- **Anonymous Item Analysis (`app/domain/item_analysis.py`):** Aggregates `attempt_events` only when `n >= 20` to flag unusually low accuracy (`< 20%`) or dominant distractors for human/admin review. Keys are never altered automatically.
