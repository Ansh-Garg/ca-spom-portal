// Modular persistence, Undo/Redo history, smart quick-add parser,
// multi-profile metadata, and JSON/CSV/Markdown import/export layer.
// Storage order: IndexedDB (primary) -> localStorage fallback (always safe).

export const STORAGE_SCHEMA_VERSION = 2;
const IDB_NAME = 'prepledger_sr_idb_v2';
const IDB_STORE = 'kv';
const LS_META_KEY = 'pl_sr_meta_v2';
const LS_PROFILES_KEY = 'pl_sr_profiles_v2';
const LS_SNAPSHOT_PREFIX = 'pl_sr_snap_v2_';

function activeUid() {
  try {
    return window.app?.userProfile?.user_id || window.app?.getUserId?.() || 'anon';
  } catch (e) {
    return 'anon';
  }
}

// ---------- IndexedDB Wrapper with Graceful Fallback ----------
let _idbPromise = null;

function openIdb() {
  if (_idbPromise) return _idbPromise;
  _idbPromise = new Promise((resolve) => {
    try {
      if (typeof indexedDB === 'undefined') return resolve(null);
      const req = indexedDB.open(IDB_NAME, 1);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(IDB_STORE)) {
          db.createObjectStore(IDB_STORE);
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => resolve(null);
      req.onblocked = () => resolve(null);
    } catch (e) {
      resolve(null);
    }
  });
  return _idbPromise;
}

export async function idbGet(key) {
  const db = await openIdb();
  if (db) {
    const val = await new Promise((resolve) => {
      try {
        const tx = db.transaction(IDB_STORE, 'readonly');
        const rq = tx.objectStore(IDB_STORE).get(key);
        rq.onsuccess = () => resolve(rq.result ?? null);
        rq.onerror = () => resolve(null);
      } catch (e) {
        resolve(null);
      }
    });
    if (val !== null) return val;
  }
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : null;
  } catch (e) {
    // Corrupted JSON recovery
    try { localStorage.removeItem(key); } catch (err) {}
    return null;
  }
}

export async function idbSet(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch (e) {
    // Quota or private mode; IndexedDB may still succeed
  }
  const db = await openIdb();
  if (!db) return;
  await new Promise((resolve) => {
    try {
      const tx = db.transaction(IDB_STORE, 'readwrite');
      tx.objectStore(IDB_STORE).put(value, key);
      tx.oncomplete = () => resolve();
      tx.onerror = () => resolve();
    } catch (e) {
      resolve();
    }
  });
}

// ---------- Local Study Workspace Meta (Schema v2) ----------
export const DEFAULT_META = () => ({
  schema_version: STORAGE_SCHEMA_VERSION,
  active_profile_id: 'ca_final_may_2027',
  exam_config: {
    title: 'CA FINAL | MAY 2027',
    unit: 'days', // days | weeks | hours
    auto_sync_milestones: false,
  },
  milestone_order: [],
  milestone_colors: {},
  chapter_meta: {}, // { [key]: { target_hours, logged_hours, status, priority: 'A'|'B'|'C', pyq_done } }
  custom_chapters: {}, // { [subject_code]: [{ code, name }] }
  session_queue: [], // [{ id, subject_code, chapter, duration_min, label }]
  scratchpad_notes: [], // [{ id, text, subject_code, chapter, created_at }]
  pinned_quotes: [], // [quoteText]
  custom_quotes: [], // [{ text, author, tag }]
  timer_prefs: {
    auto_start_next: false,
    tick_enabled: false,
    end_chime_enabled: true,
    wake_lock_enabled: false,
    notify_enabled: false,
  },
  ui_prefs: {
    selected_quote_tag: 'All',
  },
});

export function sanitizeMeta(raw) {
  const base = DEFAULT_META();
  if (!raw || typeof raw !== 'object') return base;
  return {
    schema_version: STORAGE_SCHEMA_VERSION,
    active_profile_id: typeof raw.active_profile_id === 'string' ? raw.active_profile_id : base.active_profile_id,
    exam_config: {
      ...base.exam_config,
      ...(raw.exam_config && typeof raw.exam_config === 'object' ? raw.exam_config : {}),
    },
    milestone_order: Array.isArray(raw.milestone_order) ? raw.milestone_order : [],
    milestone_colors: raw.milestone_colors && typeof raw.milestone_colors === 'object' ? raw.milestone_colors : {},
    chapter_meta: raw.chapter_meta && typeof raw.chapter_meta === 'object' ? raw.chapter_meta : {},
    custom_chapters: raw.custom_chapters && typeof raw.custom_chapters === 'object' ? raw.custom_chapters : {},
    session_queue: Array.isArray(raw.session_queue) ? raw.session_queue.slice(0, 30) : [],
    scratchpad_notes: Array.isArray(raw.scratchpad_notes) ? raw.scratchpad_notes.slice(0, 200) : [],
    pinned_quotes: Array.isArray(raw.pinned_quotes) ? raw.pinned_quotes : [],
    custom_quotes: Array.isArray(raw.custom_quotes) ? raw.custom_quotes.slice(0, 100) : [],
    timer_prefs: {
      ...base.timer_prefs,
      ...(raw.timer_prefs && typeof raw.timer_prefs === 'object' ? raw.timer_prefs : {}),
    },
    ui_prefs: {
      ...base.ui_prefs,
      ...(raw.ui_prefs && typeof raw.ui_prefs === 'object' ? raw.ui_prefs : {}),
    },
  };
}

export function loadMetaSync() {
  try {
    const key = `${LS_META_KEY}_${activeUid()}`;
    const raw = localStorage.getItem(key);
    if (!raw) return DEFAULT_META();
    return sanitizeMeta(JSON.parse(raw));
  } catch (e) {
    return DEFAULT_META();
  }
}

let _saveMetaTimer = null;
export function saveMetaDebounced(meta) {
  const uid = activeUid();
  const key = `${LS_META_KEY}_${uid}`;
  const clean = sanitizeMeta(meta);
  clearTimeout(_saveMetaTimer);
  _saveMetaTimer = setTimeout(() => {
    idbSet(key, clean).catch(() => {});
  }, 180);
  // Mirror lightweight sync copy immediately so refresh never drops recent edits
  try { localStorage.setItem(key, JSON.stringify(clean)); } catch (e) {}
}

export function chapterMetaKey(subjectCode, chapterName) {
  return `${String(subjectCode || '').toUpperCase()}::${String(chapterName || '').trim().toLowerCase()}`;
}

// ---------- Multi-Profile / Exam-Cycle Presets ----------
export const DEFAULT_PROFILES = [
  { id: 'ca_final_may_2027', name: 'CA Final · May 2027', attempt: 'May 2027', group: 'both' },
];

export function loadProfiles() {
  try {
    const raw = localStorage.getItem(`${LS_PROFILES_KEY}_${activeUid()}`);
    if (!raw) return DEFAULT_PROFILES;
    const list = JSON.parse(raw);
    return Array.isArray(list) && list.length ? list : DEFAULT_PROFILES;
  } catch (e) {
    return DEFAULT_PROFILES;
  }
}

export function saveProfiles(list) {
  const clean = Array.isArray(list) && list.length ? list : DEFAULT_PROFILES;
  idbSet(`${LS_PROFILES_KEY}_${activeUid()}`, clean).catch(() => {});
}

// ---------- Undo / Redo History Stack ----------
export class HistoryStack {
  constructor(limit = 40) {
    this.limit = limit;
    this.past = [];
    this.future = [];
  }

  push(entry) {
    this.past.push(entry);
    if (this.past.length > this.limit) this.past.shift();
    this.future = [];
  }

  canUndo() {
    return this.past.length > 0;
  }

  canRedo() {
    return this.future.length > 0;
  }

  popUndo() {
    if (!this.past.length) return null;
    const entry = this.past.pop();
    this.future.push(entry);
    return entry;
  }

  popRedo() {
    if (!this.future.length) return null;
    const entry = this.future.pop();
    this.past.push(entry);
    return entry;
  }
}

// ---------- Smart Quick-Add Event Parser ----------
// Examples: "P1 FR 45m 8pm", "Revision Audit 90m 7:30am", "Focus DT 1h 14:00"
const SUBJ_ALIASES = [
  { code: 'FR', re: /\b(?:p1\s*)?fr\b|\bfinancial\s+reporting\b/i },
  { code: 'AFM', re: /\b(?:p2\s*)?afm\b|\bsfm\b/i },
  { code: 'AUDIT', re: /\b(?:p3\s*)?audit(?:ing)?\b/i },
  { code: 'DT', re: /\b(?:p4\s*)?dt\b|\bdirect\s+tax\b/i },
  { code: 'IDT', re: /\b(?:p5\s*)?idt\b|\bgst\b|\bindirect\s+tax\b/i },
  { code: 'IBS', re: /\b(?:p6\s*)?ibs\b/i },
  { code: 'LAW_SPOM', re: /\bspom\s*a\b|\blaw\b/i },
  { code: 'SCPM_SPOM', re: /\bspom\s*b\b|\bscpm\b/i },
];

export function parseQuickEvent(input, fallbackSubject = 'FR', fallbackDate = '') {
  let text = String(input || '').trim();
  if (!text) return null;

  let category = 'study';
  if (/\brevision|rev\b/i.test(text)) category = 'revision';
  else if (/\bfocus|pomo\b/i.test(text)) category = 'focus';
  else if (/\bexam|mock|test\b/i.test(text)) category = 'exam';

  let subject_code = fallbackSubject || 'GENERAL';
  for (const a of SUBJ_ALIASES) {
    if (a.re.test(text)) {
      subject_code = a.code;
      break;
    }
  }

  // Duration: 45m, 90min, 1.5h, 2h
  let duration_minutes = 60;
  const durH = text.match(/\b(\d+(?:\.\d+)?)\s*(?:h|hr|hrs|hour|hours)\b/i);
  const durM = text.match(/\b(\d{1,3})\s*(?:m|min|mins|minute|minutes)\b/i);
  if (durH) duration_minutes = Math.max(15, Math.min(720, Math.round(parseFloat(durH[1]) * 60)));
  else if (durM) duration_minutes = Math.max(15, Math.min(720, parseInt(durM[1], 10)));

  // Start time: 8pm, 7:30am, 14:00, 19:30
  let start_time = '';
  const t12 = text.match(/\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b/i);
  const t24 = !t12 ? text.match(/\b([01]?\d|2[0-3]):([0-5]\d)\b/) : null;
  if (t12) {
    let h = parseInt(t12[1], 10) % 12;
    if (t12[3].toLowerCase() === 'pm') h += 12;
    const m = t12[2] ? parseInt(t12[2], 10) : 0;
    start_time = `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
  } else if (t24) {
    start_time = `${String(parseInt(t24[1], 10)).padStart(2, '0')}:${t24[2]}`;
  }

  let end_time = '';
  if (start_time) {
    const [hh, mm] = start_time.split(':').map(Number);
    const endTotal = Math.min(23 * 60 + 55, hh * 60 + mm + duration_minutes);
    end_time = `${String(Math.floor(endTotal / 60)).padStart(2, '0')}:${String(endTotal % 60).padStart(2, '0')}`;
  }

  const title = text.replace(/\s+/g, ' ').trim();
  return {
    title,
    category,
    subject_code,
    event_date: fallbackDate,
    start_time,
    end_time,
    duration_minutes,
    status: 'scheduled',
  };
}

// ---------- Export / Import Helpers (JSON / CSV / Markdown) ----------
export function downloadBlob(filename, content, mime = 'application/json') {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function exportWorkspaceJSON(snapshot, meta) {
  const payload = {
    app: 'PrepLedger Study Room',
    schema_version: STORAGE_SCHEMA_VERSION,
    exported_at: new Date().toISOString(),
    meta: sanitizeMeta(meta),
    snapshot: snapshot || {},
  };
  const dateTag = new Date().toISOString().slice(0, 10);
  downloadBlob(`prepledger-study-backup-${dateTag}.json`, JSON.stringify(payload, null, 2), 'application/json');
}

export function parseImportedJSON(rawText) {
  const parsed = JSON.parse(rawText);
  if (!parsed || typeof parsed !== 'object') throw new Error('Invalid JSON backup file.');
  if (parsed.meta && typeof parsed.meta === 'object') {
    return { meta: sanitizeMeta(parsed.meta), snapshot: parsed.snapshot || null };
  }
  return { meta: sanitizeMeta(parsed), snapshot: null };
}

function csvEsc(v) {
  const s = String(v ?? '');
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

export function exportSessionsCSV(sessions = []) {
  const header = ['Date', 'Subject', 'Mode', 'Duration (min)', 'Notes'].join(',');
  const rows = sessions.map((s) => [
    s.session_date || '',
    s.subject_code || '',
    s.mode || 'focus',
    s.duration_minutes || 0,
    s.notes || '',
  ].map(csvEsc).join(','));
  const dateTag = new Date().toISOString().slice(0, 10);
  downloadBlob(`prepledger-sessions-${dateTag}.csv`, [header, ...rows].join('\n'), 'text/csv;charset=utf-8');
}

export function exportSessionsMarkdown(sessions = [], targets = []) {
  const lines = [
    '# PrepLedger Study Ledger',
    '',
    `Exported: ${new Date().toISOString().slice(0, 10)}`,
    '',
    '## Focus Sessions',
    '| Date | Subject | Mode | Minutes |',
    '| --- | --- | --- | ---: |',
    ...sessions.map((s) => `| ${s.session_date || ''} | ${s.subject_code || ''} | ${s.mode || 'focus'} | ${s.duration_minutes || 0} |`),
    '',
    '## Study Targets',
    ...targets.map((t) => `- [${t.status === 'completed' ? 'x' : ' '}] **${t.title}** (${t.subject_code || 'GENERAL'} · ${t.target_date || ''})`),
  ];
  const dateTag = new Date().toISOString().slice(0, 10);
  downloadBlob(`prepledger-study-ledger-${dateTag}.md`, lines.join('\n'), 'text/markdown;charset=utf-8');
}

export function exportSyllabusCSV(rows = []) {
  const header = ['Subject', 'Chapter', 'Target Hours', 'Logged Hours', 'Status', 'Priority', 'PYQ/TYK Done'].join(',');
  const body = rows.map((r) => [
    r.subject_code,
    r.name,
    r.target_hours ?? 0,
    r.logged_hours ?? 0,
    r.status || 'Not Started',
    r.priority || 'B',
    r.pyq_done ? 'Yes' : 'No',
  ].map(csvEsc).join(','));
  const dateTag = new Date().toISOString().slice(0, 10);
  downloadBlob(`prepledger-syllabus-${dateTag}.csv`, [header, ...body].join('\n'), 'text/csv;charset=utf-8');
}

export function parseSyllabusCSV(text) {
  const lines = String(text || '').split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  if (lines.length < 2) return [];
  const out = [];
  for (let i = 1; i < lines.length; i += 1) {
    const parts = lines[i].split(/,(?=(?:[^"]*"[^"]*")*[^"]*$)/).map((p) => p.replace(/^"|"$/g, '').replace(/""/g, '"').trim());
    if (parts.length < 2 || !parts[1]) continue;
    out.push({
      subject_code: (parts[0] || 'FR').toUpperCase(),
      name: parts[1],
      target_hours: Math.max(0, Number(parts[2]) || 0),
      logged_hours: Math.max(0, Number(parts[3]) || 0),
      status: parts[4] || 'Not Started',
      priority: ['A', 'B', 'C'].includes((parts[5] || '').toUpperCase()) ? parts[5].toUpperCase() : 'B',
      pyq_done: /^y(es)?|true|1$/i.test(parts[6] || ''),
    });
  }
  return out;
}

export function cacheSnapshotIdb(data) {
  idbSet(`${LS_SNAPSHOT_PREFIX}${activeUid()}`, { _ts: Date.now(), data }).catch(() => {});
}
