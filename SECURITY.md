# Security Overview (PrepLedger)

- **Sessions**: 256-bit random tokens (`secrets.token_urlsafe(32)`) stored as SHA-256 hashes in `sessions` with `HttpOnly`, `SameSite=Lax`, `Path=/` (and `Secure` in production HTTPS).
- **CSRF**: `X-CSRF-Token` header validated against the server-side session's `csrf_token` on all authenticated `POST` and `DELETE` requests.
- **Passwords**: Salted `PBKDF2-HMAC-SHA256` with `600,000` iterations (`hashlib.pbkdf2_hmac`) and constant-time comparison (`secrets.compare_digest`).
- **Recovery Codes**: 8 one-time codes per guest account stored as SHA-256 hashes (`recovery_codes`).
- **Rate Limiting**: Per-IP and per-ID throttling backed by `login_attempts` (5 failed logins → 15-minute lock).
- **Authorization & IDOR Prevention**: Every user-owned query filters by `user_id` derived strictly from the validated server-side session, never from client headers or request bodies.
- **Security Headers**: `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`.
