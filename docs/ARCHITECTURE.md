# PrepLedger Architecture & Engineering Handover (`docs/ARCHITECTURE.md`)

## 1. System Overview
PrepLedger is a dual-database (SQLite locally, Neon PostgreSQL in production), zero-framework-bloat Python + React 19 web application built for CA Final and SPOM learners.

```mermaid
flowchart TD
    Browser["Browser (PWA + Service Worker)"] --> HTTP["server.py / app/http/*"]
    Browser --> Static["public/dist/* (esbuild classic + ESM split chunks)"]
    HTTP --> AdminGate["private_admin/* (RBAC + noindex + no-store)"]
    HTTP --> Facade["database.py (Compatibility Facade)"]
    HTTP --> Services["app/study_room_repo.py | backup_service.py | legal_pages.py"]
    Facade --> DBPkg["app/db/* (6 Modular Repositories)"]
    DBPkg --> Domain["app/domain/* (Pure Typed Business Rules)"]
    Services --> Domain
    DBPkg --> Store["SQLite (local/CI) | Neon PostgreSQL (prod)"]
```

## 2. Backend Layers
| Layer | Files | Responsibility |
| --- | --- | --- |
| Entrypoint | `server.py` (135 lines) | Composes `SPOMRequestHandler` from `app/http/*` mixins and runs startup seeding. |
| HTTP & Security | `app/http/runtime.py`, `helpers.py`, `routes_get.py`, `routes_post.py` | TTL cache, admin sliding-window rate limits, HttpOnly sessions, CSRF, RBAC/step-up, gzip/ETag/immutable chunk serving, full API routing. |
| DB Facade | `database.py` (422 lines) | Explicit re-export of all 193 symbols; keeps `database.DB_FILE` / `BACKUP_DIR` monkeypatching transparent. |
| DB Repositories | `app/db/connection.py`, `schema.py`, `auth_repo.py`, `content_repo.py`, `learning_repo.py`, `admin_repo.py` | Dual SQLite/PG adapter & retry pool, migrations `001`–`007`, auth/TOTP/identities/merges, syllabus & MCQ catalog, single-source attempt/practice/mock engines, admin analytics & versioned MCQ CRUD. |
| Domain Logic | `app/domain/*` | Pure, unit-tested rules (`mastery`, `scoring`, `readiness`, `memory`, `diagnosis`, `item_analysis`, `permissions`, `totp`, `content_audit`, `icai_schedule`, `mission_plan`, `personalization`, `recommendations`, `study_room`). |
| Observability | `app/observability/metrics.py` | `Server-Timing`, per-request query counts, slow-query warnings (`>100ms`), System Health endpoint. |
| Seeding | `data/*.json` + `scripts/seed_subject_banks.py` | Unified idempotent seeder for all 8 papers (`748` MCQs) invoked automatically on startup. |

## 3. Frontend Layers & Bundle Strategy
- **Core shell (`public/dist/app.js`, `styles.css`, `design-system.css`, `adaptive.css`)**: `64.0 KB` gzipped combined (under the `70 KB` first-load budget).
- **CSS cascade**: All `@import` waterfalls in `design-system.css` were inlined; `/admin` now serves minified `/dist/design-system.css` (`15.2 KB` gzipped).
- **React 19 code-splitting (`esbuild --splitting --format=esm`)**:
  - `public/dist/src/chunk-*.js` — shared React 19 runtime (`67.3 KB` gzipped, `Cache-Control: public, max-age=31536000, immutable`).
  - `public/dist/src/react-app.js` — lightweight core UI shell (`6.9 KB` gzipped: paper switcher, Dashboard command centre, Progress Explorer, Plan View, global `Ctrl+K` command palette).
  - `public/dist/src/study-room-entry.js` — lazy-loaded Study Room workspace + alarm watcher (`47.5 KB` gzipped, loaded on demand or on idle after Dashboard settles).

## 4. Recommended Next Roadmap (Post-Acquisition)
1. **Migrate `routes_get.py` & `routes_post.py` into a lightweight dispatch table** (route -> handler fn) to replace large `if/elif` chains and enable OpenAPI spec generation.
2. **Finish migrating remaining vanilla `public/app.js` tabs (`Practice`, `Mocks`, `Mistakes`)** to React feature modules alongside `Dashboard`, `Progress`, `Plan`, and `Study Room`.
3. **Add `TEST_POSTGRES_URL` in CI** against an ephemeral Postgres container so `test_pg_adapter.py` exercises live Neon/Postgres queries on every PR.
4. **Build frontend in CI/deploy pipeline** with `npm ci && npm run build` (and prune stale local `backups/*.bak` files manually when desired).
5. **Complete academic review of the remaining 194 MCQs** flagged in `docs/CONTENT_REVIEW.md` (`MissingDistractors`) via `/admin` → Content & Reports.
