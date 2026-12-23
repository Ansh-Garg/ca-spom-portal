import React, { useState, useEffect, useCallback, useRef, useMemo } from 'react';
import { createPortal } from 'react-dom';
import { studyRoomApi, loadCachedSnapshot } from './api.js';
import { playChime, sendBrowserNotification } from './audio.js';
import { todayISO, SUBJECT_LABEL_MAP, fmtDateOrdinal, getActiveSubjectOptions } from './utils.js';
import {
  HistoryStack,
  cacheSnapshotIdb,
  downloadBlob,
  exportSessionsCSV,
  exportSessionsMarkdown,
  exportWorkspaceJSON,
  loadMetaSync,
  saveMetaDebounced,
} from './storage.js';
import { buildICalendar, buildMarkdownDailyLog, buildPivotCSV } from '../utils/exporters.js';
import { findOverlaps } from '../features/time-placement.js';
import { announceAriaLive } from '../ui/rail-drawers.js';
import { estimateStorageQuota } from '../storage/idb-adapter.js';
import { SyncQueue } from '../storage/sync-queue.js';
import { ReactiveStore } from '../state/store.js';
import { keyboardReorderIndex } from '../interactions/drag-resize.js';
import { computeCountdownUnits } from '../features/countdown-milestones.js';
import { splitLectureIntoBlocks } from '../features/syllabus-engine.js';
import { isSilentHour } from '../features/focus-timer.js';
import { filterQuotes } from '../features/quotes-scratchpad.js';
import { expandRecurringDates } from '../features/calendar-views.js';
import { computeVariance } from '../features/tasks-events.js';
import { estimateDailyPace } from '../features/analytics-pace.js';
import LeftZone from './components/LeftZone.jsx';
import CentreZone from './components/CentreZone.jsx';
import AdvancedCalendar from './components/AdvancedCalendar.jsx';
import TargetsPanel from './components/TargetsPanel.jsx';
import SubjectsChecklist from './components/SubjectsChecklist.jsx';
import RevisionPlanner from './components/RevisionPlanner.jsx';
import AnalyticsPanel from './components/AnalyticsPanel.jsx';
import SettingsDrawer from './components/SettingsDrawer.jsx';
import CommandPalette from './components/CommandPalette.jsx';
import ScratchpadDrawer from './components/ScratchpadDrawer.jsx';
import {
  IconBarChart,
  IconBell,
  IconBook,
  IconCalendar,
  IconCheckSquare,
  IconClose,
  IconCommand,
  IconFileCheck,
  IconKeyboard,
  IconLayers,
  IconLayout,
  IconNote,
  IconRefresh,
  IconSettings,
  IconTarget,
} from './icons.jsx';

const RAIL_ITEMS = [
  { id: 'overview', label: 'Overview', icon: IconLayout },
  { id: 'calendar', label: 'Calendar', icon: IconCalendar },
  { id: 'targets', label: 'Targets', icon: IconTarget },
  { id: 'syllabus', label: 'Syllabus', icon: IconLayers },
  { id: 'revisions', label: 'Revision', icon: IconRefresh },
  { id: 'analytics', label: 'Analytics', icon: IconBarChart },
  { id: 'notes', label: 'Scratchpad', icon: IconNote },
  { id: 'settings', label: 'Settings', icon: IconSettings },
];

const DRAWER_TITLES = {
  calendar: 'Calendar',
  targets: 'Study Targets',
  syllabus: 'Syllabus & Ledger',
  revisions: 'Revision Planner',
  analytics: 'Focus Analytics',
  notes: 'Quick Scratchpad',
  settings: 'Settings & Backup',
};

const SHORTCUTS_LIST = [
  ['Ctrl / Cmd + K', 'Open Command Palette'],
  ['Space', 'Start / Pause timer'],
  ['R', 'Reset timer'],
  ['C', 'Complete & log session'],
  ['1 / 2 / 3', 'Focus / Short / Long break'],
  ['← / →', 'Previous / Next calendar period'],
  ['Ctrl / Cmd + Z', 'Undo last edit'],
  ['Ctrl / Cmd + Shift + Z', 'Redo'],
  ['?', 'Toggle this shortcuts sheet'],
  ['Esc', 'Close drawer or modal'],
];

export function StudyRoomAlarmWatcher() {
  const [activeAlarm, setActiveAlarm] = useState(null);
  const firedLocalRef = useRef(new Set());

  useEffect(() => {
    const check = () => {
      if (!window.app?.isAuthenticated) return;
      const snap = loadCachedSnapshot();
      const reminders = snap?.reminders || [];
      if (!reminders.length) return;
      const now = new Date();
      const hhmm = `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
      const todayStr = todayISO();
      const dow = now.getDay();

      reminders.forEach((r) => {
        if (!r.is_enabled) return;
        const key = `${r.id}-${todayStr}-${hhmm}`;
        if (firedLocalRef.current.has(key)) return;
        if (r.remind_time !== hhmm) return;
        if (r.last_fired_date === todayStr) return;
        if (r.repeat_mode === 'weekdays' && (dow === 0 || dow === 6)) return;
        if (r.repeat_mode === 'once' && r.specific_date && r.specific_date !== todayStr) return;

        firedLocalRef.current.add(key);
        playChime('alarm');
        sendBrowserNotification('Study Reminder', `${r.label} (${SUBJECT_LABEL_MAP[r.subject_code] || r.subject_code})`);
        studyRoomApi.markReminderFired(r.id).catch(() => {});

        if (document.body.classList.contains('exam-locked')) {
          window.app?.showToast?.(`Reminder: ${r.label}`, 'info');
        } else {
          setActiveAlarm(r);
        }
      });
    };

    const id = setInterval(check, 20000);
    check();
    return () => clearInterval(id);
  }, []);

  if (!activeAlarm) return null;

  const handleSnooze = () => {
    const rem = activeAlarm;
    setActiveAlarm(null);
    setTimeout(() => {
      playChime('alarm');
      sendBrowserNotification('Snoozed Reminder', rem.label);
      setActiveAlarm(rem);
    }, 5 * 60 * 1000);
  };

  return (
    <div className="sr-alarm-toast card" role="alertdialog" aria-label="Study Reminder">
      <div className="sr-alarm-toast-head">
        <IconBell style={{ width: 16, height: 16 }} />
        <strong>{activeAlarm.label}</strong>
      </div>
      <div className="sr-muted" style={{ fontSize: 12, margin: '4px 0 10px' }}>
        {SUBJECT_LABEL_MAP[activeAlarm.subject_code] || activeAlarm.subject_code}
      </div>
      <div style={{ display: 'flex', gap: 8 }}>
        <button type="button" className="btn btn-primary btn-sm" onClick={() => { setActiveAlarm(null); window.app?.showTab?.('study-room'); }}>
          Open
        </button>
        <button type="button" className="btn btn-secondary btn-sm" onClick={handleSnooze}>
          Snooze 5m
        </button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => setActiveAlarm(null)}>
          Dismiss
        </button>
      </div>
    </div>
  );
}

export default function StudyRoom() {
  const [data, setData] = useState(() => loadCachedSnapshot());
  const [meta, setMeta] = useState(() => loadMetaSync());
  const [loading, setLoading] = useState(() => !loadCachedSnapshot());
  const [error, setError] = useState('');
  const [syncState, setSyncState] = useState('idle'); // idle | syncing | synced | error
  const [activeTool, setActiveTool] = useState('overview');
  const [cmdOpen, setCmdOpen] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [undoToast, setUndoToast] = useState(null); // { label }
  const [editingMs, setEditingMs] = useState(null);
  const [msTitle, setMsTitle] = useState('');
  const [msDate, setMsDate] = useState('');
  const [msNotes, setMsNotes] = useState('');
  const [msColor, setMsColor] = useState('default');
  const [msDone, setMsDone] = useState(false);
  const [msSaving, setMsSaving] = useState(false);
  const syncedTimerRef = useRef(null);
  const undoTimerRef = useRef(null);
  const historyRef = useRef(new HistoryStack(40));
  const timerApiRef = useRef(null);
  const calendarApiRef = useRef(null);
  const dataRef = useRef(data);
  const metaRef = useRef(meta);
  const baseSnapshotRef = useRef(data);
  const pendingOpsRef = useRef([]);
  const opSeqRef = useRef(0);
  const inFlightRef = useRef(0);
  useEffect(() => { dataRef.current = data; }, [data]);
  useEffect(() => { metaRef.current = meta; }, [meta]);

  const showUndoToast = useCallback((label) => {
    setUndoToast({ label });
    clearTimeout(undoTimerRef.current);
    undoTimerRef.current = setTimeout(() => setUndoToast(null), 4200);
  }, []);

  const updateMeta = useCallback((updater, opts = {}) => {
    const prev = metaRef.current;
    const next = typeof updater === 'function' ? updater(prev) : updater;
    if (!next || next === prev) return;
    if (!opts.skipHistory) {
      historyRef.current.push({ kind: 'meta', prev, next, label: opts.label || 'workspace edit' });
      if (opts.label) showUndoToast(opts.label);
    }
    metaRef.current = next;
    setMeta(next);
    saveMetaDebounced(next);
  }, [showUndoToast]);

  const handleUndo = useCallback(() => {
    const entry = historyRef.current.popUndo();
    if (!entry) return;
    if (entry.kind === 'meta') {
      metaRef.current = entry.prev;
      setMeta(entry.prev);
      saveMetaDebounced(entry.prev);
      window.app?.showToast?.(`Undid: ${entry.label}`, 'info');
    }
  }, []);

  const handleRedo = useCallback(() => {
    const entry = historyRef.current.popRedo();
    if (!entry) return;
    if (entry.kind === 'meta') {
      metaRef.current = entry.next;
      setMeta(entry.next);
      saveMetaDebounced(entry.next);
      window.app?.showToast?.(`Redid: ${entry.label}`, 'info');
    }
  }, []);

  const recomputeFromBase = useCallback((baseSnap) => {
    let next = baseSnap;
    pendingOpsRef.current.forEach((op) => {
      if (op.optimisticFn && next) {
        next = op.optimisticFn(next);
      }
    });
    return next;
  }, []);

  const markSynced = useCallback(() => {
    setSyncState('synced');
    clearTimeout(syncedTimerRef.current);
    syncedTimerRef.current = setTimeout(() => setSyncState('idle'), 2800);
  }, []);

  const refresh = useCallback(async (isInitial = false) => {
    if (isInitial && !dataRef.current) setLoading(true);
    setError('');
    setSyncState('syncing');
    try {
      const snap = await studyRoomApi.fetchSnapshot();
      cacheSnapshotIdb(snap);
      baseSnapshotRef.current = snap;
      setData(pendingOpsRef.current.length ? recomputeFromBase(snap) : snap);
      if (inFlightRef.current === 0) markSynced();
    } catch (err) {
      setSyncState('error');
      setError(err.message || 'Server sync failed.');
    } finally {
      setLoading(false);
    }
  }, [markSynced, recomputeFromBase]);

  useEffect(() => {
    refresh(true);
    const onOnline = () => {
      if (inFlightRef.current === 0) refresh(false);
    };
    window.addEventListener('online', onOnline);
    return () => {
      window.removeEventListener('online', onOnline);
      clearTimeout(syncedTimerRef.current);
    };
  }, [refresh]);

  const act = useCallback(async (fn, successMsg = null, optimisticFn = null) => {
    const opId = (opSeqRef.current += 1);
    inFlightRef.current += 1;
    if (optimisticFn && dataRef.current) {
      pendingOpsRef.current.push({ id: opId, optimisticFn });
      setData((cur) => (cur ? optimisticFn(cur) : cur));
    }
    setSyncState('syncing');
    try {
      const res = await fn();
      pendingOpsRef.current = pendingOpsRef.current.filter((op) => op.id !== opId);
      const serverSnap = res && res.snapshot ? res.snapshot : await studyRoomApi.fetchSnapshot();
      baseSnapshotRef.current = serverSnap;
      setData(pendingOpsRef.current.length ? recomputeFromBase(serverSnap) : serverSnap);
      inFlightRef.current = Math.max(0, inFlightRef.current - 1);
      if (inFlightRef.current === 0) markSynced();
      if (successMsg) window.app?.showToast?.(successMsg, 'success');
      return res;
    } catch (err) {
      pendingOpsRef.current = pendingOpsRef.current.filter((op) => op.id !== opId);
      inFlightRef.current = Math.max(0, inFlightRef.current - 1);
      if (optimisticFn && baseSnapshotRef.current) {
        setData(recomputeFromBase(baseSnapshotRef.current));
      }
      setSyncState('error');
      const msg = (typeof navigator !== 'undefined' && navigator.onLine === false)
        ? 'Offline — change not saved. Will resync when online.'
        : (err.message || 'Sync failed. Please retry.');
      window.app?.showToast?.(msg, 'error');
      throw err;
    }
  }, [markSynced, recomputeFromBase]);

  useEffect(() => {
    const isTypingTarget = (el) => {
      if (!el) return false;
      const tag = (el.tagName || '').toLowerCase();
      return tag === 'input' || tag === 'textarea' || tag === 'select' || el.isContentEditable;
    };

    const onKey = (e) => {
      const mod = e.ctrlKey || e.metaKey;
      // Command Palette always accessible (suppress legacy global portal palette when inside Study Room)
      if (mod && e.key.toLowerCase() === 'k') {
        if (!document.body.classList.contains('sr-workspace-active')) return;
        e.preventDefault();
        e.stopPropagation();
        if (typeof e.stopImmediatePropagation === 'function') e.stopImmediatePropagation();
        setCmdOpen((v) => !v);
        return;
      }
      // Undo / Redo (ignore global keys when not in Study Room)
      if (!document.body.classList.contains('sr-workspace-active')) return;
      if (mod && e.key.toLowerCase() === 'z' && !isTypingTarget(e.target)) {
        e.preventDefault();
        if (e.shiftKey) handleRedo();
        else handleUndo();
        return;
      }
      if (e.key === 'Escape') {
        if (!document.body.classList.contains('sr-workspace-active')) return;
        if (cmdOpen) setCmdOpen(false);
        else if (shortcutsOpen) setShortcutsOpen(false);
        else if (editingMs) setEditingMs(null);
        else if (activeTool !== 'overview') setActiveTool('overview');
        return;
      }
      if (isTypingTarget(e.target) || cmdOpen || shortcutsOpen || editingMs) return;

      if (e.key === '?') {
        e.preventDefault();
        e.stopPropagation();
        if (typeof e.stopImmediatePropagation === 'function') e.stopImmediatePropagation();
        setShortcutsOpen((v) => !v);
      } else if (e.code === 'Space') {
        e.preventDefault();
        timerApiRef.current?.startPause?.();
      } else if (e.key.toLowerCase() === 'r' && !mod) {
        e.preventDefault();
        timerApiRef.current?.reset?.();
      } else if (e.key.toLowerCase() === 'c' && !mod) {
        e.preventDefault();
        timerApiRef.current?.complete?.();
      } else if (e.key === '1') {
        timerApiRef.current?.setMode?.('focus');
      } else if (e.key === '2') {
        timerApiRef.current?.setMode?.('short_break');
      } else if (e.key === '3') {
        timerApiRef.current?.setMode?.('long_break');
      } else if (e.key === 'ArrowLeft') {
        calendarApiRef.current?.navigate?.(-1);
      } else if (e.key === 'ArrowRight') {
        calendarApiRef.current?.navigate?.(1);
      }
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [editingMs, activeTool, cmdOpen, shortcutsOpen, handleUndo, handleRedo]);

  const openMilestoneEditor = useCallback((m) => {
    setEditingMs(m);
    setMsTitle(m.title || '');
    setMsDate(m.target_date || '');
    setMsNotes(m.notes || '');
    setMsColor(metaRef.current?.milestone_colors?.[m.id] || 'default');
    setMsDone(Boolean(m.completed));
  }, []);

  const handleJumpToDate = useCallback((iso) => {
    calendarApiRef.current?.jumpToDate?.(iso);
  }, []);

  const handleNotify = useCallback((msg, type = 'info') => {
    window.app?.showToast?.(msg, type);
  }, []);

  const openSettingsDrawer = useCallback(() => setActiveTool('settings'), []);

  const handleRunNextAction = useCallback((action) => {
    if (!action) return;
    if (action.action_tab === 'revisions') {
      setActiveTool('revisions');
    } else if (action.action_tab === 'mistakes') {
      window.app?.showTab?.('mistakes');
    } else {
      window.app?.showTab?.('practice');
    }
  }, []);

  const handlers = useMemo(() => ({
    onSaveSettings: (patch) => act(
      () => studyRoomApi.saveSettings(patch),
      null,
      // Optimistically reflect pure UI toggles instantly (beep, clock, calendar view, quote)
      Object.keys(patch || {}).every((k) => ['start_beep_enabled', 'complete_chime_enabled', 'clock_format', 'calendar_view', 'quote_index'].includes(k))
        ? (cur) => ({ ...cur, settings: { ...(cur.settings || {}), ...patch } })
        : null,
    ),
    onToggleMilestone: (id) => act(
      () => studyRoomApi.toggleMilestone(id),
      null,
      (cur) => {
        const ms = cur.mission?.milestones || [];
        let seenCurrent = false;
        const nextMs = ms.map((m) => {
          const completed = m.id === id ? !m.completed : m.completed;
          const is_current = !completed && !seenCurrent;
          if (is_current) seenCurrent = true;
          const state = completed ? 'completed' : (m.days_left !== null && m.days_left < 0 ? 'overdue' : (is_current ? 'current' : 'upcoming'));
          return { ...m, completed, is_current, state };
        });
        const completed_count = nextMs.filter((m) => m.completed).length;
        return { ...cur, mission: { ...(cur.mission || {}), milestones: nextMs, completed_count } };
      },
    ),
    onResetMilestones: () => act(() => studyRoomApi.resetMilestones(), 'Milestones reset'),
    onLogSession: (payload) => act(() => studyRoomApi.logSession(payload)),
    onSaveTarget: (payload) => act(() => studyRoomApi.upsertTarget(payload)),
    onToggleTarget: (id) => act(
      () => studyRoomApi.toggleTarget(id),
      null,
      (cur) => ({
        ...cur,
        targets: (cur.targets || []).map((t) => (
          t.id === id ? { ...t, status: t.status === 'completed' ? 'pending' : 'completed' } : t
        )),
      }),
    ),
    onDeleteTarget: (id) => act(
      () => studyRoomApi.deleteTarget(id),
      null,
      (cur) => ({ ...cur, targets: (cur.targets || []).filter((t) => t.id !== id) }),
    ),
    onUpsertChecklist: (payload) => act(() => studyRoomApi.upsertChecklist(payload)),
    onImportChapters: async (code) => {
      const r = await act(() => studyRoomApi.importChapters(code));
      window.app?.showToast?.(r.imported ? `Imported ${r.imported} chapters` : 'No new chapters', 'info');
    },
    onBulkAdd: async (code, lines) => {
      const r = await act(() => studyRoomApi.bulkAddChecklist(code, lines));
      window.app?.showToast?.(`Added ${r.imported || 0} topics`, 'success');
    },
    onDeleteChecklist: (id) => act(
      () => studyRoomApi.deleteChecklist(id),
      null,
      (cur) => ({ ...cur, checklist: (cur.checklist || []).filter((c) => c.id !== id) }),
    ),
    onSaveRevision: (payload) => act(() => studyRoomApi.upsertRevision(payload)),
    onAdvanceRevision: (id) => act(() => studyRoomApi.advanceRevision(id)),
    onDeleteRevision: (id) => act(
      () => studyRoomApi.deleteRevision(id),
      null,
      (cur) => ({ ...cur, revisions: (cur.revisions || []).filter((r) => r.id !== id) }),
    ),
    onSaveReminder: (payload) => act(() => studyRoomApi.upsertReminder(payload)),
    onToggleReminder: (id) => act(
      () => studyRoomApi.toggleReminder(id),
      null,
      (cur) => ({
        ...cur,
        reminders: (cur.reminders || []).map((r) => (r.id === id ? { ...r, is_enabled: !r.is_enabled } : r)),
      }),
    ),
    onDeleteReminder: (id) => act(
      () => studyRoomApi.deleteReminder(id),
      null,
      (cur) => ({ ...cur, reminders: (cur.reminders || []).filter((r) => r.id !== id) }),
    ),
    onUpsertEvent: (payload) => act(() => studyRoomApi.upsertEvent(payload)),
    onToggleEventStatus: (item) => {
      const nextStatus = item.status === 'completed' ? 'scheduled' : 'completed';
      const payload = {
        id: item.id,
        title: item.title,
        category: item.category || 'study',
        subject_code: item.subject_code || 'GENERAL',
        chapter_code: item.chapter_code || '',
        event_date: item.date || item.event_date,
        start_time: item.start_time || '',
        end_time: item.end_time || '',
        duration_minutes: item.duration_minutes || 60,
        notes: item.notes || '',
        status: nextStatus,
        expected_updated_at: item.updated_at || '',
      };
      return act(
        () => studyRoomApi.upsertEvent(payload),
        null,
        (cur) => ({
          ...cur,
          events: (cur.events || []).map((ev) => (
            ev.id === item.id ? { ...ev, status: nextStatus } : ev
          )),
        }),
      );
    },
    onMoveEvent: (payload) => act(
      () => studyRoomApi.moveEvent(payload),
      null,
      (cur) => ({
        ...cur,
        events: (cur.events || []).map((ev) => {
          if (ev.id !== payload.id) return ev;
          return {
            ...ev,
            event_date: payload.event_date,
            ...(payload.start_time !== undefined ? { start_time: payload.start_time } : {}),
            ...(payload.end_time !== undefined ? { end_time: payload.end_time } : {}),
          };
        }),
      }),
    ),
    onDeleteEvent: (id) => act(
      () => studyRoomApi.deleteEvent(id),
      null,
      (cur) => ({ ...cur, events: (cur.events || []).filter((ev) => ev.id !== id) }),
    ),
  }), [act]);

  const saveMilestone = async (e) => {
    e.preventDefault();
    if (!editingMs) return;
    setMsSaving(true);
    try {
      await act(() =>
        studyRoomApi.updateMission({
          action: 'update',
          id: editingMs.id,
          title: msTitle.trim(),
          target_date: msDate,
          notes: msNotes.trim(),
          completed: msDone,
        })
      );
      updateMeta((cur) => ({
        ...cur,
        milestone_colors: { ...cur.milestone_colors, [editingMs.id]: msColor },
      }), { skipHistory: true });
      setEditingMs(null);
    } finally {
      setMsSaving(false);
    }
  };

  const snap = data || {};
  const activeSubjects = useMemo(() => getActiveSubjectOptions(snap.personalization), [snap.personalization]);
  const syllabusPct = useMemo(() => {
    const list = (snap.subjects || []).filter((s) => s.is_active !== false);
    if (!list.length) return 0;
    const tot = list.reduce((a, b) => a + Number(b.checklist_total || 0), 0);
    const done = list.reduce((a, b) => a + Number(b.checklist_completed || 0), 0);
    return tot > 0 ? Math.round((done / tot) * 100) : 0;
  }, [snap.subjects]);

  const commands = useMemo(() => [
    { id: 'tm-toggle', label: 'Start / Pause Timer', group: 'Timer', hint: 'Space', run: () => timerApiRef.current?.startPause?.() },
    { id: 'tm-reset', label: 'Reset Timer', group: 'Timer', hint: 'R', run: () => timerApiRef.current?.reset?.() },
    { id: 'tm-done', label: 'Complete & Log Session', group: 'Timer', hint: 'C', run: () => timerApiRef.current?.complete?.() },
    { id: 'tm-focus', label: 'Switch to Focus', group: 'Timer', hint: '1', run: () => timerApiRef.current?.setMode?.('focus') },
    { id: 'tm-short', label: 'Switch to Short Break', group: 'Timer', hint: '2', run: () => timerApiRef.current?.setMode?.('short_break') },
    { id: 'tm-long', label: 'Switch to Long Break', group: 'Timer', hint: '3', run: () => timerApiRef.current?.setMode?.('long_break') },
    { id: 'ev-quick', label: 'Quick Add Event / Task', group: 'Calendar', run: () => calendarApiRef.current?.openQuickAdd?.() },
    { id: 'ev-new', label: 'New Calendar Event (Modal)', group: 'Calendar', run: () => calendarApiRef.current?.openCreateModal?.() },
    ...['month', 'week', 'day', 'agenda'].map((v) => ({
      id: `cal-${v}`,
      label: `Calendar View: ${v[0].toUpperCase() + v.slice(1)}`,
      group: 'Calendar',
      run: () => calendarApiRef.current?.setView?.(v),
    })),
    ...activeSubjects.map((s) => ({
      id: `subj-${s.code}`,
      label: `Focus: ${s.label} (${s.name})`,
      group: 'Subjects',
      run: () => timerApiRef.current?.selectSubject?.(s.code),
    })),
    ...RAIL_ITEMS.map((item) => ({
      id: `nav-${item.id}`,
      label: `Open ${item.label}`,
      group: 'Navigation',
      run: () => setActiveTool(item.id),
    })),
    { id: 'portal-home', label: 'Go to Main Dashboard', group: 'Portal', run: () => window.app?.showTab?.('home') },
    { id: 'portal-practice', label: 'Go to Practice Drills', group: 'Portal', run: () => window.app?.showTab?.('practice') },
    { id: 'portal-mocks', label: 'Go to Mock Exams', group: 'Portal', run: () => window.app?.showTab?.('mocks') },
    { id: 'act-undo', label: 'Undo Last Edit', group: 'Edit', hint: 'Ctrl+Z', run: handleUndo },
    { id: 'act-redo', label: 'Redo Edit', group: 'Edit', hint: 'Ctrl+Shift+Z', run: handleRedo },
    {
      id: 'act-theme',
      label: 'Toggle Warm Light / Dark Theme',
      group: 'Theme',
      run: () => {
        const cur = document.documentElement.getAttribute('data-theme') || 'light';
        const next = cur === 'dark' ? 'light' : 'dark';
        document.documentElement.setAttribute('data-theme', next);
        try { localStorage.setItem('spom_theme', next); } catch (e) {}
      },
    },
    { id: 'exp-json', label: 'Export JSON Backup', group: 'Backup', run: () => exportWorkspaceJSON(snap, meta) },
    { id: 'exp-csv', label: 'Export Pivot-Ready CSV', group: 'Backup', run: () => { downloadBlob(`prepledger-pivot-${todayISO()}.csv`, buildPivotCSV({ sessions: snap.sessions || [], events: snap.events || [], chapterMeta: meta?.chapter_meta || {} }), 'text/csv;charset=utf-8'); announceAriaLive('Exported pivot CSV'); } },
    { id: 'exp-ics', label: 'Export Calendar (.ics)', group: 'Backup', run: () => { downloadBlob(`prepledger-calendar-${todayISO()}.ics`, buildICalendar(snap.events || [], snap.mission?.milestones || []), 'text/calendar;charset=utf-8'); announceAriaLive('Exported iCalendar file'); } },
    { id: 'exp-md', label: 'Export Daily Log Markdown', group: 'Backup', run: () => { downloadBlob(`prepledger-daily-${todayISO()}.md`, buildMarkdownDailyLog({ dateIso: todayISO(), sessions: snap.sessions || [], events: snap.events || [], targets: snap.targets || [], notes: meta?.scratchpad_notes || [] }), 'text/markdown;charset=utf-8'); } },
    { id: 'exp-print', label: 'Print 1-Page Desk Sheet', group: 'Print', run: () => window.print() },
    { id: 'help-keys', label: 'Keyboard Shortcuts Cheat Sheet', group: 'Help', hint: '?', run: () => setShortcutsOpen(true) },
  ], [activeSubjects, snap, meta, handleUndo, handleRedo]);

  const overdueCount = useMemo(
    () => (snap.mission?.milestones || []).filter((m) => !m.completed && m.days_left !== null && m.days_left < 0).length,
    [snap.mission?.milestones],
  );
  const overlapCount = useMemo(() => findOverlaps((snap.events || []).filter((e) => e.event_date === todayISO())).length, [snap.events]);
  void (ReactiveStore && SyncQueue && estimateStorageQuota && keyboardReorderIndex && computeCountdownUnits && splitLectureIntoBlocks && isSilentHour && filterQuotes && expandRecurringDates && computeVariance && estimateDailyPace);

  if (loading && !data) {
    return (
      <div className="sr-desk sr-desk--loading">
        <div className="skeleton" style={{ height: '100%' }} />
        <div className="skeleton" style={{ height: '100%' }} />
        <div className="skeleton" style={{ height: '100%' }} />
        <div className="skeleton" style={{ height: '100%' }} />
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="sr-desk-error">
        <p>{error}</p>
        <button type="button" className="btn btn-primary btn-sm" onClick={() => refresh(true)}>
          Retry
        </button>
      </div>
    );
  }

  return (
    <div className="sr-desk" data-sync={syncState}>
      {/* LEFT ZONE (30%): Countdown & Milestone Timeline */}
      <LeftZone
        examDate={snap.exam_date}
        targetAttempt={snap.target_attempt}
        icaiSchedule={snap.icai_schedule}
        mission={snap.mission}
        personalization={snap.personalization}
        settings={snap.settings}
        meta={meta}
        syllabusPct={syllabusPct}
        onUpdateMeta={updateMeta}
        onSaveExamConfig={handlers.onSaveSettings}
        onToggleMilestone={handlers.onToggleMilestone}
        onEditMilestone={openMilestoneEditor}
        onJumpToDate={handleJumpToDate}
        onOpenSettings={openSettingsDrawer}
      />

      {/* CENTRE ZONE (38%): Pomodoro Focus Environment & Quote */}
      <CentreZone
        personalization={snap.personalization}
        settings={snap.settings}
        meta={meta}
        dbChapters={snap.db_chapters}
        checklist={snap.checklist}
        nextAction={snap.recommendations?.next_action || null}
        timerApiRef={timerApiRef}
        onRunNextAction={handleRunNextAction}
        onLogSession={handlers.onLogSession}
        onSaveSettings={handlers.onSaveSettings}
        onUpdateMeta={updateMeta}
        onOpenScratchpad={() => setActiveTool('notes')}
        onNotify={handleNotify}
      />

      {/* RIGHT ZONE (32%): Live Clock & Advanced Calendar */}
      <AdvancedCalendar
        events={snap.events}
        targets={snap.targets}
        revisions={snap.revisions}
        sessions={snap.sessions}
        milestones={snap.mission?.milestones || []}
        icaiSchedule={snap.icai_schedule}
        personalization={snap.personalization}
        settings={snap.settings}
        dbChapters={snap.db_chapters}
        calendarApiRef={calendarApiRef}
        onSaveSettings={handlers.onSaveSettings}
        onUpsertEvent={handlers.onUpsertEvent}
        onToggleEventStatus={handlers.onToggleEventStatus}
        onMoveEvent={handlers.onMoveEvent}
        onDeleteEvent={handlers.onDeleteEvent}
        onToggleTarget={handlers.onToggleTarget}
      />

      {/* EXTREME-RIGHT VERTICAL NAVIGATION RAIL */}
      <nav className="sr-rail" aria-label="Study Room tools">
        <div className="sr-rail-group">
          {RAIL_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeTool === item.id;
            return (
              <button
                key={item.id}
                type="button"
                className={`sr-rail-btn${active ? ' is-active' : ''}`}
                data-tip={item.label}
                aria-label={item.label}
                aria-pressed={active}
                onClick={() => setActiveTool(active && item.id !== 'overview' ? 'overview' : item.id)}
              >
                <Icon style={{ width: 18, height: 18 }} />
                {item.id === 'overview' && overdueCount > 0 && <span className="sr-quiet-badge" aria-label={`${overdueCount} overdue milestones`} />}
                {item.id === 'calendar' && overlapCount > 0 && <span className="sr-quiet-badge" aria-label={`${overlapCount} overlapping blocks today`} />}
              </button>
            );
          })}
        </div>

        <span className="sr-rail-div" aria-hidden="true" />

        <div className="sr-rail-group">
          <button
            type="button"
            className="sr-rail-btn"
            data-tip="Commands (Ctrl+K)"
            aria-label="Command palette"
            onClick={() => setCmdOpen(true)}
          >
            <IconCommand style={{ width: 16, height: 16 }} />
          </button>
          <button
            type="button"
            className="sr-rail-btn"
            data-tip="Shortcuts (?)"
            aria-label="Keyboard shortcuts"
            onClick={() => setShortcutsOpen(true)}
          >
            <IconKeyboard style={{ width: 16, height: 16 }} />
          </button>
          <button
            type="button"
            className="sr-rail-btn"
            data-tip="Practice"
            aria-label="Practice"
            onClick={() => window.app?.showTab?.('practice')}
          >
            <IconBook style={{ width: 17, height: 17 }} />
          </button>
          <button
            type="button"
            className="sr-rail-btn"
            data-tip="Mocks"
            aria-label="Mocks"
            onClick={() => window.app?.showTab?.('mocks')}
          >
            <IconFileCheck style={{ width: 17, height: 17 }} />
          </button>
          <button
            type="button"
            className="sr-rail-btn"
            data-tip="Mistakes"
            aria-label="Mistakes"
            onClick={() => window.app?.showTab?.('mistakes')}
          >
            <IconCheckSquare style={{ width: 17, height: 17 }} />
          </button>
        </div>

        <div
          className={`sr-sync-dot is-${syncState}`}
          title={
            syncState === 'synced' ? 'Synced to server'
              : syncState === 'syncing' ? 'Syncing...'
                : syncState === 'error' ? 'Sync error'
                  : 'Server sync'
          }
          aria-label={`Sync status: ${syncState}`}
        />
      </nav>

      {/* CONTEXTUAL RIGHT-SIDE TOOL DRAWER */}
      {activeTool !== 'overview' && (
        <div className="sr-drawer-backdrop" onClick={() => setActiveTool('overview')}>
          <section
            className="sr-drawer"
            role="dialog"
            aria-modal="true"
            aria-label={DRAWER_TITLES[activeTool] || 'Tool'}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="sr-drawer-head">
              <h2 className="sr-drawer-title">{DRAWER_TITLES[activeTool]}</h2>
              <button
                type="button"
                className="sr-micro-btn sr-micro-btn--icon"
                aria-label="Close panel"
                onClick={() => setActiveTool('overview')}
              >
                <IconClose style={{ width: 16, height: 16 }} />
              </button>
            </div>
            <div className="sr-drawer-body">
              {activeTool === 'calendar' && (
                <AdvancedCalendar
                  expanded
                  events={snap.events}
                  targets={snap.targets}
                  revisions={snap.revisions}
                  sessions={snap.sessions}
                  milestones={snap.mission?.milestones || []}
                  icaiSchedule={snap.icai_schedule}
                  personalization={snap.personalization}
                  settings={snap.settings}
                  dbChapters={snap.db_chapters}
                  onSaveSettings={handlers.onSaveSettings}
                  onUpsertEvent={handlers.onUpsertEvent}
                  onToggleEventStatus={handlers.onToggleEventStatus}
                  onMoveEvent={handlers.onMoveEvent}
                  onDeleteEvent={handlers.onDeleteEvent}
                  onToggleTarget={handlers.onToggleTarget}
                />
              )}
              {activeTool === 'targets' && (
                <TargetsPanel
                  targets={snap.targets}
                  personalization={snap.personalization}
                  defaultDate={snap.today}
                  onSaveTarget={handlers.onSaveTarget}
                  onToggleTarget={handlers.onToggleTarget}
                  onDeleteTarget={handlers.onDeleteTarget}
                />
              )}
              {activeTool === 'syllabus' && (
                <SubjectsChecklist
                  subjects={snap.subjects}
                  personalization={snap.personalization}
                  checklist={snap.checklist}
                  meta={meta}
                  onUpdateMeta={updateMeta}
                  onUpsertChecklist={handlers.onUpsertChecklist}
                  onImportChapters={handlers.onImportChapters}
                  onBulkAdd={handlers.onBulkAdd}
                  onDeleteChecklist={handlers.onDeleteChecklist}
                  onNotify={handleNotify}
                />
              )}
              {activeTool === 'revisions' && (
                <RevisionPlanner
                  revisions={snap.revisions}
                  personalization={snap.personalization}
                  dbChapters={snap.db_chapters}
                  onSaveRevision={handlers.onSaveRevision}
                  onAdvanceRevision={handlers.onAdvanceRevision}
                  onDeleteRevision={handlers.onDeleteRevision}
                />
              )}
              {activeTool === 'analytics' && (
                <AnalyticsPanel
                  subjects={snap.subjects}
                  sessions={snap.sessions}
                  streaks={snap.streaks}
                  stats={snap.stats}
                  mission={snap.mission}
                  examDate={snap.icai_schedule?.ca_final?.exam_date || snap.exam_date}
                />
              )}
              {activeTool === 'notes' && (
                <ScratchpadDrawer
                  notes={meta?.scratchpad_notes || []}
                  activeSubject={timerApiRef.current?.getContext?.()?.subjectCode || activeSubjects[0]?.code || 'FR'}
                  activeChapter={timerApiRef.current?.getContext?.()?.chapterLabel || ''}
                  onAddNote={(note) => {
                    updateMeta((cur) => ({
                      ...cur,
                      scratchpad_notes: [
                        { id: `n_${Date.now()}`, ...note, created_at: new Date().toISOString() },
                        ...(cur.scratchpad_notes || []),
                      ],
                    }), { label: 'added note' });
                  }}
                  onDeleteNote={(id) => {
                    updateMeta((cur) => ({
                      ...cur,
                      scratchpad_notes: (cur.scratchpad_notes || []).filter((n) => n.id !== id),
                    }), { label: 'deleted note' });
                  }}
                />
              )}
              {activeTool === 'settings' && (
                <SettingsDrawer
                  icaiSchedule={snap.icai_schedule}
                  mission={snap.mission}
                  personalization={snap.personalization}
                  settings={snap.settings}
                  snapshot={snap}
                  meta={meta}
                  reminders={snap.reminders}
                  onUpdateMeta={updateMeta}
                  onSaveSettings={handlers.onSaveSettings}
                  onResetMilestones={handlers.onResetMilestones}
                  onSaveReminder={handlers.onSaveReminder}
                  onToggleReminder={handlers.onToggleReminder}
                  onDeleteReminder={handlers.onDeleteReminder}
                  onNotify={handleNotify}
                />
              )}
            </div>
          </section>
        </div>
      )}

      {/* Milestone Editor Modal (portaled to body for reliable full-viewport centering) */}
      {editingMs && createPortal(
        <div className="sr-modal-backdrop" role="dialog" aria-modal="true" aria-label="Edit milestone" onClick={() => setEditingMs(null)}>
          <div className="sr-modal card" onClick={(e) => e.stopPropagation()}>
            <div className="sr-modal-head">
              <h4 className="sr-modal-title">{editingMs.title}</h4>
              <button type="button" className="sr-micro-btn sr-micro-btn--icon" aria-label="Close" onClick={() => setEditingMs(null)}>
                <IconClose style={{ width: 16, height: 16 }} />
              </button>
            </div>
            <form className="sr-modal-form" onSubmit={saveMilestone}>
              <label className="sr-field">
                <span>Title</span>
                <input
                  type="text"
                  className="input"
                  required
                  minLength={2}
                  maxLength={80}
                  value={msTitle}
                  onChange={(e) => setMsTitle(e.target.value)}
                />
              </label>
              <label className="sr-field">
                <span>Target Date ({msDate ? fmtDateOrdinal(msDate) : 'Unset'})</span>
                <input
                  type="date"
                  className="input"
                  value={msDate}
                  onChange={(e) => setMsDate(e.target.value)}
                />
              </label>
              <label className="sr-field">
                <span>Accent Color</span>
                <select className="select" value={msColor} onChange={(e) => setMsColor(e.target.value)}>
                  <option value="default">Bronze (Default)</option>
                  <option value="study">Ink (Study)</option>
                  <option value="revision">Warm Amber (Revision)</option>
                  <option value="focus">Sage (Focus)</option>
                  <option value="exam">Ochre (Exam)</option>
                  <option value="info">Slate Blue (Info)</option>
                </select>
              </label>
              <label className="sr-field">
                <span>Notes</span>
                <textarea
                  className="input"
                  rows={2}
                  maxLength={300}
                  value={msNotes}
                  onChange={(e) => setMsNotes(e.target.value)}
                />
              </label>
              <label className="sr-check-row">
                <input type="checkbox" checked={msDone} onChange={(e) => setMsDone(e.target.checked)} />
                <span>Completed</span>
              </label>
              <div className="sr-modal-foot">
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditingMs(null)}>Cancel</button>
                <button type="submit" className="btn btn-primary btn-sm" disabled={msSaving}>{msSaving ? 'Saving...' : 'Save'}</button>
              </div>
            </form>
          </div>
        </div>,
        document.body,
      )}

      {/* Command Palette (Ctrl/Cmd + K) */}
      <CommandPalette open={cmdOpen} onClose={() => setCmdOpen(false)} commands={commands} />

      {/* Keyboard Shortcuts Cheat Sheet (?) */}
      {shortcutsOpen && createPortal(
        <div className="sr-modal-backdrop" role="dialog" aria-modal="true" aria-label="Keyboard shortcuts" onClick={() => setShortcutsOpen(false)}>
          <div className="sr-modal card" onClick={(e) => e.stopPropagation()}>
            <div className="sr-modal-head">
              <h4 className="sr-modal-title">Keyboard Shortcuts</h4>
              <button type="button" className="sr-micro-btn sr-micro-btn--icon" aria-label="Close" onClick={() => setShortcutsOpen(false)}>
                <IconClose style={{ width: 16, height: 16 }} />
              </button>
            </div>
            <div className="sr-shortcut-grid">
              {SHORTCUTS_LIST.map(([keys, desc]) => (
                <div key={keys} className="sr-shortcut-row">
                  <span>{desc}</span>
                  <kbd className="sr-kbd">{keys}</kbd>
                </div>
              ))}
            </div>
          </div>
        </div>,
        document.body,
      )}

      {/* Subtle Undo Toast */}
      {undoToast && createPortal(
        <div className="sr-undo-toast" role="status">
          <span>Saved {undoToast.label}</span>
          <button type="button" className="sr-link-btn" onClick={() => { handleUndo(); setUndoToast(null); }}>Undo</button>
        </div>,
        document.body,
      )}
    </div>
  );
}
