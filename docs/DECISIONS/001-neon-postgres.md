# ADR-001: Neon Serverless PostgreSQL + SQLite Local Fallback
- **Context:** Render free tier has ephemeral local disk; local development should require zero external DB setup.
- **Decision:** Use Neon Postgres (`DATABASE_URL` pooled URI) in production and SQLite (`spom_portal.db`) when `DATABASE_URL` is unset, via a dual adapter in `database.py`.
- **Consequences:** Zero-config local dev + durable cloud Postgres, requiring SQL compatibility between SQLite and Postgres (e.g., qualified `ON CONFLICT` columns).
