# Changelog (`docs/CHANGELOG.md`)

## 2026-12-22 — UI/UX & Production-Readiness Pass (`ui-ux-prod-readiness`)
1. **Exam Lock:** Fixed `syncExamSetLock()` to hide `.nav-links`, `#pl-paper-bar`, `#legacy-set-pills`, `#mobile-bottom-nav`, `.brand`, and `.nav-right-actions` during active drills/mocks, replacing them with `#pl-locked-set-banner` (SVG lock, paper name, `Q X / Y`, timer, star, menu).
2. **Phone Drill Layout:** Show chapter name only (no internal codes), collapsed case context on phones, safe-area sticky action bar (`Back`, `Skip`, `Check Answer / Next`), first option `< 400px` from top.
3. **Feedback Card & Content Audit:** Fixed pill wrapping and full-text answer wrap; expanded explanations for wrong answers and collapsed behind `Why?` for right answers; removed boilerplate `"Conforms to the statutory requirement / standard."`; exported 60 MCQs lacking distractor reasons to `docs/CONTENT_REVIEW.md`.
4. **Labels:** Standardized marks (`2 marks`), single `Negative marking: none`, unified `Practice drill` / `Mock exam` / `Review` vocabulary, and consolidated mock launches to the `Mocks` tab.
5. **Mocks:** Added Pre-Test Instructions modal (`I have read the instructions` gate), 2x2 palette chip grid, no-scroll `1440x720` action footer, and Recommended + Recent Mock exams list.
6. **Dashboard First Run:** Added `Start here` checklist for new users (`Set exam date`, `15Q Baseline`, `Start today's session`), balanced Daily Goal card, and hid `Ctrl+K` hints on touch devices.
7. **Design System:** Self-hosted `Lora` & `Plus Jakarta Sans` woff2 fonts (`font-display: swap`), replaced emojis with SVG icons, reduced `index.html` inline `style=` attributes from 350 to 47, enforced `>= 44px` touch targets, and added `dd/mm/yyyy` locale hints.
8. **Honest Navigation & Copy:** Hidden `CA Final (Papers 1-6)` dropdown until published, updated landing copy, and added `"Create your free account"` CTA to the interactive sample MCQ.
9. **Speed:** Minified CSS/JS via `esbuild` (`52.5 KB` gzipped first-load), lazy-loaded Google Sign-In, React, and `features.js`, and recorded Render + Neon `Server-Timing` p50/p95 in `docs/PERFORMANCE_REPORT.md`.
10. **Legal & Trust Pages:** Added server-rendered `/privacy`, `/terms`, `/disclaimer`, `/cookies`, `/delete-account`, `/install`, `/contact` (when `SUPPORT_EMAIL` set), and `/sitemap.xml`.
11. **Data & Repo:** Exported 348 MCQs + chapters + topics + handbook to `data/*.json` with `scripts/load_seed_data.py` & `scripts/verify_seed_counts.py`; removed `guest-identity-fix-files/`.
