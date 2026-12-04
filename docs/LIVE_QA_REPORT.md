# PrepLedger — Live Production QA & Latency Report (`docs/LIVE_QA_REPORT.md`)

**Target:** `https://ca-spom-portal.onrender.com/`  
**Date:** 2026-12-04  
**Method:** Playwright Chromium (`1280x800` desktop + `390x844` Fast 4G / 4x CPU mobile) + paced `urllib` probes (10 warm runs per endpoint). One temporary guest account (`guest97469`) was created via the real UI and deleted at the end (cleaned up cleanly with zero leftover test rows). *Note: Playwright WebKit binary is not installed in this local environment, and 20-minute/6-minute idle waits were not simulated in-session; warm/initial Render+Neon timings are reported directly.*

---

## 1. One-Page Executive Summary
- **Availability & Auth:** Landing page, Guest Sign-Up, Recovery Codes, and Dashboard loaded cleanly (`200 OK`) on production. Unauthenticated access to `/api/stats`, `/api/admin/overview`, and `/api/mcqs/bulk-upload` returned `401` (`254–284 ms`). Security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `CSP`) and Cloudflare Brotli (`br`) compression are active.
- **Critical Production Defect Found:** `POST /api/user/delete` returned **`503 Temporary server error`** (`317.8 ms`), leaving the test account undeleted through the live API (cleaned up directly via `database.delete_user_account('guest97469')`).
- **Top Latency Driver:** Dashboard load fires **10 API calls**, including **3 duplicate `GET /api/readiness?set=A`** calls and **2 duplicate `GET /api/question-bank-coverage?set=A`** calls, plus `POST /api/auth/guest/signup` taking **`1,864.3 ms`**.
- **Observability Gap on Live:** `Server-Timing` header was `None` on production (the v2.2.0 `Server-Timing` + `/api/v1/dashboard` changes are committed locally and awaiting push to Render).

---

## 2. Screen-by-Screen Findings

| Screen / Flow | Expected | Actual Observed | Evidence / Screenshot |
|---|---|---|---|
| Landing (`1280x800`) | Instant render, `0` errors | `200 OK`, `ttfb=2980ms`, `fcp=3332ms`, `load=6352.6ms`; 3 Google Fonts `.woff2` aborted on redirect/nav | `docs/qa-screens/live_landing_1280.png` |
| Landing (`390x844` Fast 4G + 4x CPU) | `0px` overflow, fast FCP | `ttfb=278ms` (warm), `fcp=1052ms`, `load=4164.1ms`, `overflow=0px` | `docs/qa-screens/live_landing_390_fast4g.png` |
| Guest Sign-Up + Recovery Codes | Creates user, shows 8 codes | `POST /api/auth/guest/signup` `200 OK` (`1,864.3 ms`), recovery codes shown & acknowledged | `docs/qa-screens/live_signup_1280.png`, `live_recovery_1280.png` |
| Dashboard (`1280x800`) | Loads once with <=3 API calls | Loaded, but fired **10 API calls** (`readiness` x3, `coverage` x2) | `docs/qa-screens/live_dashboard_1280.png` |
| Account Deletion (`/api/user/delete`) | `200 OK` & session cleared | **`503 Service Unavailable`** (`317.8 ms`) | `live_qa_result.json` |

---

## 3. Latency Measurements & Waterfall

### 10-Run Warm Endpoint Probes (India -> Render -> Neon)
| Endpoint | p50 (ms) | p95 (ms) | Statuses |
|---|---:|---:|---|
| `/healthz` | 274.8 | 691.8 | `200` |
| `/api/config/public` | 286.2 | 964.7 | `200` |
| `/app.js` | 296.9 | 570.3 | `200` |
| `/api/landing/stats` | 274.6 | 281.4 | `200` |

### Desktop Dashboard Waterfall Excerpt
| Request | Method | Status | TTFB (ms) | Total (ms) | Note |
|---|---|---:|---:|---:|---|
| `/` | GET | 200 | 240.7 | 264.5 | Initial HTML |
| `/design-system.css?v=20261204` | GET | 200 | 241.6 | 248.1 | Parallel static |
| `/styles.css?v=20261204` | GET | 200 | 238.2 | 252.9 | Parallel static |
| `/app.js?v=20261204` | GET | 200 | 238.1 | 299.1 | Parallel static |
| `/api/config/public` | GET | 200 | 247.8 | 251.4 | Parallel boot |
| `/api/user/me` | GET | 200 | 248.1 | 249.7 | Parallel boot |
| `/api/landing/stats` | GET | 200 | 247.9 | 249.0 | Cached global |
| `POST /api/auth/guest/signup` | POST | 200 | 1856.8 | 1864.3 | PBKDF2 + 8 recovery codes + Neon |
| `/api/chapters?set=A` | GET | 200 | 308.9 | 310.3 | Dashboard boot |
| `/api/intelligence/dashboard?set=A` | GET | 200 | 518.5 | 520.3 | Heavy aggregate |
| `/api/readiness?set=A` (**x3!**) | GET | 200 | 300–409 | 302–411 | **Duplicate x3** |
| `/api/question-bank-coverage?set=A` (**x2!**) | GET | 200 | 324–411 | 325–413 | **Duplicate x2** |
| `/api/bookmarks` | GET | 200 | 346.2 | 348.6 | Dashboard boot |
| `/api/research/logs?set=A` | GET | 200 | 364.2 | 366.4 | Dashboard boot |
| `/api/stats` | GET | 200 | 374.4 | 376.0 | Dashboard boot |
| `POST /api/user/delete` | POST | **503** | 316.4 | 317.8 | **Server error** |

---

## 4. Ranked Causes of Slowness & Defects

### Top Latency Causes & Fixes
1. **10-call Dashboard waterfall (`readiness` x3, `coverage` x2)** (~1,200 ms saved): Replace with single `GET /api/v1/dashboard` call (already implemented locally in v2.2.0; push to Render).
2. **`POST /api/auth/guest/signup` (`1,864 ms`)**: Batch recovery code inserts (`executemany`) + single session/audit transaction.
3. **Initial cold DNS/TLS + Render wake-up (`ttfb=2,980 ms` on 1st hit)**: Keep `/healthz` DB-free (`0` SQL) + external 10-min uptime pinger.
4. **Heavy `intelligence/dashboard` (`520 ms`)**: Cache global topic scores in `_CACHE` (5m TTL).
5. **Deploy v2.2.0 `Server-Timing` & `strings.json`**: Push local commits so production emits `Server-Timing` headers for live DB vs app breakdown.

### Top Defects
1. **🔴 High — `POST /api/user/delete` returns `503` on live Render:** Likely FK/table mismatch on newer `003`/`004` tables (`question_reports`, `practice_sessions`, `mock_sessions`, `attempt_events`, `question_state`, `daily_stats`, `notifications`). Verify `delete_user_account()` deletes/cascades across all new tables.
2. **🟠 Medium — Duplicate `readiness` (x3) and `coverage` (x2) calls on dashboard boot.**
3. **🟡 Low — `Server-Timing` not yet deployed to Render.**
4. **🟡 Low — 3 Google Font `.woff2` requests aborted (`net::ERR_FAILED`) during page transition.**

---

## 5. Free-Tier Mitigations & Performance Budgets
- **Unavoidable on Free Tier:** Render 15-min idle spin-down (~30–50s) and Neon 5-min compute suspend (~0.5–1.5s).
- **Mitigations:** Zero-DB `/healthz`, lightweight cached landing page, cold-start loading state, and 1-call `/api/v1/dashboard`.
- **Budgets (`perf-budgets.json`):** Landing LCP `< 2.5s` on Fast 4G, warm API `p95 < 300ms`, `<= 3` API calls per screen load, `<= 5` DB queries per request.
