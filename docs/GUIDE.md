# PrepLedger Developer & Operations Guide (`docs/GUIDE.md`)

Single consolidated reference for architecture, database schema, security, frontend, deployment, and operations. For standing AI coding rules and definition of done, see `AGENTS.md`.

---

## 1. Architecture & Request Lifecycle

PrepLedger is a CA Final & SPOM practice and mock-test platform (`https://ca-spom-portal.onrender.com/`) built on a Python `ThreadingHTTPServer` (`server.py`), dual SQLite/Neon Serverless PostgreSQL (`database.py`), pure typed domain rules (`app/domain/`), and a React 19 + `esbuild` frontend (`public/src/react-app.jsx`, `public/app.js`, `public/features.js`).

```
Browser (Landing + React App Shell + Service Worker)
  ├── Static assets (/, *.css, dist/src/react-app.js, sw.js) -> gzip, ETag (304), 0 DB queries
  └── /api/* & /api/v1/*
        ├── /healthz                            -> 200 OK (0 DB queries)
        ├── /api/config/public, /landing/stats  -> Global TTL cache (5m)
        └── Protected routes                    -> HttpOnly session JOIN (1 SQL)
                                                   + CSRF (POST/DELETE) + Rate limit
                                                   + Per-user TTL cache (45s)
```

---

## 2. Database Schema & Migrations (`001`–`007`)

- **Dual Adapter (`database.py`):** Uses `DATABASE_URL` / `DIRECT_DATABASE_URL` (Neon Postgres in production; set both to `sqlite` for local/CI SQLite runs).
- **Migrations (`run_migrations()`):** Tracked in `schema_version`:
  - `001_auth`: `users`, `sessions`, `recovery_codes`, `handle_history`, `auth_audit_logs`, `rate_limits`, `topic_revisions`.
  - `002_constraints_and_indexes`: Unique handle index (`idx_users_handle_lower`), `client_event_id` idempotency.
  - `003_ux_features`: Bookmarks, flashcards, user preferences.
  - `004_single_source_truth`: `attempt_events`, `question_state`, `daily_stats`, `practice_sessions`, `mock_sessions`, `user_notes`, `question_reports`, `notifications`.
  - `005_flagship_engine`: FSRS memory state, item analysis fields.
  - `006_security_and_platform`: `identities`, `account_merges`, `admin_audit_log`, `system_flags`, `plans`, `entitlements`.
  - `007_subject_model` (`scripts/migrations/005_subject_model.sql`): `exams` (`CA_FINAL`), `subjects`, `user_subjects`, `subject_id`/`chapter_id` backfills, and `mcq_sets_v` compatibility view.

### Seeded Syllabus (`subjects`)
| ID | Code | Paper # | Name | Published |
| :---: | :--- | :---: | :--- | :---: |
| 1 | `LAW_SPOM` | 101 | Corporate & Economic Laws (SPOM Set A) | `true` |
| 2 | `SCPM_SPOM` | 102 | Strategic Cost & Performance Management (SPOM Set B) | `true` |
| 3–8 | `FR`, `AFM`, `AUDIT`, `DT`, `IDT`, `IBS` | 1–6 | CA Final Group I (1–3) & Group II (4–6) | `false` |

---

## 3. API & Security Contract

- **Auth:** Google One-Tap/OAuth (`google.oauth2.id_token.verify_oauth2_token`, `sub`-keyed upsert, `aud`/`iss`/`exp` verified, never returns raw token) and Guest ID + password (PBKDF2-SHA256 + 8 one-time recovery codes).
- **Session & CSRF:** HttpOnly + `SameSite=Lax` (+ `Secure` in prod) cookie `pl_session`; CSRF token verified on all authenticated `POST`/`DELETE` routes.
- **Admin RBAC (`/admin`):** Separate console enforcing `role IN ('admin', 'owner')` and fine-grained permissions (`users.view`, `content.review`, `analytics.view`, `system.view`, `audit.view`, `system.manage`), step-up TOTP, and `admin_audit_log`. Non-admins receive `404`/`403`.
- **Subject Resolution:** All endpoints accept `?subject_id=<id|code>` (primary). Legacy `?set=A|B` resolves via `_resolve_subject_from_query()` and logs `[DEPRECATED_SET_PARAM]`.
- **Server-Authoritative Scoring:** Practice drills and CBT mocks never send `correct_option` to the browser; checking/scoring happens server-side.

---

## 4. Frontend & Design System (`public/`)

- **React 19 Layer (`public/src/react-app.jsx`):** Bundled with `esbuild` into `public/dist/src/react-app.js` (tracked in Git for Python-only Render/CI environments):
  - `<InlinePaperBar />`: 1-click SPOM switching + anchored Group I/II popover (no full-screen modal).
  - `<DashboardCommandCentre />`: Single uncluttered command centre (Today's Focus, Daily Goal SVG ring, Readiness/Streak, Top-3 Weak Chapters, Adaptive Heatmap).
  - `<ProgressExplorer />` & `<PlanView />`: Subject-scoped chapter mastery search/filter and study plan blocks.
  - `<CommandPalette />` (`Ctrl+K` / `Cmd+K`): Keyboard-navigable quick jump.
- **Design Tokens (`public/design-system.css`):** Light, Dark, and High-Contrast (WCAG AAA) themes via `--ds-*`, `--ds-space-*` (`4`–`32px`), `--ds-text-*` (`12`–`32px`), `>= 44px` tap targets, and `prefers-reduced-motion` support.
- **Content Style:** Neutral British/Indian English (`en-IN` numbers/dates), no exclamation hype, independent study tool disclaimer (not affiliated with ICAI).

---

## 5. Build, Verification & Operations

- **Build Frontend:** `npm run build` (bundles `public/app.js`, `public/features.js`, `public/src/react-app.jsx` into `public/dist/`).
- **Run Locally (SQLite):** `set DATABASE_URL=sqlite && python server.py` (or PowerShell `$env:DATABASE_URL="sqlite"; python server.py`).
- **Full Gate (`make check`):** `python scripts/check.py`.
- **CI Suite (`.github/workflows/ci.yml`):**
  - `python -m py_compile config.py database.py server.py`
  - `python tests/test_auth_and_security.py`
  - `python tests/test_reliability_and_cache.py`
  - `python tests/test_ui_adaptive.py` (Playwright across `360x640`–`1280x800`)
  - `python tests/test_e2e_v1.py`
- **Backup & Rollback:**
  - Backup Neon DB before migrations: `python scripts/backup_restore.py backup`
  - Rollback Phase 5 subject model without DB changes: set `ENABLE_SUBJECT_MODEL=false` in Render env (`mcq_sets_v` compatibility view stays intact).
