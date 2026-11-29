# PrepLedger
**CA Final SPOM practice and mocks** — Set A (Corporate & Economic Laws) and Set B (Strategic Cost & Performance Management).

## Features
- **Authentication & Multi-Device Sync**: Google Sign-In (`google-auth`) + Guest accounts (`guest#####` with PBKDF2-SHA256 passwords & 8 recovery codes) and unique `@handle` identities.
- **100-Mark CBT Simulator**: 50 questions × 2 marks, 180-minute timer, section tabs, option shuffling, and 5-state palette.
- **10 Practice Modes**: Instant option-by-option explanations, statutory references, and exam trap alerts.
- **Mistakes Book & Handbook**: Spaced revision tracking, flashcards, and quick-reference limits/formulas.
- **Database**: SQLite locally (offline-capable) or managed Neon PostgreSQL via `DATABASE_URL` in production.

## Quick Start (Local)
```bash
python server.py 8080
```
Open `http://localhost:8080` in your browser.

For Neon PostgreSQL and Google OAuth setup, copy `.env.example` to `.env` and see [docs/GOOGLE_SETUP.md](docs/GOOGLE_SETUP.md).

## Backups
```bash
python scripts/backup_restore.py backup
python scripts/backup_restore.py restore backups/prepledger_backup_YYYYMMDD_HHMMSS.json
```
