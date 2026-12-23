# Admin Console Guide (`docs/ADMIN_GUIDE.md`)

## Accessing `/admin`
- Only authenticated `owner` and `admin` accounts can access `/admin`. All others receive `404`.
- Bootstrap the very first owner once using `POST /api/admin/bootstrap` with `ADMIN_BOOTSTRAP_TOKEN` while zero owners exist.
- Enable 2FA immediately under **Security → Setup / Reset My 2FA**. Owner accounts require 2FA before sensitive actions (role changes, backups, user deletion, answer-key edits).

## Sections
- **Overview:** Key 7-day metrics, **Needs Attention** checklist (open reports, pending MCQs, duplicates, failed logins, backup age, slow queries), content-quality gate counts, and recent audit activity.
- **Users:** Search, filter (`role`, `status`, `auth_type`, `internal`), sort, paginate, export CSV, inspect linked sign-in methods/sessions/activity, revoke individual sessions, force logout/password reset, suspend/reactivate with reason, change role (owner only, reason + step-up), and delete with typed handle confirmation.
- **Content & Reports:** Run the **Academic Content Audit** filters (`missing_distractors`, `short_explanation`, `boilerplate`, `missing_chapter`, `approvable`), publish/unpublish papers, moderate pending MCQs (blocked if review gates fail), and resolve reports.
- **Security:** Review admin 2FA posture, active admin sessions, failed logins, and locked rate-limit keys.
- **Backups:** Download secret-free redacted JSON backups or passphrase-encrypted full backups (`>= 12` char passphrase). Verify or restore locally with:
  ```bash
  python scripts/restore_backup.py prepledger_backup_encrypted.json --passphrase "<secret>" --dry-run
  ```
- **Health:** Monitor endpoint p50/p95 latencies, error rate, cold starts, and slow queries (`> 100ms`).
- **Audit Log:** Append-only audit trail with CSV export.

## Environment Variables
- `ADMIN_BOOTSTRAP_TOKEN` — one-time secret for initial owner promotion.
- `ADMIN_SESSION_IDLE_MINUTES` — admin idle timeout (default `480`).
- `ADMIN_SESSION_ABSOLUTE_HOURS` — admin absolute timeout (default `168`).
- `TRUSTED_PROXY_HOPS` — right-most trusted proxy hops for `X-Forwarded-For` (`1` on Render, `0` locally).
- `SUPPORT_EMAIL` — shown to suspended users on login.
