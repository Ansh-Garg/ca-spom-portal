# ADR-004: Unique @handle Rules & Cooldown
- **Context:** Users need memorable handles for login and account confirmation without spoofing admin/system names.
- **Decision:** Enforce `^[a-zA-Z0-9._-]{3,24}$`, block reserved words and leetspeak look-alikes (`app/domain/handles.py`), enforce `uq_users_handle_lower` in DB, and 30-day cooldown on changes.
- **Consequences:** Safe against race conditions and impersonation.
