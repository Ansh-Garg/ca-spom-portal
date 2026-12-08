# PrepLedger Rehaul Report (`docs/REHAUL_REPORT.md`)

**Date:** 2026-12-08  
**Scope:** Phases 1–4, 6, 7 (UI/IA & non-pricing entitlements), and 8 (Node/esbuild + tests + docs). Phase 5 (multi-exam/subject migration) and pricing gates were skipped per owner instruction.

---

## 1. Phase Status & Files Touched

| Phase | Status | Summary | Key Files Touched |
| :--- | :--- | :--- | :--- |
| **1. Auth & Hygiene** | Done | Moved `seed_*.py` → `scripts/seeds/`; hardened `POST /api/auth/google` (`10/5min/IP`, machine-readable `code`, `clock_skew_in_seconds=10`, `SAVEPOINT` around `LASTVAL()`), theme-aware GIS button with retry + fallback. | `server.py`, `database.py`, `public/app.js`, `tests/test_auth_and_security.py`, `scripts/seeds/` |
| **2. Design System Contract** | Done | Unified `--ds-*` tokens + legacy variable aliases in `public/design-system.css`; inline `<head>` pre-paint `data-theme` script + `prefers-color-scheme` listener; swept `var(--success|danger|warning|primary)` & heatmap hex colors. | `public/design-system.css`, `public/adaptive.css`, `public/index.html`, `public/app.js`, `docs/REHAUL.md` |
| **3. Clock-Aware Heatmap** | Done | Added `compute_heatmap_mode(days_left)` in `app/domain/readiness.py` (`onboarding`, `passed`, `countdown <= 14d`, `windowed 15–45d`, `full > 45d`); removed literal `"90-Day"` strings. | `app/domain/readiness.py`, `database.py`, `public/features.js`, `tests/test_unit_domain.py` |
| **4. One Dashboard Request** | Done | Embedded `today_plan` & `days_left` into `GET /api/v1/dashboard` (`5s` TTL cache); added `apiFetch` in-flight GET coalescing; removed redundant boot fetches. | `database.py`, `server.py`, `public/app.js`, `public/features.js` |
| **5. Multi-Exam / Subjects** | Skipped (`TODO(rehaul)`) | Deferred per owner instruction; `Set A/B` remains active. | — |
| **6. One Identity** | Done | `getUserId()` returns authenticated `user_id` when logged in; clears `spom_uid` on auth and generates fresh guest ID on logout; idempotent `migrate_guest_progress` verified. | `public/app.js`, `database.py`, `tests/test_characterization.py` |
| **7. IA & Entitlements** | Done (No Pricing) | Added `plFeatures.can(featureKey)` mirrored with `database.can_user_access_feature()`, full-page Settings, and Today's Plan dashboard command centre; pricing gates skipped per owner instruction. | `public/features.js`, `database.py` |
| **8. Build, Tests & Docs** | Done | Installed Node.js LTS + `esbuild`, added `package.json` (`npm run build`, `npm test`, `npm run check`), updated `README.md` & `.gitignore`. | `package.json`, `README.md`, `.gitignore`, `docs/REHAUL_REPORT.md` |

---

## 2. Before vs After Dashboard Network Calls
- **Before (`docs/LIVE_QA_REPORT.md`):** **10+ API calls** on dashboard boot (`readiness` ×3, `question-bank-coverage` ×2, `chapters`, `intelligence/dashboard`, `stats`, `bookmarks`, `research/logs`, plus `/api/user/preferences`, `/api/v1/today`, `/api/v1/dashboard`).
- **After:** **1 dashboard API call** (`GET /api/v1/dashboard?set=A`) + `GET /api/v1/user/me` on initial boot, with `apiFetch` in-flight GET coalescing preventing duplicates.

---

## 3. Verification Output
- `npm run build`: `public\dist\app.js` (**122.0kb**), `public\dist\features.js` (**51.0kb**) in **24ms**.
- `npm test`: `tests/test_unit_domain.py` (**10/10** passed in `0.013s`) + `tests/test_characterization.py` (**2/2** passed in `1.889s`).
- `npm run check` (`python scripts/check.py`): **ALL MAKE CHECK GATES PASSED** (`0` secrets).
- Contrast Ratios (`light`, `dark`, `high-contrast`): All tested pairs `>= 5.02:1` (documented in `docs/REHAUL.md`).

---

## 4. Remaining `TODO(rehaul)` & Risk Register
1. `TODO(rehaul)`: Phase 5 (`exams`/`subjects`/`chapters` migration + `ENABLE_SUBJECT_MODEL`) deferred until owner approves multi-paper launch.
2. `TODO(rehaul)`: Phase 7 commercial pricing tiers & telemetry `events` table deferred until pricing is finalized.
3. **Risk:** Keep `sync_render.py` updated and upload `ca-spom-portal-render.zip` to GitHub/Render so production receives all fixes.
