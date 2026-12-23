# Capability Coverage Ledger (`docs/coverage-ledger.md`)

Status legend: **Kept** (existing working behaviour preserved) · **Upgraded** (existing feature enhanced) · **Newly Implemented** (added cleanly as modular ES code) · **Deferred/N/A** (intentionally deferred or server-managed).

| Domain | Status | Implementation / File Reference |
| --- | --- | --- |
| Warm editorial aesthetic (cream/ivory, hairline borders, high-contrast ink, zero bloat) | Kept | `public/design-system.css`, `public/src/styles/columns-left-center.css`, `public/src/styles/planner-right.css` |
| Reactive store, schema versioning, debounced saves, Undo/Redo (`Ctrl/Cmd+Z`, `Ctrl/Cmd+Shift+Z`) | Newly Implemented | `public/src/state/store.js`, `public/src/study-room/storage.js`, `public/src/study-room/StudyRoom.jsx` |
| Soft-delete trash bin, named restore points, edit audit log | Newly Implemented | `public/src/state/store.js` (`softDelete`, `createRestorePoint`, `auditLog`) |
| IndexedDB + `localStorage` fallback, migrations, corruption quarantine, read-only safe mode, quota warning | Newly Implemented | `public/src/storage/idb-adapter.js` |
| Offline sync queue, exponential backoff, `updatedAt` conflict guard | Newly Implemented | `public/src/storage/sync-queue.js`, `public/src/study-room/StudyRoom.jsx` |
| JSON backup/import + diff preview, single-sheet pivot CSV, Markdown daily log, `.ics` calendar export | Newly Implemented | `public/src/utils/exporters.js`, `public/src/study-room/components/SettingsDrawer.jsx`, `CommandPalette.jsx` |
| Multi-profile / exam-cycle switching & clone (default: CA Final May 2027) | Upgraded | `public/src/state/store.js`, `public/src/study-room/components/SettingsDrawer.jsx` |
| Exam countdown config (title, attempt, group mode, prep start, days/weeks/hours, syllabus-sync toggle) | Upgraded | `public/src/study-room/components/LeftZone.jsx`, `public/src/features/countdown-milestones.js` |
| Milestones CRUD, colour tags, DnD reorder, `Alt+Up/Down` helper, overdue/due-soon tints, hover jump-to-date | Upgraded | `public/src/study-room/components/LeftZone.jsx`, `public/src/interactions/drag-resize.js` |
| Searchable Subject & Chapter comboboxes (metadata, ABC, inline add chapter, R1–R5, TYK/PYQ/RTP/MTP flags, prereqs, lecture splitter) | Upgraded | `public/src/study-room/components/SearchableCombobox.jsx`, `public/src/features/syllabus-engine.js` |
| Timer modes, custom durations, gear popover, scroll & hover `-5m/+5m`, Web Audio cues + tick + silent hours, `document.title`, notifications, Wake Lock, queue, micro-reflections | Upgraded | `public/src/study-room/components/CentreZone.jsx`, `public/src/study-room/audio.js`, `public/src/features/focus-timer.js` |
| Quotes curation (pin, custom CRUD, tag filter, copy) & session-linked Scratchpad drawer | Upgraded | `public/src/study-room/quotes.js`, `public/src/features/quotes-scratchpad.js`, `ScratchpadDrawer.jsx` |
| Clock `12H/24H` + timezone/UTC hover tooltip | Upgraded | `public/src/study-room/components/AdvancedCalendar.jsx` |
| Calendar `M/W/D/A` views, drag-to-reschedule, bottom-edge resize (`15m` / `Shift` `5m`), week-start & recurrence helpers | Upgraded | `public/src/study-room/components/AdvancedCalendar.jsx`, `public/src/features/calendar-views.js` |
| Time Placement horizontal scrubber (`6a–10p`), drag-to-shift, overlap detector, idle-gap finder, smart catch-up rebalancer | Upgraded | `public/src/study-room/components/AdvancedCalendar.jsx`, `public/src/features/time-placement.js` |
| Smart quick-add NLP (`P1 FR 45m 8pm`), Duplicate, Defer-to-tomorrow, Bulk select, Filter/search, energy tags, variance | Upgraded | `public/src/study-room/components/AdvancedCalendar.jsx`, `public/src/features/tasks-events.js` |
| Command Palette (`Ctrl/Cmd+K`) with fuzzy ranking + recent commands, `?` cheat sheet, roving tabindex, ARIA live announcer | Upgraded | `public/src/ui/command-palette.js`, `public/src/ui/rail-drawers.js`, `CommandPalette.jsx` |
| Syllabus & Study Ledger drawer (sortable, inline-editable, CSV import/export) | Upgraded | `public/src/study-room/components/SubjectsChecklist.jsx` |
| Analytics drawer (week/month totals, streak, subject balance, SVG sparkline, pace vs exam date) | Upgraded | `public/src/study-room/components/AnalyticsPanel.jsx`, `public/src/features/analytics-pace.js` |
| Warm Editorial light, Warm Charcoal dark, high-contrast mode, font-scale, `prefers-reduced-motion`, `@media print` desk sheet | Upgraded | `public/design-system.css`, `public/src/styles/themes-a11y-print.css` |
| Quiet rail indicator dots (overdue milestones, overlapping blocks today) | Newly Implemented | `public/src/study-room/StudyRoom.jsx`, `public/src/styles/columns-left-center.css` |
| Node ESM smoke-check covering all pure modules | Newly Implemented | `scripts/smoke-check.mjs` |
| Unified Dashboard default landing + Settings toggle, cohort math fix, mock palette 7-col, Admin security audit (`43/43`) | Kept | `database.py`, `server.py`, `public/app.js`, `private_admin/`, `scripts/check.py` |
| Server-side storage of extended `chapter_meta` / `restorePoints` / `trashBin` | Deferred/N/A | Persisted client-side per-user in IndexedDB/`localStorage` + JSON Backup Export/Import to avoid a destructive DB migration. |
