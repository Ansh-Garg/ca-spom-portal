# PrepLedger Architecture (`docs/ARCHITECTURE.md`)

## 1. System Overview & Request Lifecycle

PrepLedger is a full-stack CA Final & SPOM study portal (SPOM Set A `LAW_SPOM`, SPOM Set B `SCPM_SPOM`, and the 6 CA Final syllabus subjects `FR`, `AFM`, `AUDIT`, `DT`, `IDT`, `IBS`) deployed on Render (Python `ThreadingHTTPServer`) with Neon Serverless PostgreSQL in production and SQLite fallback for zero-config local development.

```
Browser (Landing / App Shell)
  │
  ├── Static assets (/, *.css, *.js, sw.js, manifest.json)
  │     └── Served with gzip, ETag (304), Cache-Control, 0 DB hits
  │
  └── /api/* & /api/v1/*
        ├── /healthz ──────────────────────► 200 OK (0 DB hits)
        ├── /api/config/public, /landing/stats ► Global TTL Cache (5m)
        └── Protected routes ──────────────► HttpOnly session JOIN (1 SQL)
                                             + CSRF check (POST/DELETE)
                                             + Rate limiting
                                             ├── Per-user TTL Cache (45s)
                                             └── Neon Pool / SQLite
```

## 2. Database Schema (Mermaid ER Diagram)

```mermaid
erDiagram
    users ||--o{ sessions : has
    users ||--o{ recovery_codes : owns
    users ||--o{ handle_history : tracks
    users ||--o{ attempt_events : records
    users ||--o{ question_state : derives
    users ||--o{ daily_stats : aggregates
    users ||--o{ attempts : submits
    users ||--o{ mistakes_book : logs
    users ||--o{ bookmarks : saves
    users ||--o{ question_reports : files
    users ||--o{ notifications : receives
    users ||--o| user_preferences : configures
    mcqs ||--o{ attempt_events : targets
    mcqs ||--o{ question_state : tracks
    mcqs ||--o{ mistakes_book : references
    mcqs ||--o{ bookmarks : references
    chapters ||--o{ mcqs : groups
    chapters ||--o{ topics : organizes
```

## 3. Current vs Target Layered Folder Structure

```
ca-spom-portal/
├── config.py                  # 12-factor env config
├── server.py                  # HTTP router, caching, compression, security headers
├── database.py                # Dual SQLite/Postgres adapter, migrations 001-007, queries
├── app/                       # Layered domain & observability modules (Section 2)
│   ├── domain/                # Pure typed business logic (mastery, handles, readiness, scoring)
│   └── observability/         # Request timing, query counting, slow-query log, 24h/7d metrics
├── public/                    # Static assets, design-system.css, adaptive.css, app.js, features.js, strings.json
├── scripts/                   # backup_restore.py, check.py, weekly_efficiency_report.py
├── tests/                     # unit, characterization, reliability, e2e, playwright adaptive UI
└── docs/                      # ARCHITECTURE.md, TECH_DEBT.md, DECISIONS/, prompts/, reports/
```

## 4. External Services & Environment Variables

| Variable | Purpose | Default / Required |
|---|---|---|
| `DATABASE_URL` | Neon pooled Postgres URI (`-pooler...sslmode=require`) | Empty (falls back to SQLite `spom_portal.db`) |
| `DIRECT_DATABASE_URL` | Neon unpooled URI for DDL migrations | Falls back to `DATABASE_URL` |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | Google Sign-In ID-token verification | Empty (hides Google UI cleanly) |
| `ADMIN_HANDLE` | Auto-promotes matching initial handle to `admin` | Empty |
| `BRAND_NAME` / `BRAND_DESCRIPTOR` / `SITE_URL` | White-label brand & canonical URL config | `PrepLedger` / `CA Final SPOM practice and mocks` |
| `SUPPORT_EMAIL` / `LEGAL_DRAFT` | Contact link (hidden if placeholder) & legal draft flag | Placeholder / `true` |
| `PORT` | HTTP bind port | `8080` |
