# Prompt Template: UI Change
- **Goal:** Modify layout, overlays, or components.
- **Context to read first:** `public/design-system.css`, `public/adaptive.css`, `docs/UI_OVERLAYS.md`, `docs/CONTENT_STYLE.md`.
- **Constraints:** `>=44px` tap targets, `16px` inputs, `0px` horizontal overflow, 1 primary forward button on mobile, WCAG 2.2 AA contrast.
- **Acceptance criteria:** `tests/test_ui_adaptive.py` passes across all 6 viewports with zero console errors.
- **Test plan:** `python tests/test_ui_adaptive.py` + inspect `docs/ui-checks/`.
- **Rollback plan:** Revert CSS/HTML/JS commit.
- **Report format:** Viewports tested, screenshots saved, console error count.
