# ADR-002: Server-Side HttpOnly Session Auth & CSRF
- **Context:** Multi-device study requires strict per-user isolation and protection against XSS/CSRF.
- **Decision:** Store opaque 256-bit session tokens (SHA-256 hashed in `sessions`) in `HttpOnly; SameSite=Lax` cookies, paired with `X-CSRF-Token` on all mutating requests.
- **Consequences:** Sessions can be revoked individually or globally and expire cleanly on the server.
