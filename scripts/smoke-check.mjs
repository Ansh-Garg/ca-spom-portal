import assert from 'node:assert/strict';

import { migrateRecord, IDB_SCHEMA_VERSION } from '../public/src/storage/idb-adapter.js';
import { resolveConflict, backoffDelayMs } from '../public/src/storage/sync-queue.js';
import { ReactiveStore } from '../public/src/state/store.js';
import { escapeHtml, safeUrl, buildPivotCSV, buildMarkdownDailyLog, buildICalendar, computeSnapshotDiff } from '../public/src/utils/exporters.js';
import { snapMinutes, reorderList, keyboardReorderIndex, encodeDragPayload, decodeDragPayload } from '../public/src/interactions/drag-resize.js';
import { computeCountdownUnits, classifyMilestoneState, computeElapsedRatio } from '../public/src/features/countdown-milestones.js';
import { splitLectureIntoBlocks, checkPrerequisites, buildSpacedRecallQueue } from '../public/src/features/syllabus-engine.js';
import { isSilentHour, normalizeAudioPrefs, createMicroReflection } from '../public/src/features/focus-timer.js';
import { filterQuotes, togglePinnedQuote, filterScratchpadNotes } from '../public/src/features/quotes-scratchpad.js';
import { getWeekStartDate, addDaysISO, expandRecurringDates } from '../public/src/features/calendar-views.js';
import { findOverlaps, findIdleGaps, rebalanceMissedBlocks } from '../public/src/features/time-placement.js';
import { computeVariance, ENERGY_MODES } from '../public/src/features/tasks-events.js';
import { buildSparklinePoints, estimateDailyPace } from '../public/src/features/analytics-pace.js';
import { fuzzyMatchScore, rankCommands } from '../public/src/ui/command-palette.js';
import { nextRovingIndex } from '../public/src/ui/rail-drawers.js';
import {
  formatAcademicContent,
  formatMCQInline,
  stripLeadingLabel,
  getPaletteAriaLabel,
  summarizePalette,
  renderPaletteButtonHtml,
} from '../public/src/mcq/format.js';

let passed = 0;
function check(name, fn) {
  fn();
  passed += 1;
  console.log(`[PASS] ${name}`);
}

check('idb-adapter schema migration', () => {
  const res = migrateRecord({ schema_version: 1, foo: 'bar' }, IDB_SCHEMA_VERSION, {
    2: (r) => ({ ...r, v2: true }),
    3: (r) => ({ ...r, v3: true }),
  });
  assert.equal(res.schema_version, 3);
  assert.equal(res.data.v2, true);
  assert.equal(res.data.v3, true);
});

check('sync-queue conflict guard & exponential backoff', () => {
  assert.equal(resolveConflict({ updated_at: '2026-12-01T10:00:00Z' }, { updated_at: '2026-12-02T10:00:00Z' }).winner, 'server');
  assert.equal(resolveConflict({ updated_at: '2026-12-03T10:00:00Z' }, { updated_at: '2026-12-02T10:00:00Z' }).winner, 'local');
  assert.ok(backoffDelayMs(3) > backoffDelayMs(1));
  assert.ok(backoffDelayMs(99) <= 60000);
});

check('ReactiveStore undo/redo, trash bin, restore points & profile clone', () => {
  const st = new ReactiveStore({ data: { count: 1 } });
  st.update((s) => ({ ...s, data: { count: 2 } }), { label: 'inc' });
  assert.equal(st.getState().data.count, 2);
  assert.equal(st.undo(), 'inc');
  assert.equal(st.getState().data.count, 1);
  assert.equal(st.redo(), 'inc');
  assert.equal(st.getState().data.count, 2);
  st.softDelete('event', { id: 7, title: 'FR block' });
  assert.equal(st.getState().trashBin.length, 1);
  assert.equal(st.restoreFromTrash(st.getState().trashBin[0].id).item.id, 7);
  const rp = st.createRestorePoint('Before Exam');
  st.update((s) => ({ ...s, data: { count: 99 } }));
  assert.equal(st.applyRestorePoint(rp.id), true);
  assert.equal(st.getState().data.count, 2);
  const cloned = st.cloneProfile('ca_final_may_2027', 'Nov 2027 Clone');
  assert.equal(st.getState().profiles.length, 2);
  assert.equal(st.getState().activeProfileId, cloned.id);
});

check('exporters XSS safety, pivot CSV, Markdown, .ics & snapshot diff', () => {
  assert.equal(escapeHtml('<script>x</script>'), '&lt;script&gt;x&lt;/script&gt;');
  assert.equal(safeUrl('javascript:alert(1)'), '#');
  assert.equal(safeUrl('https://icai.org'), 'https://icai.org');
  const csv = buildPivotCSV({ sessions: [{ session_date: '2026-12-23', subject_code: 'FR', duration_minutes: 45 }], events: [] });
  assert.ok(csv.includes('Profile,RecordType') && csv.includes('FR'));
  const md = buildMarkdownDailyLog({ dateIso: '2026-12-23', sessions: [{ session_date: '2026-12-23', subject_code: 'FR', duration_minutes: 45 }] });
  assert.ok(md.includes('# Study Log — 2026-12-23'));
  const ics = buildICalendar([{ id: 1, title: 'Ind AS, Leases', event_date: '2026-12-23', start_time: '09:00', duration_minutes: 60 }], [{ id: 'm1', title: 'Rev 1', target_date: '2027-02-01' }]);
  assert.ok(ics.includes('BEGIN:VCALENDAR') && ics.includes('Ind AS\\, Leases') && ics.includes('[Milestone] Rev 1'));
  const diff = computeSnapshotDiff({ session_queue: [1] }, { session_queue: [1, 2, 3] });
  assert.equal(diff.find((d) => d.key === 'session_queue').delta, 2);
});

check('drag-resize snap, reorder & keyboard reorder', () => {
  assert.equal(snapMinutes(47, { step: 15 }), 45);
  assert.equal(snapMinutes(47, { step: 15, shiftKey: true }), 45);
  assert.equal(snapMinutes(48, { step: 15, shiftKey: true }), 50);
  assert.deepEqual(reorderList(['a', 'b', 'c'], 0, 2), ['b', 'c', 'a']);
  assert.equal(keyboardReorderIndex(1, 3, 'ArrowUp', true), 0);
  assert.equal(keyboardReorderIndex(1, 3, 'ArrowDown', true), 2);
  assert.deepEqual(decodeDragPayload(encodeDragPayload('task', { id: 1 })), { _pl_dnd: 1, kind: 'task', data: { id: 1 } });
});

check('countdown & milestones math', () => {
  const cd = computeCountdownUnits('2027-05-03', new Date(2026, 11, 23), 'weeks');
  assert.equal(cd.days, 131);
  assert.equal(cd.value, '18w 5d');
  assert.equal(classifyMilestoneState({ completed: false }, -2), 'overdue');
  assert.equal(classifyMilestoneState({ completed: false }, 2), 'due_soon');
  assert.equal(computeElapsedRatio('2026-12-01', '2026-12-31', new Date(2026, 11, 16)), 50);
});

check('syllabus lecture splitter, prereqs & spaced recall queue', () => {
  const blks = splitLectureIntoBlocks(135, 45, { subjectCode: 'FR', chapter: 'Ind AS 115' });
  assert.equal(blks.reduce((a, b) => a + b.duration_min, 0), 135);
  assert.equal(checkPrerequisites('Consolidation', { Consolidation: ['Ind AS 103'] }, new Set()).ready, false);
  const q = buildSpacedRecallQueue({ 'FR::ind as 115': { status: 'In Progress', pyq_done: false, priority: 'A' } }, '2026-12-23');
  assert.equal(q.length, 1);
});

check('focus timer silent hours, audio prefs & micro-reflection', () => {
  assert.equal(isSilentHour(new Date('2026-12-23T01:30:00'), { enabled: true, start: '23:00', end: '06:00' }), true);
  assert.equal(isSilentHour(new Date('2026-12-23T14:00:00'), { enabled: true, start: '23:00', end: '06:00' }), false);
  assert.equal(normalizeAudioPrefs({ volume: 2 }).volume, 1);
  assert.equal(createMicroReflection({ subjectCode: 'FR', durationMin: 50, note: 'Good flow' }).duration_minutes, 50);
});

check('quotes curation & scratchpad search', () => {
  assert.equal(filterQuotes([{ text: 'a', tag: 'Focus' }, { text: 'b', tag: 'Calm' }], { tag: 'Focus' }).length, 1);
  assert.deepEqual(togglePinnedQuote(['a'], 'b'), ['a', 'b']);
  assert.deepEqual(togglePinnedQuote(['a', 'b'], 'a'), ['b']);
  assert.equal(filterScratchpadNotes([{ text: 'Sec 186', subject_code: 'LAW_SPOM' }], { query: '186' }).length, 1);
});

check('calendar week-start, day stepping & recurrence', () => {
  const wsMon = getWeekStartDate(new Date(2026, 11, 23), 'mon');
  assert.equal(wsMon.getDay(), 1);
  assert.equal(addDaysISO('2026-12-31', 1), '2027-01-01');
  assert.equal(expandRecurringDates('2026-12-23', 'weekdays', 5).length, 5);
});

check('time placement overlaps, gaps & catch-up rebalance', () => {
  const overlaps = findOverlaps([
    { id: 1, title: 'A', start_time: '09:00', end_time: '10:30' },
    { id: 2, title: 'B', start_time: '10:00', end_time: '11:00' },
  ]);
  assert.equal(overlaps.length, 1);
  const gaps = findIdleGaps([{ start_time: '09:00', end_time: '11:00' }], { dayStart: '06:00', dayEnd: '13:00', minGapMin: 30 });
  assert.equal(gaps.length, 2);
  const plan = rebalanceMissedBlocks(
    [{ id: 9, duration_minutes: 60, category: 'study' }, { id: 10, duration_minutes: 180, category: 'exam' }],
    {},
    '2026-12-24',
    '2027-05-03',
  );
  assert.equal(plan.length, 1);
  assert.equal(plan[0].id, 9);
});

check('tasks variance, analytics sparkline, fuzzy command palette & roving tabindex', () => {
  assert.equal(ENERGY_MODES.length, 4);
  assert.equal(computeVariance(60, 75).label, '+15m over');
  assert.ok(buildSparklinePoints([10, 40, 25]).includes(','));
  assert.equal(estimateDailyPace(20, 10).perDay, 2);
  assert.ok(fuzzyMatchScore('p1fr', 'Focus: P1 · FR') > 0);
  const ranked = rankCommands([{ id: 'a', label: 'Export JSON' }, { id: 'b', label: 'Export CSV' }], 'export', ['b']);
  assert.equal(ranked[0].id, 'b');
  assert.equal(nextRovingIndex(2, 3, 'ArrowDown'), 0);
});

check('academic MCQ formatter: paragraphs, clauses, requirement split, tables, math, XSS & trap prefix', () => {
  // 1. XSS safety
  const xss = formatAcademicContent('<script>alert(1)</script> & "test" \'x\'');
  assert.ok(!xss.includes('<script>') && xss.includes('&lt;script&gt;') && xss.includes('&#39;'));

  // 2. Multi-paragraph + requirement split on long single-paragraph question
  const longQ = 'Aarav Global Ltd. is an unlisted public company having paid-up capital of ₹80 crore and turnover of ₹320 crore. The lone woman director resigned on 15 January 2026. The immediate next Board meeting was held on 10 February 2026. By what latest date must the company fill the intermittent vacancy under Section 149(1)?';
  const fq = formatAcademicContent(longQ, { mode: 'question' });
  assert.ok(fq.includes('<p class="mcq-para">') && fq.includes('<p class="mcq-req">By what latest date'), fq);

  // 3. Inline numbered & roman clauses
  const cl = formatAcademicContent('Evaluate items: (1) ₹2L penal charges (2) ₹15k cheque fine (3) ₹40k forfeiture. Which are taxable?', { mode: 'question' });
  assert.ok(cl.includes('<ul class="mcq-clauses">') && cl.includes('(1)') && cl.includes('(2)') && cl.includes('(3)'), cl);
  const rom = formatAcademicContent('Consider: (i) Factory lease (ii) Equity shares (iii) Bank bond.', { mode: 'block' });
  assert.ok(rom.includes('<ul class="mcq-clauses">') && rom.includes('(i)') && rom.includes('(ii)'), rom);

  // 4. Statement I / II & Assertion/Reason
  const st = formatAcademicContent('Statement I: GST is destination-based. Statement II: Exports are zero-rated.');
  assert.ok(st.includes('Statement I:') && st.includes('Statement II:') && st.includes('mcq-clauses'), st);

  // 5. Pipe table rendering
  const tbl = formatAcademicContent('Data:\n| Year | Amount |\n| --- | --- |\n| 2026 | ₹100 |\n| 2027 | ₹120 |');
  assert.ok(tbl.includes('<table class="mcq-table">') && tbl.includes('<th>Year</th>') && tbl.includes('₹120'), tbl);

  // 6. Bullet / numbered markdown lists
  const ul = formatAcademicContent('Facts:\n- First point\n- Second point');
  assert.ok(ul.includes('<ul class="mcq-clauses">') && ul.includes('<li>First point</li>'), ul);
  const ol = formatAcademicContent('1. Step one\n2. Step two');
  assert.ok(ol.includes('<ol class="mcq-clauses">') && ol.includes('<li>Step two</li>'), ol);

  // 7. LaTeX math + inline option mode
  const math = formatMCQInline('Profit $= \\frac{a}{b} \\times 100\\%$ -> $\\ge 50\\%$');
  assert.ok(math.includes('×') && math.includes('≥') && math.includes('→') && !math.includes('<p'), math);

  // 8. Double trap prefix strip
  assert.equal(stripLeadingLabel('Exam Trap (May 2027): Check end-use.', [/^Exam Trap(?:\s*\([^)]+\))?\s*:\s*/i]), 'Check end-use.');
  assert.equal(stripLeadingLabel('Trap Alert: Remember Sec 50.', [/^Trap Alert\s*:\s*/i]), 'Remember Sec 50.');
});

check('MCQ 5-state palette model, summary, ARIA label & button renderer', () => {
  const s = summarizePalette(['answered', 'not-answered', 'marked-review', 'answered-marked', 'not-visited', 'unknown']);
  assert.equal(s.answered, 1);
  assert.equal(s.notAnswered, 1);
  assert.equal(s.markedReview, 1);
  assert.equal(s.answeredMarked, 1);
  assert.equal(s.notVisited, 2);
  assert.equal(s.answeredTotal, 2);
  assert.equal(s.total, 6);
  const lbl = getPaletteAriaLabel(4, 'answered-marked', true);
  assert.ok(lbl.includes('Question 4') && lbl.includes('Answered and marked for review') && lbl.includes('current question'));
  const html = renderPaletteButtonHtml(3, 'answered-marked', true, 'app.navigateToQuestion(3)');
  assert.ok(html.includes('aria-current="step"') && html.includes('current-active') && html.includes('answered-marked'));
});

check('academic formatter converts *italic* and **bold** safely after escaping', () => {
  const out = formatMCQInline('Central Govt *mandatorily* orders under **Sec 210(2)** <script>x</script>');
  assert.ok(out.includes('<em>mandatorily</em>'));
  assert.ok(out.includes('<strong>Sec 210(2)</strong>'));
  assert.ok(out.includes('&lt;script&gt;x&lt;/script&gt;') && !out.includes('<script>'));
});

console.log(`\nSMOKE CHECK COMPLETE: ${passed} PASS, 0 FAIL`);
