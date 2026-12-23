# Assumptions & Decisions Log (`docs/ASSUMPTIONS.md`)

- **Branching:** All 11 items are implemented on branch `ui-ux-prod-readiness` with one commit per numbered item.
- **Database safety:** Local verification runs against SQLite (`DATABASE_URL=sqlite`) unless explicitly verifying Neon Postgres read-only queries (`SELECT` / `Server-Timing`); production Neon data is never altered destructively.
- **Exam Lock:** During an active drill or mock, `.pl-paper-bar`, `.nav-links`, and `#mobile-bottom-nav` are hidden, leaving only the slim `#pl-locked-set-banner` exam header with SVG lock icon, Back/Exit, locked paper name, progress (`Q X / Y`), timer (for mocks), star/bookmark toggle, and compact menu.
- **Feedback Card:** Per-option explanations without specific option-level reasons in the DB are omitted rather than showing boilerplate (`"Conforms to the statutory requirement / standard."`), and those question IDs are exported to `docs/CONTENT_REVIEW.md`.
- **CA Final Dropdown & Copy:** The `CA Final (Papers 1-6)` popover is hidden until a second published exam group/paper exists beyond the two SPOM sets; landing copy avoids claiming content for unpublished papers.
- **Fonts & Assets:** Google Fonts `Lora` and `Plus Jakarta Sans` are self-hosted in `public/fonts/` (or served locally with `font-display: swap` and preload) and `IBM Plex Mono` is removed in favor of system monospace.
- **Legal & Trust Pages:** `/privacy`, `/terms`, `/disclaimer`, `/contact`, `/delete-account`, `/cookies`, and `/install` are server-rendered HTML pages sharing the site design tokens and marked `DRAFT, needs owner and legal review` while `LEGAL_DRAFT=true`.

## 2026-12-23 — Admin Console Security & Quality Hardening
- **`admin_console_audit.py` not present in workspace:** Searched repository recursively; the script was not on disk. Created an equivalent comprehensive security audit suite in `tests/test_admin_security_audit.py` wired into `scripts/check.py` (spawning a throwaway local SQLite server with `ADMIN_BOOTSTRAP_TOKEN`).
- **No git commands:** Per standing workspace instructions ("No git commands — I sync to Git myself"), changes are applied cleanly in order without invoking `git commit`.
- **Backup encryption:** Uses Python stdlib PBKDF2-HMAC-SHA256 + SHA-256 counter keystream + HMAC-SHA256 Encrypt-then-MAC (`prepledger-enc-v1`) so zero external cryptography dependencies are added to Render deployments.
- **Owner 2FA enforcement:** Sensitive owner-only actions (`roles.manage`, `system.manage` backups/flags, `user.delete`, answer-key edits) require `totp_enabled = 1` on the owner account; TOTP setup/enable endpoints remain accessible so an owner can enrol first.
