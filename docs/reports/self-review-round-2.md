# Self-Review Round 2 — Mobile UX, Accessibility & Offline Support

## Scope
Review of responsive layouts (`360x640`, `390x844`, `1280x800`), WCAG 2.2 AA contrast & tap targets, and offline caching.

## Findings & Actions
1. **High-Contrast Theme:** Added `[data-theme="high-contrast"]` in `public/design-system.css` and `<option value="high-contrast">High Contrast (AAA)</option>` in `public/index.html`.
2. **Tap Targets & Keyboard Navigation:** Command palette items (`.pl-cmdk-item`) and modal close buttons maintain `min-height: 44px` and `:focus-visible` `3px` outline; `Ctrl/Cmd+K` opens the Quick Command Palette from anywhere.
3. **Service Worker Privacy Guard:** `public/sw.js` (`prepledger-static-v20261204b`) caches only read-only `/api/chapters` and `/api/handbook` for offline revision (`prepledger-readonly-v1`) and explicitly bypasses all user-private `/api/*` endpoints.
4. **Playwright Verification:** Verified via `tests/test_ui_adaptive.py`.
