# Changelog

## [3.1.0] - 2026-12-04
### Security & Integrity
- Removed first-user-is-admin and `ADMIN_HANDLE` role grants; added `ADMIN_EMAILS` verified Google allowlist, one-time `ADMIN_BOOTSTRAP_TOKEN` (`/api/admin/bootstrap`), and last-owner protection.
- Moved mock and drill scoring strictly server-side (`mock_sessions` & `practice_sessions` with opaque option IDs, Set-bound validation, zero answer keys leaked before submit/check).
- Fixed `NameError: name 're' is not defined` in `server.py` causing `503` on `POST /api/user/delete` and verified transactional 0-row cleanup across all user tables.
- Added `app/domain/permissions.py` (RBAC), `app/domain/totp.py` (RFC 6238 2FA), 30m/8h admin session limits, 10-minute step-up auth, and append-only `admin_audit_log`.
- Added `identities` & `account_merges` tables + `/api/auth/identities/*` endpoints with conflict detection and deduplicated merge.
### UI, Admin & Groundwork
- Added Set-lock header during active drills and mocks (`switchSet` blocked).
- Redesigned Settings as a full-page responsive experience (`/settings` & `plFeatures.openSettingsPage`) and added Pre-Test Mock Instructions + `>= 1280px` Practice split/sticky bar.
- Separated Admin Console into `/admin` (`public/admin.html`, `admin.js`, `admin.css`), returning `404` for non-admins.
- Added `plans` & `entitlements` groundwork (`Free Plan`) and updated `docs/SECURITY.md`, `docs/PAYWALL_PLAN.md`, `docs/DEPLOY.md`, `docs/ADMIN_GUIDE.md`, and `.gitignore`.

## [3.0.0] - 2026-12-04
### Added
- **Learning Engine:** FSRS/SM-2-inspired memory model (`app/domain/memory.py`) with stability, difficulty, retrievability, and synthetic-learner simulator; weak-area cause diagnosis and needle-mover chapter ranking (`app/domain/diagnosis.py`); anonymous `n >= 20` item analysis (`app/domain/item_analysis.py`).
- **Flagship APIs & Migration `005_flagship_engine`:** `GET /api/v1/today` (daily plan + Exam-Day mode), `GET /api/v1/session/next`, `GET /api/v1/mock/analytics/<id>`, `GET /api/v1/review/queue`, `GET/POST/DELETE /api/v1/notes` (`user_notes` table), `POST /api/v1/admin/amendment`, `GET /api/v1/admin/item-analysis`.
- **Flagship UI & Offline Support:** Today's Plan dashboard card, `Ctrl/Cmd+K` Command Palette, Unified Review Queue modal, Private Searchable/Exportable Notes, One-Page Print/PDF Revision Sheet, Methodology & Sources modal (`docs/METHODOLOGY.md`), High-Contrast (AAA) theme, and offline read-only handbook/chapters cache in `public/sw.js`.
- **Governance & Self-Review:** `docs/FEATURE_MAP.md`, `docs/PERFORMANCE_REPORT.md`, `docs/reports/self-review-round-1.md` through `round-3.md`.
### Fixed
- `delete_user_account()` in `database.py` now deletes all user-owned rows from `003`/`004`/`005` tables inside a rollback-safe transaction.

## [2.2.0] - 2026-12-04
### Added
- Layered `app/domain/` (`mastery.py`, `handles.py`, `readiness.py`, `scoring.py`) and `app/observability/metrics.py` (`Server-Timing`, slow-query log `>100ms`, 24h/7d `/api/admin/system-health`).
- Tooling & governance: `AGENTS.md`, `docs/ARCHITECTURE.md`, `docs/TECH_DEBT.md`, `docs/CONTENT_STYLE.md`, `docs/CONTENT_REVIEW.md`, `docs/DECISIONS/` (5 ADRs), `docs/prompts/` (7 templates), `public/strings.json`, `perf-budgets.json`, `scripts/check.py`, `scripts/weekly_efficiency_report.py`, `pyproject.toml`, `.editorconfig`, `.pre-commit-config.yaml`, `.github/dependabot.yml`, `.github/PULL_REQUEST_TEMPLATE.md`.
- Fast unit/property suite (`tests/test_unit_domain.py`) and characterization/query-budget suite (`tests/test_characterization.py`), plus About & Methodology modal.
### Fixed
- SQLite compatibility in Migration `004_single_source_truth` (`INSERT OR IGNORE INTO ... SELECT`).
- User-facing copy cleanup in hero & About modal (per owner-confirmed faculty & ICAI/recall permissions).

## v2.1 — Reliability, Caching, UX & Device-Adaptive Overhaul
- **Database & Reliability:** Migration `002` & `003` (`NOT NULL`, `FOREIGN KEY ON DELETE CASCADE`, `uq_users_handle_lower`, composite indexes, `question_reports`, `practice_sessions`, `mock_sessions`), atomic 1-transaction `save_attempt()` and `record_practice_attempt_atomic()`, `AmbiguousColumn` fixes, `client_event_id` idempotency, and client-side persistent retry queue.
- **Performance & Caching:** Static assets bypass DB auth (`0` SQL), HTTP `gzip` + `ETag` (`304`) + fingerprinted `Cache-Control`, in-memory TTL cache (5m global with write invalidation, 45s per-user), `get_session_and_profile()` 1-query JOIN, and PWA static service worker.
- **Design System & Features:** Tokenized light/dark/system themes, 6-tab Settings modal, first-run onboarding wizard, enhanced Dashboard (countdown, streak with 1 grace day, goal ring, 90-day heatmap, weak-chapter drill, achievements), confidence tags, question reporting, and Admin moderation console.
- **Device-Adaptive UI (Section K):** Inline answer feedback + sticky bottom action bar on `<768px`, `<=45dvh` sheet on `768–1023px`, bottom-sheet modals with Back/Esc close, mobile CBT palette drawer, landscape 2-column practice, and Playwright verification across 7 viewports.

## v2.0 — Auth Gate, Neon Postgres & PrepLedger Landing
- Mandatory server-side sessions, `@handle` system, recovery codes, Google Sign-In, Neon Postgres dual adapter, and PrepLedger public landing page.
