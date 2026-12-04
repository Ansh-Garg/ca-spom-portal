# PrepLedger Admin Guide (`docs/ADMIN_GUIDE.md`)

## 1. Becoming Owner
- **Option A (Recommended):** Set `ADMIN_EMAILS=you@gmail.com` in Render environment variables and sign in with Google using that verified email. The first email in `ADMIN_EMAILS` is automatically granted `owner`.
- **Option B (One-Time Bootstrap Token):** Set `ADMIN_BOOTSTRAP_TOKEN=<long-random-secret>` when zero owners exist, sign in, and `POST /api/admin/bootstrap` with `{"token": "..."}`. The token is consumed and permanently disabled after first use.

## 2. Accessing the Admin Console
- Navigate to `/admin` (returns `404` for non-admin accounts).
- Use the **Student View** button in the Admin sidebar (or Settings) to switch between Admin Console and normal student view.

## 3. Daily Admin Tasks
- **Content & Reports (`/admin` -> Content):** Approve/reject user-submitted MCQs and resolve question reports (`fixed` / `rejected`). Answer-key corrections automatically re-score affected attempts and notify the reporter.
- **Item Analysis (`/admin` -> Analytics):** Review questions flagged with `n >= 20` attempts.
- **Audit Log (`/admin` -> Audit Log):** Inspect all admin actions and export CSV.

## 4. Incident Response
- **Suspend a user:** Admin Console -> Users -> **Suspend** (revokes all active sessions immediately).
- **Force logout:** Admin Console -> Users -> **Force Logout**.
- **Restore a backup:** Run `python scripts/backup_restore.py restore backups/<file>.json` against `DIRECT_DATABASE_URL`.
