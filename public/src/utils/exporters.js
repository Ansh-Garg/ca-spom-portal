/**
 * XSS-safe escaping and import/export formatters:
 * JSON snapshot + diff preview, single-sheet pivot-ready CSV,
 * Markdown daily log, and RFC 5545 .ics calendar export.
 */

export function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export function safeUrl(url) {
  const s = String(url ?? '').trim();
  if (!s) return '#';
  if (/^(https?:|mailto:|\/)/i.test(s)) return s;
  return '#';
}

function csvCell(v) {
  const s = String(v ?? '');
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

/** Single-sheet pivot-ready CSV combining subjects, chapters, sessions, and events. */
export function buildPivotCSV({ sessions = [], events = [], chapterMeta = {}, profile = 'CA Final May 2027' } = {}) {
  const header = ['Profile', 'RecordType', 'Date', 'StartTime', 'EndTime', 'Subject', 'Chapter', 'ModeOrCategory', 'DurationMin', 'Status', 'Priority', 'EnergyTag', 'Notes'].join(',');
  const rows = [];
  sessions.forEach((s) => {
    const k = `${String(s.subject_code || '').toUpperCase()}::${String(s.chapter || '').trim().toLowerCase()}`;
    const cm = chapterMeta[k] || {};
    rows.push([
      profile, 'session', s.session_date || '', '', '',
      s.subject_code || '', s.chapter || '', s.mode || 'focus',
      s.duration_minutes || 0, 'completed', cm.priority || '',
      s.energy_tag || '', s.notes || '',
    ].map(csvCell).join(','));
  });
  events.forEach((e) => {
    rows.push([
      profile, 'event', e.event_date || '', e.start_time || '', e.end_time || '',
      e.subject_code || '', e.chapter_code || '', e.category || 'study',
      e.duration_minutes || 0, e.status || 'scheduled', '',
      e.energy_tag || '', e.notes || '',
    ].map(csvCell).join(','));
  });
  return [header, ...rows].join('\n');
}

/** Daily study log rendered as crisp Markdown. */
export function buildMarkdownDailyLog({ dateIso, sessions = [], events = [], targets = [], notes = [] } = {}) {
  const day = dateIso || new Date().toISOString().slice(0, 10);
  const daySessions = sessions.filter((s) => !dateIso || String(s.session_date || '').slice(0, 10) === day);
  const dayEvents = events.filter((e) => !dateIso || String(e.event_date || '').slice(0, 10) === day);
  const totalMin = daySessions.reduce((a, b) => a + Number(b.duration_minutes || 0), 0);
  return [
    `# Study Log — ${day}`,
    '',
    `Total focus: **${totalMin} min**`,
    '',
    '## Completed Sessions',
    ...(daySessions.length
      ? daySessions.map((s) => `- **${s.subject_code}** (${s.mode || 'focus'}) — ${s.duration_minutes || 0}m${s.notes ? ` · _${s.notes}_` : ''}`)
      : ['- _No sessions logged_']),
    '',
    '## Scheduled Blocks',
    ...(dayEvents.length
      ? dayEvents.map((e) => `- [${e.status === 'completed' ? 'x' : ' '}] ${e.start_time ? `${e.start_time} ` : ''}**${e.title}** (${e.duration_minutes || 60}m)`)
      : ['- _No events scheduled_']),
    '',
    '## Targets',
    ...(targets.length
      ? targets.slice(0, 30).map((t) => `- [${t.status === 'completed' ? 'x' : ' '}] ${t.title} (${t.subject_code || 'GENERAL'})`)
      : ['- _No targets_']),
    ...(notes.length ? ['', '## Scratchpad', ...notes.slice(0, 20).map((n) => `- ${n.text}`)] : []),
  ].join('\n');
}

function icsEscape(s) {
  return String(s ?? '').replace(/\\/g, '\\\\').replace(/\n/g, '\\n').replace(/,/g, '\\,').replace(/;/g, '\\;');
}

function toIcsStamp(dateIso, hhmm = '09:00') {
  const d = String(dateIso || '').replace(/-/g, '').slice(0, 8);
  const t = String(hhmm || '09:00').replace(/:/g, '').slice(0, 4).padEnd(4, '0');
  return `${d}T${t}00`;
}

/** RFC 5545 .ics calendar export compatible with Google / Apple / Outlook Calendar. */
export function buildICalendar(events = [], milestones = [], calName = 'PrepLedger Study Plan') {
  const lines = [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//PrepLedger//Study Room//EN',
    `X-WR-CALNAME:${icsEscape(calName)}`,
  ];
  events.forEach((e) => {
    if (!e.event_date) return;
    const start = e.start_time || '09:00';
    const [h, m] = start.split(':').map(Number);
    const dur = Math.max(15, Number(e.duration_minutes) || 60);
    const endTotal = Math.min(23 * 60 + 55, (h || 9) * 60 + (m || 0) + dur);
    const end = e.end_time || `${String(Math.floor(endTotal / 60)).padStart(2, '0')}:${String(endTotal % 60).padStart(2, '0')}`;
    lines.push(
      'BEGIN:VEVENT',
      `UID:pl-ev-${e.id || Math.random().toString(36).slice(2)}@prepledger`,
      `DTSTART:${toIcsStamp(e.event_date, start)}`,
      `DTEND:${toIcsStamp(e.event_date, end)}`,
      `SUMMARY:${icsEscape(e.title)}`,
      `DESCRIPTION:${icsEscape(`${e.subject_code || ''} ${e.notes || ''}`.trim())}`,
      'END:VEVENT',
    );
  });
  milestones.forEach((ms) => {
    if (!ms.target_date) return;
    const d = String(ms.target_date).replace(/-/g, '').slice(0, 8);
    lines.push(
      'BEGIN:VEVENT',
      `UID:pl-ms-${ms.id || Math.random().toString(36).slice(2)}@prepledger`,
      `DTSTART;VALUE=DATE:${d}`,
      `SUMMARY:${icsEscape(`[Milestone] ${ms.title}`)}`,
      'END:VEVENT',
    );
  });
  lines.push('END:VCALENDAR');
  return lines.join('\r\n');
}

/** Structural diff summary before importing a JSON backup snapshot. */
export function computeSnapshotDiff(currentMeta = {}, incomingMeta = {}) {
  const count = (obj, k) => (Array.isArray(obj?.[k]) ? obj[k].length : Object.keys(obj?.[k] || {}).length);
  const fields = [
    ['chapter_meta', 'Chapter metadata entries'],
    ['custom_chapters', 'Custom chapter groups'],
    ['session_queue', 'Queued focus blocks'],
    ['scratchpad_notes', 'Scratchpad notes'],
    ['pinned_quotes', 'Pinned quotes'],
    ['custom_quotes', 'Custom quotes'],
  ];
  return fields.map(([key, label]) => ({
    key,
    label,
    current: count(currentMeta, key),
    incoming: count(incomingMeta, key),
    delta: count(incomingMeta, key) - count(currentMeta, key),
  }));
}
