export const SUBJECT_OPTIONS = [
  { code: 'FR', label: 'P1 · FR' },
  { code: 'AFM', label: 'P2 · AFM' },
  { code: 'AUDIT', label: 'P3 · Audit' },
  { code: 'DT', label: 'P4 · DT' },
  { code: 'IDT', label: 'P5 · IDT' },
  { code: 'IBS', label: 'P6 · IBS' },
  { code: 'LAW_SPOM', label: 'SPOM A · Law' },
  { code: 'SCPM_SPOM', label: 'SPOM B · SCPM' },
  { code: 'GENERAL', label: 'General' },
];

export const SUBJECT_LABEL_MAP = SUBJECT_OPTIONS.reduce((acc, s) => {
  acc[s.code] = s.label;
  return acc;
}, {});

export const CHECKLIST_STATUS_META = {
  not_started: { label: 'Not started', badge: 'badge-neutral', next: 'in_progress' },
  in_progress: { label: 'In progress', badge: 'badge-info', next: 'completed' },
  completed: { label: 'Completed', badge: 'badge-success', next: 'revised' },
  revised: { label: 'Revised', badge: 'badge-warning', next: 'not_started' },
};

export const REVISION_STAGE_LABELS = {
  1: 'R1 · First Revision',
  2: 'R2 · 3-Day Recall',
  3: 'R3 · 7-Day Recall',
  4: 'R4 · Final Review',
};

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

export function fmtDateIN(iso) {
  if (!iso) return '—';
  const parts = String(iso).slice(0, 10).split('-');
  if (parts.length !== 3) return iso;
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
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
