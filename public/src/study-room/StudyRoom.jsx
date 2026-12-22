import React, { useState, useEffect, useCallback, useRef } from 'react';
import { studyRoomApi, loadCachedSnapshot } from './api.js';
import { playChime, sendBrowserNotification } from './audio.js';
import { todayISO, SUBJECT_LABEL_MAP } from './utils.js';
import MissionCountdown from './components/MissionCountdown.jsx';
import TargetsPanel from './components/TargetsPanel.jsx';
import CalendarTracker from './components/CalendarTracker.jsx';
import PomodoroTimer from './components/PomodoroTimer.jsx';
import RemindersPanel from './components/RemindersPanel.jsx';
import SubjectsChecklist from './components/SubjectsChecklist.jsx';
import RevisionPlanner from './components/RevisionPlanner.jsx';
import { IconBell, IconTarget, IconClock, IconCalendar, IconLayers, IconRefresh } from './icons.jsx';

const SUBTABS = [
  { id: 'overview', label: 'Overview', icon: IconTarget },
  { id: 'targets', label: 'Targets & Calendar', icon: IconCalendar },
  { id: 'syllabus', label: 'Syllabus & Progress', icon: IconLayers },
  { id: 'focus', label: 'Pomodoro & Alarms', icon: IconClock },
  { id: 'revisions', label: 'Revision Planner', icon: IconRefresh },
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
      const dow = now.getDay(); // 0=Sun, 6=Sat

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
        sendBrowserNotification('Study Session Reminder', `${r.label} (${SUBJECT_LABEL_MAP[r.subject_code] || r.subject_code})`);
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
    window.app?.showToast?.(`Snoozed "${rem.label}" for 5 minutes.`, 'info');
    setTimeout(() => {
      playChime('alarm');
      sendBrowserNotification('Snoozed Reminder', rem.label);
      setActiveAlarm(rem);
    }, 5 * 60 * 1000);
  };

  return (
    <div className="sr-alarm-toast card" role="alertdialog" aria-label="Study Reminder">
      <div className="sr-alarm-toast-head">
        <IconBell style={{ width: 18, height: 18 }} />
        <strong>Study Session Reminder</strong>
      </div>
      <p style={{ margin: '6px 0 10px' }}>
        {activeAlarm.label} · {SUBJECT_LABEL_MAP[activeAlarm.subject_code] || activeAlarm.subject_code}
      </p>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <button type="button" className="btn btn-primary btn-sm" onClick={() => { setActiveAlarm(null); window.app?.showTab?.('study-room'); }}>
          Open Study Room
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
  const [subtab, setSubtab] = useState('overview');
  const [data, setData] = useState(() => loadCachedSnapshot());
  const [loading, setLoading] = useState(() => !loadCachedSnapshot());
  const [error, setError] = useState('');
  const [selectedCalDate, setSelectedCalDate] = useState(todayISO());

  const refresh = useCallback(async (silent = false) => {
    if (!silent && !data) setLoading(true);
    setError('');
    try {
      const snap = await studyRoomApi.fetchSnapshot();
      setData(snap);
    } catch (err) {
      setError(err.message || 'Could not load Study Room data.');
    } finally {
      setLoading(false);
    }
  }, [data]);

  useEffect(() => {
    refresh(Boolean(data));
  }, []);

  const toast = (msg, type = 'info') => window.app?.showToast?.(msg, type);

  const act = async (fn, successMsg) => {
    try {
      const res = await fn();
      await refresh(true);
      if (successMsg) toast(successMsg, 'success');
      return res;
    } catch (err) {
      toast(err.message || 'Action failed. Please retry.', 'error');
      throw err;
    }
  };

  if (loading && !data) {
    return (
      <div className="sr-stack">
        <div className="skeleton" style={{ height: 150, borderRadius: 12 }} />
        <div className="skeleton" style={{ height: 220, borderRadius: 12 }} />
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="empty-state">
        <p>{error}</p>
        <button type="button" className="btn btn-primary btn-sm" onClick={() => refresh(false)}>
          Retry
        </button>
      </div>
    );
  }

  const snap = data || {};
  const handlers = {
    onSaveExamDate: (exam_date, target_attempt) =>
      act(() => studyRoomApi.saveExamDate(exam_date, target_attempt), 'Exam date updated.'),
    onSaveCaFinalSchedule: (attempt, group) =>
      act(() => studyRoomApi.saveCaFinalSchedule(attempt, group), 'CA Final attempt updated.'),
    onSaveSpomDate: (spomSet, bookedDate) =>
      act(
        () => studyRoomApi.saveSpomDate(spomSet, bookedDate),
        bookedDate ? 'SPOM booked date saved.' : 'SPOM date cleared.',
      ),
    onUpdateMission: (payload) =>
      act(() => studyRoomApi.updateMission(payload), 'Mission updated.'),
    onToggleMilestone: (id) =>
      act(() => studyRoomApi.toggleMilestone(id)),
    onResetMilestones: () =>
      act(() => studyRoomApi.resetMilestones(), 'Milestones reset to recommended schedule.'),
    onSaveTarget: (payload) =>
      act(() => studyRoomApi.upsertTarget(payload), payload.id ? 'Target updated.' : 'Target added.'),
    onToggleTarget: (id) =>
      act(() => studyRoomApi.toggleTarget(id)),
    onDeleteTarget: (id) =>
      act(() => studyRoomApi.deleteTarget(id), 'Target removed.'),
    onUpsertChecklist: (payload) =>
      act(() => studyRoomApi.upsertChecklist(payload)),
    onImportChapters: async (subjectCode) => {
      const res = await act(() => studyRoomApi.importChapters(subjectCode));
      toast(res.imported ? `Imported ${res.imported} chapters.` : 'No new chapters found to import.', 'info');
    },
    onBulkAdd: async (subjectCode, lines) => {
      const res = await act(() => studyRoomApi.bulkAddChecklist(subjectCode, lines));
      toast(`Added ${res.imported || 0} syllabus topics.`, 'success');
    },
    onDeleteChecklist: (id) =>
      act(() => studyRoomApi.deleteChecklist(id), 'Topic removed.'),
    onSaveReminder: (payload) =>
      act(() => studyRoomApi.upsertReminder(payload), payload.id ? 'Alarm updated.' : 'Alarm saved.'),
    onToggleReminder: (id) =>
      act(() => studyRoomApi.toggleReminder(id)),
    onDeleteReminder: (id) =>
      act(() => studyRoomApi.deleteReminder(id), 'Alarm deleted.'),
    onLogSession: (payload) =>
      act(() => studyRoomApi.logSession(payload), 'Focus session logged.'),
    onSaveRevision: (payload) =>
      act(() => studyRoomApi.upsertRevision(payload), 'Revision scheduled.'),
    onAdvanceRevision: (id) =>
      act(() => studyRoomApi.advanceRevision(id), 'Revision stage updated.'),
    onDeleteRevision: (id) =>
      act(() => studyRoomApi.deleteRevision(id), 'Revision removed.'),
  };

  return (
    <div className="pl-react-enter sr-root">
      <div className="sr-page-head">
        <div>
          <h2 className="page-header__title" style={{ margin: 0 }}>CA Final Study Room</h2>
          <p className="sr-muted" style={{ margin: '2px 0 0' }}>
            Targets, calendar tracker, Pomodoro focus timer, alarms, syllabus checklist, and spaced revision.
          </p>
        </div>
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => refresh(false)}>
          <IconRefresh style={{ width: 14, height: 14 }} />
          Refresh
        </button>
      </div>

      <MissionCountdown
        examDate={snap.exam_date}
        targetAttempt={snap.target_attempt}
        icaiSchedule={snap.icai_schedule}
        mission={snap.mission}
        streaks={snap.streaks}
        stats={snap.stats}
        onSaveCaFinalSchedule={handlers.onSaveCaFinalSchedule}
        onSaveSpomDate={handlers.onSaveSpomDate}
        onUpdateMission={handlers.onUpdateMission}
        onToggleMilestone={handlers.onToggleMilestone}
        onResetMilestones={handlers.onResetMilestones}
      />

      <div className="sr-subtabs" role="tablist" aria-label="Study Room sections">
        {SUBTABS.map((t) => {
          const Icon = t.icon;
          const active = subtab === t.id;
          return (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={active}
              className={`sr-subtab-btn ${active ? 'is-active' : ''}`}
              onClick={() => setSubtab(t.id)}
            >
              <Icon style={{ width: 15, height: 15 }} />
              <span>{t.label}</span>
            </button>
          );
        })}
      </div>

      {subtab === 'overview' && (
        <div className="sr-overview-grid">
          <div className="sr-stack">
            <TargetsPanel
              targets={snap.targets}
              defaultDate={selectedCalDate}
              onSaveTarget={handlers.onSaveTarget}
              onToggleTarget={handlers.onToggleTarget}
              onDeleteTarget={handlers.onDeleteTarget}
            />
            <CalendarTracker
              calendar={snap.calendar}
              targets={snap.targets}
              onToggleTarget={handlers.onToggleTarget}
              onSelectDate={setSelectedCalDate}
            />
          </div>
          <div className="sr-stack">
            <PomodoroTimer
              targets={snap.targets}
              sessions={snap.sessions}
              onLogSession={handlers.onLogSession}
            />
            <RevisionPlanner
              revisions={snap.revisions}
              onSaveRevision={handlers.onSaveRevision}
              onAdvanceRevision={handlers.onAdvanceRevision}
              onDeleteRevision={handlers.onDeleteRevision}
            />
          </div>
        </div>
      )}

      {subtab === 'targets' && (
        <div className="sr-two-col">
          <TargetsPanel
            targets={snap.targets}
            defaultDate={selectedCalDate}
            onSaveTarget={handlers.onSaveTarget}
            onToggleTarget={handlers.onToggleTarget}
            onDeleteTarget={handlers.onDeleteTarget}
          />
          <CalendarTracker
            calendar={snap.calendar}
            targets={snap.targets}
            onToggleTarget={handlers.onToggleTarget}
            onSelectDate={setSelectedCalDate}
          />
        </div>
      )}

      {subtab === 'syllabus' && (
        <SubjectsChecklist
          subjects={snap.subjects}
          checklist={snap.checklist}
          onUpsertChecklist={handlers.onUpsertChecklist}
          onImportChapters={handlers.onImportChapters}
          onBulkAdd={handlers.onBulkAdd}
          onDeleteChecklist={handlers.onDeleteChecklist}
        />
      )}

      {subtab === 'focus' && (
        <div className="sr-two-col">
          <PomodoroTimer
            targets={snap.targets}
            sessions={snap.sessions}
            onLogSession={handlers.onLogSession}
          />
          <RemindersPanel
            reminders={snap.reminders}
            onSaveReminder={handlers.onSaveReminder}
            onToggleReminder={handlers.onToggleReminder}
            onDeleteReminder={handlers.onDeleteReminder}
          />
        </div>
      )}

      {subtab === 'revisions' && (
        <RevisionPlanner
          revisions={snap.revisions}
          onSaveRevision={handlers.onSaveRevision}
          onAdvanceRevision={handlers.onAdvanceRevision}
          onDeleteRevision={handlers.onDeleteRevision}
        />
      )}
    </div>
  );
}
