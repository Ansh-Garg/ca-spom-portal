# PrepLedger UI Standardisation & Engineering Audit (`docs/UI_AUDIT_2026.md`)

## 1. Baseline Metrics (Captured 2026-12-27)
- **Automated gates:** `scripts/check.py` passed 11/11 gates before modification (`17/17` domain unit tests, `7/7` PG adapter + `1` skipped, `43/43` Admin Security Audit, `0px` adaptive UI overflow on 7 viewports).
- **Bundle budget:** First-load core (`dist/app.js` + CSS) = `64.6 KB` gzipped (`<= 70.0 KB` budget); `dist/src/react-app.js` = `7.7 KB` gzipped; `dist/src/chunk-*.js` = `67.3 KB` gzipped; `dist/src/study-room-entry.js` = `47.5 KB` gzipped.
- **CSS metrics:**
  - `public/design-system.css`: `5,018` lines, `142` `!important`, `127` raw hex, `194` custom properties, `27` `@media`.
  - `public/styles.css`: `3,510` lines, `13` `!important`, `64` raw hex, `78` custom properties, `9` `@media`.
  - `public/adaptive.css`: `284` lines, `26` `!important`, `2` raw hex, `6` `@media`.
  - `private_admin/admin.css`: `345` lines, `0` `!important`, `15` raw hex.
- **Inline styles:** `index.html`: `64`, `app.js`: `219`, `features.js`: `122`, `react-app.jsx`: `67`.
- **Content formatting profile across `805` global MCQs:**
  - `333` long questions (`>260` chars), only `24` with `\n`.
  - `171` questions containing inline numbered/roman clauses `(i)/(ii)/(1)/(2)`.
  - `478` long explanations (`>320` chars), only `144` with `\n`.
  - `254` case-study MCQs (`184` with `\n`, `70` flattened).
- **Playwright browsers available in this environment:** Chromium `153.0.8010.12` (available). Firefox and WebKit executables are not installed (reported explicitly as environment limitations).

## 2. Component Inventory
| Component Family | Source(s) | Used In | Duplicates / Divergence | Tests |
| --- | --- | --- | --- | --- |
| MCQ Text Formatter | `public/app.js:formatMCQText()` | Practice, CBT, Mock Review, Flashcards, Studio | Single fn, but flat `<br>` output only; misses Roman clauses, Statement I/II, tables, requirement separation | None -> adding `smoke-check.mjs` |
| MCQ Question Card | `public/index.html` `#practice-card`, `#tab-mock .exam-body`, `renderReviewQuestions()` | Practice, CBT, Results Review | 3 separate markup structures, inconsistent padding/meta bars | `test_ui_adaptive.py` |
| Question Palette | `public/app.js:renderQuestionPalette()` + `#exam-palette-sidebar` | CBT only (Practice has none!) | Dual CSS (`styles.css` + `design-system.css`); legend omits `answered-marked`; colour-only states; full DOM rebuild on every click | Partial -> expanding in `test_ui_matrix.py` |
| Answer Options | `public/app.js` `#p-opt-*`, `#mock-opt-*`, `renderReviewQuestions` | Practice, CBT, Results Review | Missing `role="radio"`, `aria-checked`, keyboard navigation, `align-items: flex-start` multiline drift | Partial |
| Explanation Panel | `_renderPracticeFeedback()`, `renderReviewQuestions()` | Practice, Results Review | Double `Exam Trap: Exam Trap:` prefix; raw `textContent` on `Right answer:`; inconsistent layout | Partial |
| Case Scenario Box | `#practice-case-box`, `#exam-case-box` | Practice, CBT | Toggle header lacks `role="button"`, `tabindex`, `aria-expanded`, keyboard handler | None |
| Buttons & Forms | `design-system.css`, `styles.css` | App-wide | Legacy `--bg-*`/`--primary` vs `--ds-*` tokens bridged via aliases | `test_ui_adaptive.py` |
| Modals / Drawers | `features.js`, `StudyRoom.jsx`, `app.js` palette drawer | Auth, Settings, Study Room, CBT | CBT mobile palette drawer lacks `aria-expanded`, Escape close, focus restore | Partial |
| Paper Switcher / Nav | `react-app.jsx` `InlinePaperBar`, `index.html` `.navbar` | App shell | Need 12-viewport check after adding `Conceptual` tab | `test_ui_adaptive.py` |

## 3. Identified Bugs & Root Causes
1. **Wall-of-text academic rendering (`public/app.js:formatMCQText`):** Emits raw `<br>` inside single paragraphs, ignores Roman clauses `(i)/(ii)`, `Statement I/II`, `Assertion/Reason`, pipe tables, and never separates the final requirement sentence from background facts.
2. **Double trap prefix (`public/app.js:3958` & `4986`):** Prepends `Exam Trap:` / `Trap Alert:` unconditionally even when `q.exam_tip` already begins with `Exam Trap:`.
3. **Raw `Right answer:` text (`public/app.js:3926`):** Uses `textContent`, breaking LaTeX/symbols/newlines in the feedback summary line.
4. **Incomplete 5-state CBT palette legend & colour-only states:** Legend omits `answered-marked`, uses fragile `nth-child(1..4)` CSS, and fails WCAG 2.2 AA `1.4.1` (Use of Color).
5. **Palette performance & a11y gaps:** Full grid DOM rebuild on every `navigateToQuestion()` click; missing `aria-label`, `aria-current="step"`, Arrow-key navigation, `aria-expanded`, Escape close, and focus restoration.
6. **Practice lacks a Question Palette:** Learners cannot jump across questions or see drill progress at a glance.
7. **Option & case-toggle keyboard a11y gaps:** `<div>` click targets lack `role="radio"`, `aria-checked`, `tabindex="0"`, Enter/Space/Arrow keys; `case-scenario-header` lacks `aria-expanded` and keyboard support.
8. **Confusing Practice CTA:** Last question reads `"Finish & Test Question →"` instead of `"Finish Drill →"`.

## 4. Shared Component Architecture & Implementation Sequence
1. **Design Tokens (`public/design-system.css`):** Canonical semantic aliases (`--surface-*`, `--text-*`, `--status-*`, `--cbt-*`), non-colour palette state geometry/markers, semantic legend classes (removing `nth-child`), academic prose typography (`.mcq-*`), multiline option alignment.
2. **Pure Shared Module (`public/src/mcq/format.js`):** Single source of truth for XSS-safe academic content formatting (`formatAcademicContent`, `formatMCQInline`, `stripLeadingLabel`), 5-state palette model (`getPaletteStateMeta`, `summarizePalette`, `renderPaletteButtonHtml`), unit-tested via `scripts/smoke-check.mjs` and bundled cleanly into `public/dist/app.js` by `esbuild`.
3. **MCQ Palette & A11y Unification (`public/index.html`, `public/app.js`):** 5-state CBT legend + smart diff navigation + Arrow-key roving focus + accessible mobile drawer (`Escape` + focus restore) + shared collapsible Practice Progress Palette.
4. **Options, Explanations & Case Toggle (`public/app.js`, `public/index.html`):** Full `radiogroup`/`radio` keyboard support, `aria-expanded` case toggle, fixed double-prefix trap box, inline-formatted `Right answer:` line, consistent Practice & Review hierarchy.
5. **12-Viewport Playwright QA Matrix (`tests/test_ui_matrix.py`):** Tests `320×568` through `1920×1080`, resize transitions without refresh, 100-question palette stress test, keyboard a11y, zero overflow/clipping/console errors, and captures visual QA screenshots to `docs/ui-checks/`.
