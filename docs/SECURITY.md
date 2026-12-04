# PrepLedger Security Architecture (`docs/SECURITY.md`)

## 1. Admin & Owner Creation
- **No first-user admin & no handle-based admin:** `create_guest_account()` always creates `role = 'user'`. `ADMIN_HANDLE` is removed.
- **Verified Google Email Allowlist (`ADMIN_EMAILS`):** Comma-separated list of verified Google emails. The first email is granted `owner`; additional emails are granted `admin`.
- **One-Time Bootstrap (`ADMIN_BOOTSTRAP_TOKEN`):** While zero owners exist, an authenticated user can submit `ADMIN_BOOTSTRAP_TOKEN` at `POST /api/admin/bootstrap`. Once consumed (`system_flags.owner_bootstrap_consumed = '1'`), the token is permanently disabled.
- **Last-Owner Protection:** `set_user_role()` and `delete_user_account()` refuse to demote or delete the last remaining `owner`.

## 2. RBAC, Session Limits, Step-Up & TOTP
- **Permissions (`app/domain/permissions.py`):** `owner`, `admin`, and `user` roles mapped to explicit permissions (`users.view`, `users.manage`, `content.edit`, `content.review`, `reports.resolve`, `analytics.view`, `system.view`, `system.manage`, `plans.manage`, `roles.manage`, `audit.view`).
- **Separate `/admin` App:** `/admin`, `/admin/*`, `/admin.html`, `/admin.js`, `/admin.css` return `404` for non-admins and are excluded from `public/index.html` and `public/app.js`.
- **Admin Session Timeouts:** `owner`/`admin` sessions enforce a 30-minute idle timeout and 8-hour absolute timeout.
- **Step-Up Authentication (`POST /api/auth/step-up`):** Sensitive actions (role changes, user deletion, DB backup download, plan assignment, unlinking sign-in methods, merging accounts) require a password or fresh Google sign-in within the last 10 minutes.
- **Optional TOTP 2FA (`app/domain/totp.py`):** RFC 6238 SHA-1 TOTP with 8 SHA-256-hashed one-time backup codes.
- **Append-Only Audit Log (`admin_audit_log`):** Records every admin write, denied admin access attempt, and identity link/unlink/merge.

## 3. Server-Authoritative Scoring & Set Isolation
- Mock and drill sessions store `question_ids_json`, `set_name`, and `option_map_json` (opaque option IDs) on the server.
- Answer keys and explanations are never sent before submission (mocks) or before checking a question (drills).
- `POST /api/submit-test` and `POST /api/practice/check` derive `set_name` from the stored session and reject wrong-Set or foreign question IDs (`400`).

## 4. Support View Feature Flag Notice
- The `support_view` flag is **OFF** by default. Before enabling `support_view` in production, update the public **Privacy Policy** to disclose read-only time-bounded support access.
