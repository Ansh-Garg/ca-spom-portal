export const ALL_SUBJECT_OPTIONS = [
  { code: 'FR', label: 'P1 · FR', name: 'Financial Reporting', group: 'group_1' },
  { code: 'AFM', label: 'P2 · AFM', name: 'Advanced Financial Management', group: 'group_1' },
  { code: 'AUDIT', label: 'P3 · Audit', name: 'Advanced Auditing, Assurance & Professional Ethics', group: 'group_1' },
  { code: 'DT', label: 'P4 · DT', name: 'Direct Tax Laws & International Taxation', group: 'group_2' },
  { code: 'IDT', label: 'P5 · IDT', name: 'Indirect Tax Laws', group: 'group_2' },
  { code: 'IBS', label: 'P6 · IBS', name: 'Integrated Business Solutions', group: 'group_2' },
  { code: 'LAW_SPOM', label: 'SPOM A · Law', name: 'Corporate and Economic Laws', isSpom: true },
  { code: 'SCPM_SPOM', label: 'SPOM B · SCPM', name: 'Strategic Cost and Performance Management', isSpom: true },
];

export const SUBJECT_LABEL_MAP = [
  ...ALL_SUBJECT_OPTIONS,
  { code: 'GENERAL', label: 'General', name: 'General' },
].reduce((acc, s) => {
  acc[s.code] = s.label;
  return acc;
}, {});

export function getActiveSubjectOptions(personalization) {
  const activeCodes = Array.isArray(personalization?.active_codes) ? personalization.active_codes : null;
  if (!activeCodes || activeCodes.length === 0) return ALL_SUBJECT_OPTIONS.slice(0, 6);
  const set = new Set(activeCodes);
  return ALL_SUBJECT_OPTIONS.filter((s) => set.has(s.code));
}

/** Return chapter objects matching a subject code (plus optional checklist items). */
export function getChaptersForSubject(subjectCode, dbChapters = [], checklist = null) {
  const sub = String(subjectCode || '').toUpperCase();
  if (!sub || sub === 'GENERAL') return [];
  const out = [];
  const seen = new Set();
  const push = (code, name) => {
    const cleanName = String(name || '').trim();
    if (!cleanName) return;
    const key = cleanName.toLowerCase();
    if (seen.has(key)) return;
    seen.add(key);
    out.push({ code: String(code || cleanName), name: cleanName });
  };
  (Array.isArray(dbChapters) ? dbChapters : []).forEach((ch) => {
    const setCode = String(ch.set_name || '').toUpperCase();
    const chCode = String(ch.code || '').toUpperCase();
    if (
      (sub === 'LAW_SPOM' && setCode === 'A') ||
      (sub === 'SCPM_SPOM' && setCode === 'B') ||
      setCode === sub ||
      chCode.startsWith(`${sub}_`)
    ) {
      push(ch.code || ch.name, ch.name);
    }
  });
  if (Array.isArray(checklist)) {
    checklist.forEach((c) => {
      if (String(c.subject_code || '').toUpperCase() === sub && c.status !== 'revised') {
        push(c.chapter_code || c.title, c.title);
      }
    });
  }
  return out;
}

export const CHECKLIST_STATUS_META = {
  not_started: { label: 'Not started', badge: 'badge-neutral', next: 'in_progress' },
  in_progress: { label: 'In progress', badge: 'badge-info', next: 'completed' },
  completed: { label: 'Completed', badge: 'badge-success', next: 'revised' },
  revised: { label: 'Revised', badge: 'badge-warning', next: 'not_started' },
};

export const REVISION_STAGE_LABELS = {
  1: 'R1',
  2: 'R2',
  3: 'R3',
  4: 'R4',
};

const MONTHS_FULL = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
];

const MONTHS_SHORT = [
  'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
  'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec',
];

const WEEKDAYS_FULL = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

export function ordinalSuffix(n) {
  const num = Number(n);
  const mod100 = num % 100;
  if (mod100 >= 11 && mod100 <= 13) return 'th';
  const mod10 = num % 10;
  if (mod10 === 1) return 'st';
  if (mod10 === 2) return 'nd';
  if (mod10 === 3) return 'rd';
  return 'th';
}

/** Format YYYY-MM-DD -> "3rd May, 2027" (canonical Study Room format). */
export function fmtDateOrdinal(iso, includeYear = true) {
  if (!iso) return '—';
  const parts = String(iso).slice(0, 10).split('-');
  if (parts.length !== 3) return String(iso);
  const y = parts[0];
  const mIdx = Number(parts[1]) - 1;
  const d = Number(parts[2]);
  if (!MONTHS_FULL[mIdx] || Number.isNaN(d)) return String(iso);
  const core = `${d}${ordinalSuffix(d)} ${MONTHS_FULL[mIdx]}`;
  return includeYear ? `${core}, ${y}` : core;
}

/** Compact ordinal format for tight columns -> "3rd May, 2027" / "15th Jan, 2027". */
export function fmtDateOrdinalShort(iso, includeYear = true) {
  if (!iso) return '—';
  const parts = String(iso).slice(0, 10).split('-');
  if (parts.length !== 3) return String(iso);
  const y = parts[0];
  const mIdx = Number(parts[1]) - 1;
  const d = Number(parts[2]);
  if (!MONTHS_SHORT[mIdx] || Number.isNaN(d)) return String(iso);
  const core = `${d}${ordinalSuffix(d)} ${MONTHS_SHORT[mIdx]}`;
  return includeYear ? `${core}, ${y}` : core;
}

export function fmtDateWithDayOrdinal(dt) {
  const d = dt instanceof Date ? dt : new Date(dt);
  if (Number.isNaN(d.getTime())) return '';
  return `${WEEKDAYS_FULL[d.getDay()]}, ${d.getDate()}${ordinalSuffix(d.getDate())} ${MONTHS_FULL[d.getMonth()]}, ${d.getFullYear()}`;
}

export function fmtClock(dt, format = '12h') {
  const d = dt instanceof Date ? dt : new Date(dt);
  const hh = d.getHours();
  const mm = pad2(d.getMinutes());
  const ss = pad2(d.getSeconds());
  if (format === '24h') return `${pad2(hh)}:${mm}:${ss}`;
  const ampm = hh >= 12 ? 'PM' : 'AM';
  const h12 = hh % 12 || 12;
  return `${h12}:${mm}:${ss} ${ampm}`;
}

export function fmtTimePref(hhmm, format = '12h') {
  if (!hhmm || !/^\d{2}:\d{2}$/.test(hhmm)) return hhmm || '';
  if (format === '24h') return hhmm;
  const [hStr, mStr] = hhmm.split(':');
  const h = Number(hStr);
  const ampm = h >= 12 ? 'PM' : 'AM';
  return `${h % 12 || 12}:${mStr} ${ampm}`;
}

export function todayISO() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export function fmtNumIN(n) {
  try {
    return Number(n || 0).toLocaleString('en-IN');
  } catch (e) {
    return String(n || 0);
  }
}

export function fmtMinutes(mins) {
  const m = Math.max(0, Math.round(Number(mins || 0)));
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  const rem = m % 60;
  return rem ? `${h}h ${rem}m` : `${h}h`;
}

export function pad2(n) {
  return String(Math.max(0, Math.floor(n))).padStart(2, '0');
}
