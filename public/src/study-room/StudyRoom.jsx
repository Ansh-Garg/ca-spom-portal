import React, { useState, useEffect, useCallback, useRef, useMemo } from 'react';
import { createPortal } from 'react-dom';
import { studyRoomApi, loadCachedSnapshot } from './api.js';
import { playChime, sendBrowserNotification } from './audio.js';
import { todayISO, SUBJECT_LABEL_MAP, fmtDateOrdinal } from './utils.js';
import LeftZone from './components/LeftZone.jsx';
import CentreZone from './components/CentreZone.jsx';
import AdvancedCalendar from './components/AdvancedCalendar.jsx';
import TargetsPanel from './components/TargetsPanel.jsx';
import SubjectsChecklist from './components/SubjectsChecklist.jsx';
import RevisionPlanner from './components/RevisionPlanner.jsx';
import AnalyticsPanel from './components/AnalyticsPanel.jsx';
import SettingsDrawer from './components/SettingsDrawer.jsx';
import {
  IconBarChart,
  IconBell,
  IconBook,
  IconCalendar,
  IconCheckSquare,
  IconClose,
  IconFileCheck,
  IconLayers,
  IconLayout,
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
  { id: 'settings', label: 'Settings', icon: IconSettings },
];

const DRAWER_TITLES = {
  calendar: 'Calendar',
  targets: 'Study Targets',
  syllabus: 'Syllabus',
  revisions: 'Revision Planner',
  analytics: 'Focus Analytics',
  settings: 'Settings',
};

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
  const [loading, setLoading] = useState(() => !loadCachedSnapshot());
  const [error, setError] = useState('');
  const [syncState, setSyncState] = useState('idle'); // idle | syncing | synced | error
  const [activeTool, setActiveTool] = useState('overview'); // overview | calendar | targets | syllabus | revisions | analytics | settings
  const [editingMs, setEditingMs] = useState(null);
  const [msTitle, setMsTitle] = useState('');
  const [msDate, setMsDate] = useState('');
  const [msNotes, setMsNotes] = useState('');
  const [msDone, setMsDone] = useState(false);
  const [msSaving, setMsSaving] = useState(false);
  const syncedTimerRef = useRef(null);
  const dataRef = useRef(data);
  const baseSnapshotRef = useRef(data);
  const pendingOpsRef = useRef([]);
  const opSeqRef = useRef(0);
  const inFlightRef = useRef(0);
  useEffect(() => { dataRef.current = data; }, [data]);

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
    const onKey = (e) => {
      if (e.key === 'Escape') {
        if (editingMs) setEditingMs(null);
        else if (activeTool !== 'overview') setActiveTool('overview');
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [editingMs, activeTool]);

  const openMilestoneEditor = useCallback((m) => {
    setEditingMs(m);
    setMsTitle(m.title || '');
    setMsDate(m.target_date || '');
    setMsNotes(m.notes || '');
    setMsDone(Boolean(m.completed));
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
      setEditingMs(null);
    } finally {
      setMsSaving(false);
    }
  };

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

  const snap = data || {};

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
        onToggleMilestone={handlers.onToggleMilestone}
        onEditMilestone={openMilestoneEditor}
        onOpenSettings={openSettingsDrawer}
      />

      {/* CENTRE ZONE (38%): Pomodoro Focus Environment & Quote */}
      <CentreZone
        personalization={snap.personalization}
        settings={snap.settings}
        dbChapters={snap.db_chapters}
        checklist={snap.checklist}
        nextAction={snap.recommendations?.next_action || null}
        onRunNextAction={handleRunNextAction}
        onLogSession={handlers.onLogSession}
        onSaveSettings={handlers.onSaveSettings}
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
              </button>
            );
          })}
        </div>

        <span className="sr-rail-div" aria-hidden="true" />

        <div className="sr-rail-group">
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
                  onUpsertChecklist={handlers.onUpsertChecklist}
                  onImportChapters={handlers.onImportChapters}
                  onBulkAdd={handlers.onBulkAdd}
                  onDeleteChecklist={handlers.onDeleteChecklist}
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
                />
              )}
              {activeTool === 'settings' && (
                <SettingsDrawer
                  icaiSchedule={snap.icai_schedule}
                  mission={snap.mission}
                  personalization={snap.personalization}
                  settings={snap.settings}
                  reminders={snap.reminders}
                  onSaveSettings={handlers.onSaveSettings}
                  onResetMilestones={handlers.onResetMilestones}
                  onSaveReminder={handlers.onSaveReminder}
                  onToggleReminder={handlers.onToggleReminder}
                  onDeleteReminder={handlers.onDeleteReminder}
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
    </div>
  );
}
