# PrepLedger — UI Overlays & Fixed/Sticky Elements Audit (`docs/UI_OVERLAYS.md`)

## K1. Inventory of Overlays, Modals, Drawers, Toasts & Sticky Elements

| # | Element / Selector | Where It Appears | What It Covers Today | Planned Mobile & Tablet Behaviour (<768px / 768–1023px) |
|---|---|---|---|---|
| 1 | `#cold-start-overlay` | Initial app boot | Full viewport | Auto-hides once `initAuth()` completes; `100dvh` safe. |
| 2 | `#auth-screen-modal` | Login / Signup / Choose-ID / Recover | Full viewport centered modal | Convert to full-screen/bottom sheet on `<768px` with sticky submit footer, `16px` inputs, `visualViewport` keyboard offset. |
| 3 | `#workspace-modal` | Account / Workspace info | Centered modal | Convert to bottom sheet on `<768px`; link to Settings tabs. |
| 4 | `#legal-modal` | Privacy / Terms | Centered modal | Scrollable bottom/full sheet on `<768px` with sticky Close button. |
| 5 | Practice Answer Feedback (`.practice-feedback-card` / modal) | Practice Engine after selecting option | On phones, can push or obscure action buttons | **<768px:** Inline panel directly below options (pushes content, never covers options); 1-line summary + expandable `Why?`; sticky bottom action bar (Next, Skip, Bookmark) + auto-scroll so result & Next are both visible. **768–1023px:** Bottom sheet capped at `45dvh` with drag/toggle handle. **>=1024px:** Keep side/inline desktop panel. |
| 6 | `#toast-container` / `.toast` | Global notifications | Can overlap bottom buttons or top header | Position below header (desktop) or above sticky bottom bar (mobile); max 2 stacked, 3.5s auto-dismiss, swipe-dismissible. |
| 7 | `#mock-palette-panel` | CBT Mock Simulator | Takes side/vertical space on phones | **<768px:** Bottom drawer opened by a palette button showing answered/marked counts; slim pinned timer header; Save & Next in sticky bottom bar. |
| 8 | Submit Mock Confirmation & Review Modal | CBT Mock before final submit | Centered modal | Bottom sheet on `<768px` listing unanswered/marked counts with sticky Submit / Cancel footer; Back button closes sheet. |
| 9 | Basic Calculator Modal | CBT Mock toolbar | Centered modal | Compact draggable/bottom sheet on `<768px` with `>=44px` buttons. |
| 10 | Session Expired / Idle Warning Modal | Auth timeout / 2m before expiry | Centered modal (must not block running mock) | Suppress idle modal during active mock (show tiny non-blocking banner instead); on expiry return user to same tab/route after re-login. |
| 11 | Report-a-Problem Modal | Practice / Mock question card | Centered modal | Bottom sheet on `<768px` with Back/Esc close & focus trap. |
| 12 | Glossary & Pillar Tooltips (`.ui-tooltip`) | Handbook & Intelligence | Hover-only fails on touch | Tap-to-open popover on `@media (hover: none)` kept inside viewport, closes on outside tap. |
| 13 | Case Scenario Panel | Practice / Mock case-study Qs | Long text pushes options off-screen on phone | Sticky side-by-side on `>=1024px`; collapsible accordion on `<768px` with max-height internal scroll. |
| 14 | `.mobile-bottom-nav` | App shell on `<768px` | Fixed bottom nav | `env(safe-area-inset-bottom)` padding; `>=44px` tap targets; hidden/replaced by Practice/Mock sticky action bar during active drills. |
