# PrepLedger Deployment & Repo Hygiene (`docs/DEPLOY.md`)

## 1. Connecting Render to GitHub for Auto-Deploy
1. Push the repository (including `app/`, `public/`, `scripts/`, `tests/`, `docs/`, `.github/`, `server.py`, `database.py`, `config.py`, `requirements.txt`) to GitHub.
   - If using `sync_render.py`, run `python sync_render.py` to generate `Desktop/ca-spom-portal-render` and `Desktop/ca-spom-portal-render.zip`.
2. In Render Dashboard -> **New Web Service** -> Connect your GitHub repository:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `python server.py`
   - **Health Check Path:** `/healthz`
   - **Auto-Deploy:** `Yes` (on push to `main`).

## 2. Required Render Environment Variables
- `DATABASE_URL`: Neon pooled Postgres connection string (`sslmode=require`).
- `DIRECT_DATABASE_URL`: Neon direct connection string (used for migrations/backups).
- `ADMIN_EMAILS`: Comma-separated verified Google emails (first email = `owner`, others = `admin`).
- `GOOGLE_CLIENT_ID`: Google OAuth 2.0 Web Client ID.
- `SITE_URL`: `https://ca-spom-portal.onrender.com`
- `ADMIN_BOOTSTRAP_TOKEN` *(optional, temporary)*: One-time secret used at `/admin/bootstrap` if bootstrapping an owner without Google; remove after use.

## 3. Purging Committed `.db` Files from Git History
If `spom_portal.db` was previously committed, remove it from tracking and purge history before pushing:
```bash
git rm --cached spom_portal.db
git commit -m "Remove tracked SQLite database"
# Purge from full git history (requires git-filter-repo):
pip install git-filter-repo
git filter-repo --path spom_portal.db --invert-paths --force
git push --force --all
```
