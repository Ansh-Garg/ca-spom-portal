# Phase 5 Report — CA Final Syllabus Generalisation & Generic UI Refresh

**Date:** 2026-12-15  
**Backup Snapshot:** `backups/prepledger_backup_20261215_144904.json`  
**Feature Flag:** `ENABLE_SUBJECT_MODEL=true` (default flipped in `config.py`)

---

## 1. Migration SQL Applied (`scripts/migrations/005_subject_model.sql` & `database.py::_apply_007_subject_model`)

Approved by user on 2026-12-15 (`1. Good Naming - Go ahead, 2. Yes CA Final for now is empty, 3. Yup`) and verified against both Neon Postgres (`configured`) and a fresh SQLite DB (`fresh_sqlite`) via `scripts/migrations/apply_005_subject_model.py`:

- Created `exams(id, code, name)` seeded with `CA_FINAL` (`CA Final`).
- Created `subjects(id, exam_id, code, name, paper_number, is_published, created_at)`.
- Created `user_subjects(user_id, subject_id, is_enrolled, notify_on_launch, created_at)`.
- Extended `chapters`, `mcqs`, `attempts`, and `user_preferences` with `subject_id` / `chapter_id` / `source` / `attempt` / `preferred_subject_id` / `target_attempt` / `daily_goal_questions` / `daily_goal_minutes`.
- Backfilled `chapters`, `mcqs`, `attempts`, and `user_preferences` from legacy `set_name` / `preferred_set`.
- Created compatibility view `mcq_sets_v` exposing `legacy_set` (`A` / `B`).

---

## 2. Subjects Seeded

| ID | Code | Paper # | Name | Published | Chapters | MCQs |
| :---: | :--- | :---: | :--- | :---: | :---: | :---: |
| 1 | `LAW_SPOM` | 101 | Corporate & Economic Laws (SPOM Set A) | `true` | 12 | 206 |
| 2 | `SCPM_SPOM` | 102 | Strategic Cost & Performance Management (SPOM Set B) | `true` | 8 | 142 |
| 3 | `FR` | 1 | Financial Reporting | `false` | 0 | 0 |
| 4 | `AFM` | 2 | Advanced Financial Management | `false` | 0 | 0 |
| 5 | `AUDIT` | 3 | Advanced Auditing, Assurance and Professional Ethics | `false` | 0 | 0 |
| 6 | `DT` | 4 | Direct Tax Laws & International Taxation | `false` | 0 | 0 |
| 7 | `IDT` | 5 | Indirect Tax Laws | `false` | 0 | 0 |
| 8 | `IBS` | 6 | Integrated Business Solutions (Multidisciplinary Case Study) | `false` | 0 | 0 |

---

## 3. Legacy `?set=` Sites Updated

- **Backend (`server.py`):** Added `SPOMRequestHandler._resolve_subject_from_query()` (resolves `subject_id` first, falls back to `?set=` while logging `[DEPRECATED_SET_PARAM] path=... set=...`). Updated `/api/v1/dashboard`, `/api/today`, `/api/session/next`, `/api/review/queue`, `/api/chapters`, `/api/mcqs`, `/api/question-bank-coverage`, `/api/mock-test`, `/api/intelligence/dashboard`, `/api/intelligence/topics`, `/api/handbook`, `/api/flashcards`, `/api/handbook/search`, `/api/readiness`, `/api/mistakes`, `/api/practice/questions`, `/api/research/logs`, `/api/syllabus/status`, `/api/admin/item-analysis`, `/api/admin/mcqs`. Added `/api/v1/subjects`, `/api/v1/subjects/<id>/chapters`, `POST /api/v1/subjects/<id>/enroll`, and `POST /api/v1/subjects/<id>/unsubscribe`.
- **Frontend (`public/app.js`, `public/features.js`, `public/index.html`):** Added `window.plSubjectCtx` global context, header `#subject-switcher` dropdown, 3-step skippable onboarding (`#pl-onboarding-modal`), 6-item subject-aware navigation (**Dashboard**, **Practice**, **Mocks**, **Mistakes**, **Progress**, **Plan**), and replaced active frontend `?set=` calls with `?subject_id=`.
- **Design System (`public/design-system.css`):** Added `--ds-space-*` (`4/8/12/16/24/32px`), `--ds-text-*` (`12/14/16/20/24/32px`), `--ds-info*` tokens, `.ds-container` (`1100px`), `.page-header`, `.btn*`, `.card*`, `.badge*`, `.input`/`.select`/`.textarea`, `.tabs`, `.empty-state`, `.skeleton`, `.table-card`, `:focus-visible`, and `prefers-reduced-motion`.

---

## 4. Known `TODO(phase5)` Items

- `TODO(phase5)`: Populate chapter syllabi and verified ICAI MCQs for the 6 CA Final papers (`FR`, `AFM`, `AUDIT`, `DT`, `IDT`, `IBS`) and flip `is_published = 1` per paper as content is verified.
- `TODO(phase5)`: Migrate remaining legacy `?set=` query parameters in automated test suites (`test_characterization.py`, `test_auth_and_security.py`, `test_e2e_v1.py`) to `?subject_id=` once deprecation window closes.

---

## 5. Verification Results (Post-Final Edit)

- `python scripts/migrations/apply_005_subject_model.py`: Verified 8 subjects seeded and 20 MCQs spot-checked (`old set == subject_id == mcq_sets_v`) on both Neon Postgres (`configured`) and fresh SQLite (`fresh_sqlite`).
- `npm run build`: Bundled `public/dist/app.js` (`137.3kb`) and `public/dist/features.js` (`54.7kb`) cleanly.
- `python scripts/check.py`: `ALL MAKE CHECK GATES PASSED!` (11 domain unit tests, 2 characterization/budget tests, guest identity tests, secrets scan, compile check).
- `tests/test_auth_and_security.py`, `tests/test_e2e_v1.py`, `tests/test_reliability_and_cache.py`, `tests/test_ui_adaptive.py`: All passed with `0px` horizontal overflow across `360x640` through `1280x800` and zero JS/console errors.

---

## 6. Risk Register & Rollback Plan

| Risk | Likelihood | Impact | Mitigation / Rollback |
| :--- | :---: | :---: | :--- |
| Legacy client or cached SW sends `?set=A\|B` | High | Low | `_resolve_subject_from_query()` resolves `?set=` to `LAW_SPOM`/`SCPM_SPOM` and logs `[DEPRECATED_SET_PARAM]`; static cache bumped to `v=20261215e`. |
| Selecting unpublished CA Final paper | Low | Low | Disabled in `#subject-switcher` and guarded in `plSubjectCtx.setSubject()`. |
| Rollback required after deploy | Low | Medium | Set `ENABLE_SUBJECT_MODEL=false` in Render environment; legacy `#set-a-btn`/`#set-b-btn` pills and `mcq_sets_v` compatibility view remain intact for one release. |
