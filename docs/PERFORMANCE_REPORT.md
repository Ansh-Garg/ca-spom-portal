# PrepLedger Performance Report (`docs/PERFORMANCE_REPORT.md`)

**Measured Date:** 2026-12-22  
**Target:** `https://ca-spom-portal.onrender.com/` (Render + Neon Serverless PostgreSQL)

---

## 1. First-Load Asset Budget (`< 70 KB` Gzipped)

All CSS and JS are bundled and minified via `esbuild` (`npm run build`). Google Sign-In (`accounts.google.com/gsi/client`), `dist/features.js`, `dist/src/react-app.js`, and `/admin` (`admin.js`) are lazy-loaded on demand and excluded from the initial page load.

| Asset | Gzipped Size |
| :--- | :---: |
| `public/dist/styles.css` | 9.4 KB |
| `public/dist/design-system.css` | 5.0 KB |
| `public/dist/adaptive.css` | 1.8 KB |
| `public/fonts/fonts.css` | 0.2 KB |
| `public/dist/app.js` | 36.2 KB |
| **Total First-Load JS + CSS** | **52.5 KB** *(Target: < 70 KB)* |

---

## 2. Live Render + Neon Latency (`Server-Timing`)

Measured against `https://ca-spom-portal.onrender.com/`:

| Probe | Client RTT | `Server-Timing` Header | DB Queries |
| :--- | :---: | :--- | :---: |
| Cold `GET /healthz` | 458.7 ms | *(static zero-DB)* | 0 |
| Cold `GET /api/landing/stats` | 409.8 ms | `app;dur=85.5, db;dur=57.0;desc="q=2"` | 2 |
| Warm `GET /api/landing/stats` (`n=10`) | p50: 307.4 ms · p95: 469.6 ms | `app;dur=0.1, db;dur=0.0;desc="q=0"` | 0 (TTL cache hit) |
