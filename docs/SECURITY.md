# Security Controls (`docs/SECURITY.md`)

## Admin Console & Private Asset Isolation
- `admin.html`, `admin.js`, and `admin.css` live in `private_admin/` (outside `public/`), unreachable by the static file handler.
- Every request path is normalized (`normalize_request_path`: repeated percent-decode, backslash normalization, `//` collapse, `.`/`..` resolution, trailing-slash strip, lowercase) before checking `is_admin_file_path()`.
- Unauthorized requests to `/admin*` return `404` with `X-Robots-Tag: noindex, nofollow`. Authorized responses include `Cache-Control: no-store` and `<meta name="robots" content="noindex, nofollow">`.

## Authentication, Sessions & 2FA
- HttpOnly, SameSite=Lax cookies (`pl_session`, `pl_csrf`); `Secure` added over HTTPS.
- Admin/owner sessions enforce `ADMIN_SESSION_IDLE_MINUTES` (default `480`) and `ADMIN_SESSION_ABSOLUTE_HOURS` (default `168`).
- Users with `totp_enabled` must supply a valid, unused RFC 6238 code at login (`totp_required`) and alongside their password for `/api/auth/step-up`. Each 30-second step is recorded in `totp_last_used_step` to block replay attacks.
- Rate limits apply to login, TOTP login/verify, step-up, bootstrap, account merge, general admin endpoints (`120 req/min` per session), and sensitive admin actions (`10 req/min`).
- Owner accounts must enable 2FA before performing sensitive actions (`roles.manage`, `system.manage`, `user.delete`, answer-key changes).

## Role Hierarchy & Account States
- `can_manage(actor_role, target_role)` enforces `owner > admin > user`; admins cannot modify admins, owners, or themselves.
- Suspended users receive `403 {"error": "account_suspended"}` at login with a support contact message.
- Force-reset (`must_reset_password = 1`) revokes sessions and blocks API routes with `403 {"error": "password_reset_required"}` until completed.

## Account Merge Security
- `/api/auth/identities/merge` and `/api/auth/identities/merge-preview` always derive `keep_user_id` from the authenticated session, require step-up, require proof of ownership of the secondary account (password or verified Google ID token), refuse admin/owner/suspended accounts, rate limit, preserve a 7-day `account_merges` snapshot, and write both IDs to `admin_audit_log`.

## Network Trust
- Client IPs come from `extract_client_ip(..., trusted_proxy_hops=config.TRUSTED_PROXY_HOPS)`. Default `TRUSTED_PROXY_HOPS` is `1` on Render and `0` locally.

## Answer-Key Integrity & Backups
- Changing `correct_option` requires step-up, a reason (`>= 10` characters), and a source/section reference, writing an immutable `mcq_versions` snapshot and audit record.
- Backups dynamically introspect all tables, strip secret columns and secret-only tables by default, support optional passphrase-encrypted full backups (`prepledger-enc-v1`, PBKDF2-HMAC-SHA256 + Encrypt-then-MAC), stream in chunks, and restore cleanly via `scripts/restore_backup.py`.
