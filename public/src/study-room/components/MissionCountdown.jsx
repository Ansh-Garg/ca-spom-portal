import React, { useState, useEffect, useCallback } from 'react';
import { fmtDateIN, fmtMinutes, fmtNumIN } from '../utils.js';
import {
  IconCalendar,
  IconCheck,
  IconClose,
  IconEdit,
  IconReset,
  IconSettings,
} from '../icons.jsx';

const GROUP_SHORT = {
  both: 'Both Groups',
  group_1: 'Group I',
  group_2: 'Group II',
};

const MONTHS_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const MONTHS_UPPER = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'];

const FALLBACK_ATTEMPTS = [
  { label: 'May 2027', status: 'official', papers: [] },
  { label: 'Nov 2027', status: 'tentative', papers: [] },
  { label: 'May 2028', status: 'tentative', papers: [] },
  { label: 'Nov 2028', status: 'tentative', papers: [] },
];

function fmtDateShort(iso) {
  if (!iso) return 'Not set';
  const parts = String(iso).slice(0, 10).split('-');
  if (parts.length !== 3) return iso;
  const mIdx = Number(parts[1]) - 1;
  return `${parts[2]} ${MONTHS_SHORT[mIdx] || parts[1]} ${parts[0]}`;
}

function fmtDateUpper(iso) {
  if (!iso) return '—';
  const parts = String(iso).slice(0, 10).split('-');
  if (parts.length !== 3) return iso;
  const mIdx = Number(parts[1]) - 1;
  return `${parts[2]} ${MONTHS_UPPER[mIdx] || parts[1]} ${parts[0]}`;
}

function fmtTime12h(hhmm) {
  if (!hhmm || !/^\d{2}:\d{2}$/.test(hhmm)) return hhmm || '';
  const [hStr, mStr] = hhmm.split(':');
  let h = Number(hStr);
  const ampm = h >= 12 ? 'PM' : 'AM';
  h = h % 12 || 12;
  return `${h}:${mStr} ${ampm}`;
}

function computeDaysHours(examDateIso, startTimeIst = '14:00') {
  if (!examDateIso) return null;
  const hhmm = /^\d{2}:\d{2}$/.test(startTimeIst || '') ? startTimeIst : '14:00';
  const target = new Date(`${examDateIso}T${hhmm}:00+05:30`).getTime();
  if (Number.isNaN(target)) return null;
  const diff = target - Date.now();
  const isPast = diff < 0;
  const absSec = Math.floor(Math.abs(diff) / 1000);
  return {
    isPast,
    days: Math.floor(absSec / 86400),
    hours: Math.floor((absSec % 86400) / 3600),
  };
}

function statusWord(m) {
  if (m.state === 'completed') return 'Done';
  if (m.state === 'overdue') return m.is_current ? 'Current · Overdue' : 'Overdue';
  if (m.state === 'current') return 'Current';
  return 'Upcoming';
}

export default function MissionCountdown({
  examDate,
  targetAttempt,
  icaiSchedule,
  mission,
  streaks,
  stats,
  onSaveCaFinalSchedule,
  onSaveSpomDate,
  onUpdateMission,
  onToggleMilestone,
  onResetMilestones,
}) {
  const sched = icaiSchedule || {};
  const ca = sched.ca_final || {};
  const attempts = Array.isArray(sched.attempts) && sched.attempts.length ? sched.attempts : FALLBACK_ATTEMPTS;
  const spomModules = Array.isArray(sched.spom) ? sched.spom : [];

  const effectiveAttempt = ca.attempt || targetAttempt || '';
  const effectiveGroup = ca.group || 'both';
  const effectiveDate = ca.exam_date || (ca.status === 'tentative' ? null : examDate);
  const effectiveTime = ca.start_time_ist || '14:00';
  const papers = Array.isArray(ca.papers) ? ca.papers : [];
  const appWin = ca.application_window || null;

  const mp = mission || {};
  const elapsed = mp.elapsed || { configured: false, elapsed_pct: 0, prep_start_date: '' };
  const milestones = Array.isArray(mp.milestones) ? mp.milestones : [];

  const [cd, setCd] = useState(() => computeDaysHours(effectiveDate, effectiveTime));
  const [modal, setModal] = useState(null); // null | 'settings' | 'timetable' | 'milestone'
  const [focusSection, setFocusSection] = useState('ca'); // 'ca' | 'prep' | 'spom'

  // Settings modal drafts
  const [attemptDraft, setAttemptDraft] = useState(effectiveAttempt || 'May 2027');
  const [groupDraft, setGroupDraft] = useState(effectiveGroup);
  const [prepStartDraft, setPrepStartDraft] = useState(mp.prep_start_date || '');
  const [spomDrafts, setSpomDrafts] = useState({});
  const [busy, setBusy] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);

  // Milestone editor drafts
  const [editingMs, setEditingMs] = useState(null);
  const [msTitle, setMsTitle] = useState('');
  const [msDate, setMsDate] = useState('');
  const [msNotes, setMsNotes] = useState('');
  const [msDone, setMsDone] = useState(false);

  useEffect(() => {
    setCd(computeDaysHours(effectiveDate, effectiveTime));
    if (!effectiveDate) return undefined;
    // Update every 30s — no distracting seconds ticker needed
    const id = setInterval(() => setCd(computeDaysHours(effectiveDate, effectiveTime)), 30000);
    return () => clearInterval(id);
  }, [effectiveDate, effectiveTime]);

  const closeModal = useCallback(() => {
    setModal(null);
    setConfirmReset(false);
    setEditingMs(null);
  }, []);

  useEffect(() => {
    if (!modal) return undefined;
    const onKey = (e) => {
      if (e.key === 'Escape') closeModal();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [modal, closeModal]);

  const openSettings = (section = 'ca') => {
    setAttemptDraft(effectiveAttempt || 'May 2027');
    setGroupDraft(effectiveGroup);
    setPrepStartDraft(mp.prep_start_date || '');
    const map = {};
    spomModules.forEach((m) => {
      map[m.code] = m.booked_date || '';
    });
    setSpomDrafts(map);
    setFocusSection(section);
    setConfirmReset(false);
    setModal('settings');
  };

  const openMilestone = (m) => {
    setEditingMs(m);
    setMsTitle(m.title || '');
    setMsDate(m.target_date || '');
    setMsNotes(m.notes || '');
    setMsDone(Boolean(m.completed));
    setModal('milestone');
  };

  const handleSaveSettings = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      await onSaveCaFinalSchedule(attemptDraft, groupDraft);
      if (prepStartDraft !== (mp.prep_start_date || '')) {
        await onUpdateMission({ action: 'prep_start', prep_start_date: prepStartDraft });
      }
      for (const mod of spomModules) {
        const nextVal = spomDrafts[mod.code] || '';
        const prevVal = mod.booked_date || '';
        if (nextVal !== prevVal) {
          await onSaveSpomDate(mod.code, nextVal);
        }
      }
      closeModal();
    } finally {
      setBusy(false);
    }
  };

  const handleSaveMilestone = async (e) => {
    e.preventDefault();
    if (!editingMs) return;
    setBusy(true);
    try {
      await onUpdateMission({
        action: 'update',
        id: editingMs.id,
        title: msTitle.trim(),
        target_date: msDate,
        notes: msNotes.trim(),
        completed: msDone,
      });
      closeModal();
    } finally {
      setBusy(false);
    }
  };

  const handleReset = async () => {
    setBusy(true);
    try {
      await onResetMilestones();
      setConfirmReset(false);
    } finally {
      setBusy(false);
    }
  };

  const missionTitle = effectiveAttempt
    ? `CA FINAL MISSION | ${effectiveAttempt.toUpperCase()}`
    : 'CA FINAL MISSION';

  const subtitle = (() => {
    if (mp.overdue_count > 0) {
      return `${mp.overdue_count} milestone${mp.overdue_count === 1 ? '' : 's'} overdue · review or adjust target dates.`;
    }
    if (ca.status === 'official') {
      return 'Structured backwards to protect both revisions and full-length mocks.';
    }
    if (ca.status === 'tentative') {
      return 'Official ICAI dates awaited (twice-yearly May & November cycle).';
    }
    return 'Select your CA Final attempt to activate the official schedule.';
  })();

  const bookedSpom = spomModules.filter((m) => m.booked_date);
  const completedCount = mp.completed_count || 0;
  const elapsedPct = elapsed.configured ? Number(elapsed.elapsed_pct || 0) : 0;
  const selectedAttemptSpec = attempts.find((a) => a.label === attemptDraft);
  const st = streaks || {};
  const sm = stats || {};

  // Connecting line fill spans smoothly across completed milestones
  const connectorFillPct = (() => {
    if (milestones.length < 2) return 0;
    let lastCompletedIdx = -1;
    let currentIdx = -1;
    milestones.forEach((m, i) => {
      if (m.completed) lastCompletedIdx = i;
      if (m.is_current && currentIdx === -1) currentIdx = i;
    });
    const maxSeg = milestones.length - 1;
    if (lastCompletedIdx >= maxSeg) return 100;
    if (currentIdx > 0) return Math.round((currentIdx / maxSeg) * 100);
    if (lastCompletedIdx >= 0) return Math.round(((lastCompletedIdx + 0.5) / maxSeg) * 100);
    return 0;
  })();

  return (
    <>
      <section className="sr-mission card" aria-label="CA Final Mission Countdown">
        {/* TOP: Mission Identity & Compact Controls */}
        <div className="sr-mission-top">
          <div className="sr-mission-id">
            <h3 className="sr-mission-title">{missionTitle}</h3>
            <span className="sr-mission-sep" aria-hidden="true">·</span>
            <p className="sr-mission-sub">{subtitle}</p>
          </div>
          <div className="sr-mission-actions">
            {papers.length > 0 && (
              <button
                type="button"
                className="sr-micro-btn"
                onClick={() => setModal('timetable')}
              >
                <IconCalendar style={{ width: 13, height: 13 }} />
                <span>Timetable</span>
              </button>
            )}
            <button
              type="button"
              className="sr-micro-btn"
              onClick={() => openSettings('spom')}
            >
              <span>{bookedSpom.length ? `SPOM (${bookedSpom.length})` : 'SPOM Dates'}</span>
            </button>
            <button
              type="button"
              className="sr-micro-btn sr-micro-btn--outline"
              onClick={() => openSettings('ca')}
            >
              <IconEdit style={{ width: 12, height: 12 }} />
              <span>Edit Date</span>
            </button>
            <button
              type="button"
              className="sr-micro-btn sr-micro-btn--icon"
              aria-label="Mission settings"
              title="Mission settings"
              onClick={() => openSettings('prep')}
            >
              <IconSettings style={{ width: 14, height: 14 }} />
            </button>
          </div>
        </div>

        {/* MIDDLE: Dominant Numerical Countdown + Elapsed Time Progress */}
        <div className="sr-mission-mid">
          <div className="sr-mission-anchor">
            {cd ? (
              <div className="sr-mission-count">
                <strong className="sr-mission-days">{fmtNumIN(cd.days)}</strong>
                <div className="sr-mission-unit-stack">
                  <span className="sr-mission-unit">{cd.isPast ? 'DAYS PAST' : 'DAYS LEFT'}</span>
                  <span className="sr-mission-hrs">{cd.hours} {cd.hours === 1 ? 'hr' : 'hrs'} remaining</span>
                </div>
              </div>
            ) : (
              <div className="sr-mission-count">
                <strong className="sr-mission-days sr-mission-days--empty">—</strong>
                <div className="sr-mission-unit-stack">
                  <span className="sr-mission-unit">{ca.status === 'tentative' ? 'AWAITING DATES' : 'SET ATTEMPT'}</span>
                  <span className="sr-mission-hrs">{effectiveAttempt || 'May / Nov cycle'}</span>
                </div>
              </div>
            )}

            <span className="sr-mission-vline" aria-hidden="true" />

            <div className="sr-mission-exam">
              <span className="sr-mission-kicker">CA Final Examination</span>
              <strong className="sr-mission-exam-date">
                {effectiveDate ? fmtDateUpper(effectiveDate) : (effectiveAttempt ? `${effectiveAttempt} · Tentative` : 'Not selected')}
              </strong>
              <span className="sr-mission-exam-meta">
                {GROUP_SHORT[effectiveGroup] || 'Both Groups'}
                {effectiveDate ? ` · ${fmtTime12h(effectiveTime)} IST` : ''}
                {ca.status === 'official' ? ' · Official' : ''}
              </span>
            </div>
          </div>

          <div className="sr-mission-elapsed">
            <div className="sr-elapsed-head">
              <span className="sr-elapsed-label">Preparation time elapsed</span>
              <strong className="sr-elapsed-pct">{elapsed.configured ? `${elapsedPct}%` : '—'}</strong>
            </div>
            <div
              className="sr-elapsed-track"
              role="progressbar"
              aria-label="Preparation time elapsed"
              aria-valuenow={elapsedPct}
              aria-valuemin={0}
              aria-valuemax={100}
            >
              <div className="sr-elapsed-fill" style={{ width: `${elapsedPct}%` }} />
              {elapsed.configured && (
                <span className="sr-elapsed-marker" style={{ left: `${elapsedPct}%` }} aria-hidden="true" />
              )}
            </div>
            <div className="sr-elapsed-foot">
              <button type="button" className="sr-link-btn" onClick={() => openSettings('prep')}>
                {mp.prep_start_date ? fmtDateShort(mp.prep_start_date) : 'Set start'}
              </button>
              <span className="sr-elapsed-note">Time only · independent of syllabus</span>
              <span>{effectiveDate ? fmtDateShort(effectiveDate) : 'Exam date'}</span>
            </div>
          </div>
        </div>

        {/* BOTTOM: Integrated 4-Stage Horizontal Milestone Journey */}
        <div className="sr-journey" aria-label="Preparation milestones">
          <div className="sr-journey-track" aria-hidden="true">
            <div className="sr-journey-fill" style={{ width: `${connectorFillPct}%` }} />
          </div>
          <div className="sr-journey-grid">
            {milestones.map((m) => (
              <div
                key={m.id}
                className={`sr-ms is-${m.state}${m.is_current ? ' is-current' : ''}`}
              >
                <div className="sr-ms-node-row">
                  <button
                    type="button"
                    className={`sr-ms-node is-${m.state}`}
                    aria-label={m.completed ? `Mark ${m.title} incomplete` : `Mark ${m.title} complete`}
                    title={m.completed ? 'Completed (click to reopen)' : 'Click to mark complete'}
                    onClick={() => onToggleMilestone(m.id)}
                  >
                    {m.completed ? (
                      <IconCheck style={{ width: 10, height: 10, strokeWidth: 3 }} />
                    ) : (
                      <span className="sr-ms-dot" aria-hidden="true" />
                    )}
                  </button>
                </div>
                <button
                  type="button"
                  className="sr-ms-body"
                  onClick={() => openMilestone(m)}
                  title={`${m.title} — click to edit`}
                >
                  <span className="sr-ms-head">
                    <span className="sr-ms-num">{m.num}</span>
                    <span className="sr-ms-name">{m.short_title || m.title}</span>
                  </span>
                  <span className="sr-ms-meta">
                    <span className="sr-ms-date">{m.target_date ? fmtDateShort(m.target_date) : 'No date'}</span>
                    <span aria-hidden="true">·</span>
                    <span className={`sr-ms-status is-${m.state}`}>{statusWord(m)}</span>
                    {m.linked_label ? (
                      <>
                        <span aria-hidden="true">·</span>
                        <span className="sr-ms-linked">{m.linked_label}</span>
                      </>
                    ) : null}
                  </span>
                </button>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Compact Live KPI Strip (preserves existing Study Room metrics without bloating hero height) */}
      <div className="sr-kpi-strip card" aria-label="Today at a glance">
        <div className="sr-kpi-item">
          <span className="sr-kpi-label">Streak</span>
          <strong className="sr-kpi-val">{fmtNumIN(st.current_streak || 0)}d</strong>
          <span className="sr-kpi-sub">Best {fmtNumIN(st.longest_streak || 0)}d</span>
        </div>
        <div className="sr-kpi-item">
          <span className="sr-kpi-label">Focus Today</span>
          <strong className="sr-kpi-val">{fmtMinutes(sm.today_focus_minutes || 0)}</strong>
          <span className="sr-kpi-sub">{fmtNumIN(sm.today_focus_sessions || 0)} {(sm.today_focus_sessions || 0) === 1 ? 'session' : 'sessions'}</span>
        </div>
        <div className="sr-kpi-item">
          <span className="sr-kpi-label">Daily Targets</span>
          <strong className="sr-kpi-val">{fmtNumIN(sm.today_targets_done || 0)} / {fmtNumIN(sm.today_targets_total || 0)}</strong>
          <span className="sr-kpi-sub">Completed</span>
        </div>
        <div className="sr-kpi-item">
          <span className="sr-kpi-label">Milestones</span>
          <strong className="sr-kpi-val">{completedCount} / {mp.total_milestones || 4}</strong>
          <span className="sr-kpi-sub">{sm.revisions_due_today ? `${fmtNumIN(sm.revisions_due_today)} rev due` : 'On track'}</span>
        </div>
      </div>

      {/* Modal 1: Milestone Editor */}
      {modal === 'milestone' && editingMs && (
        <div className="sr-modal-backdrop" role="dialog" aria-modal="true" aria-label="Edit milestone" onClick={closeModal}>
          <div className="sr-modal card" onClick={(e) => e.stopPropagation()}>
            <div className="sr-modal-head">
              <div>
                <span className="sr-mission-kicker">Milestone {editingMs.num}</span>
                <h4 className="sr-modal-title">{editingMs.title}</h4>
              </div>
              <button type="button" className="sr-micro-btn sr-micro-btn--icon" aria-label="Close" onClick={closeModal}>
                <IconClose style={{ width: 16, height: 16 }} />
              </button>
            </div>
            <p className="sr-meta-note" style={{ margin: 0 }}>{editingMs.description}</p>

            {(editingMs.linked_label || editingMs.linked_pct !== null) && (
              <div className="sr-modal-metric">
                <span>Actual linked activity</span>
                <strong>
                  {editingMs.linked_label}
                  {editingMs.linked_pct !== null && editingMs.linked_pct !== undefined ? ` (${editingMs.linked_pct}%)` : ''}
                </strong>
                <span className="sr-meta-note" style={{ margin: 0 }}>
                  Informational only · milestones are marked complete manually.
                </span>
              </div>
            )}

            <form className="sr-modal-form" onSubmit={handleSaveMilestone}>
              <label className="sr-field">
                <span>Milestone Title</span>
                <input
                  type="text"
                  className="input"
                  maxLength={80}
                  required
                  value={msTitle}
                  onChange={(e) => setMsTitle(e.target.value)}
                />
              </label>
              <label className="sr-field">
                <span>Target Date (dd/mm/yyyy)</span>
                <input
                  type="date"
                  className="input"
                  lang="en-IN"
                  value={msDate}
                  onChange={(e) => setMsDate(e.target.value)}
                />
              </label>
              <label className="sr-field">
                <span>Notes (optional)</span>
                <textarea
                  className="input"
                  rows={2}
                  maxLength={300}
                  placeholder="Key chapters, mock targets, or consolidation focus..."
                  value={msNotes}
                  onChange={(e) => setMsNotes(e.target.value)}
                />
              </label>
              <label className="sr-check-row">
                <input type="checkbox" checked={msDone} onChange={(e) => setMsDone(e.target.checked)} />
                <span>Mark this milestone as completed</span>
              </label>
              <div className="sr-modal-foot">
                <button type="button" className="btn btn-ghost btn-sm" onClick={closeModal}>Cancel</button>
                <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
                  {busy ? 'Saving...' : 'Save Milestone'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Modal 2: Exam Date, Prep Start Date & SPOM Slot Dates */}
      {modal === 'settings' && (
        <div className="sr-modal-backdrop" role="dialog" aria-modal="true" aria-label="Mission settings" onClick={closeModal}>
          <div className="sr-modal card" onClick={(e) => e.stopPropagation()}>
            <div className="sr-modal-head">
              <div>
                <span className="sr-mission-kicker">Mission Settings</span>
                <h4 className="sr-modal-title">Exam Schedule &amp; Preparation Window</h4>
              </div>
              <button type="button" className="sr-micro-btn sr-micro-btn--icon" aria-label="Close" onClick={closeModal}>
                <IconClose style={{ width: 16, height: 16 }} />
              </button>
            </div>

            <form className="sr-modal-form" onSubmit={handleSaveSettings}>
              <div className={`sr-modal-group${focusSection === 'ca' ? ' is-focused' : ''}`}>
                <strong className="sr-modal-group-title">CA Final Attempt (ICAI Fixed Dates)</strong>
                <div className="sr-editor-grid">
                  <label className="sr-field">
                    <span>Attempt (May / Nov only)</span>
                    <select className="select" value={attemptDraft} onChange={(e) => setAttemptDraft(e.target.value)}>
                      {attempts.map((a) => (
                        <option key={a.label} value={a.label}>
                          {a.label} · {a.status === 'official' ? 'Official timetable' : 'Tentative'}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="sr-field">
                    <span>Target Group</span>
                    <select className="select" value={groupDraft} onChange={(e) => setGroupDraft(e.target.value)}>
                      <option value="both">Both Groups (I &amp; II)</option>
                      <option value="group_1">Group I (Papers 1–3)</option>
                      <option value="group_2">Group II (Papers 4–6)</option>
                    </select>
                  </label>
                </div>
                <p className="sr-meta-note" style={{ margin: 0 }}>
                  {selectedAttemptSpec?.status === 'official'
                    ? `Auto-filled from ICAI's official ${attemptDraft} timetable: starts ${groupDraft === 'group_2' ? '09/05/2027' : '03/05/2027'} at 2:00 PM IST.`
                    : 'CA Final runs twice a year (May & November). Exact dates update when ICAI publishes them.'}
                </p>
              </div>

              <div className={`sr-modal-group${focusSection === 'prep' ? ' is-focused' : ''}`}>
                <strong className="sr-modal-group-title">Preparation Start Date</strong>
                <label className="sr-field">
                  <span>Start Date (dd/mm/yyyy · time elapsed bar only)</span>
                  <input
                    type="date"
                    className="input"
                    lang="en-IN"
                    value={prepStartDraft}
                    onChange={(e) => setPrepStartDraft(e.target.value)}
                  />
                </label>
                <div className="sr-reset-row">
                  <span className="sr-meta-note" style={{ margin: 0 }}>
                    {mp.milestones_are_custom ? 'Custom milestone schedule active.' : 'Using recommended backwards schedule.'}
                  </span>
                  {confirmReset ? (
                    <span className="sr-form-btns">
                      <button type="button" className="btn btn-danger btn-sm" disabled={busy} onClick={handleReset}>
                        Confirm Reset
                      </button>
                      <button type="button" className="btn btn-ghost btn-sm" onClick={() => setConfirmReset(false)}>
                        Cancel
                      </button>
                    </span>
                  ) : (
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => setConfirmReset(true)}>
                      <IconReset style={{ width: 13, height: 13 }} />
                      Reset Milestones
                    </button>
                  )}
                </div>
              </div>

              {spomModules.length > 0 && (
                <div className={`sr-modal-group${focusSection === 'spom' ? ' is-focused' : ''}`}>
                  <strong className="sr-modal-group-title">SPOM Slot-Booked Dates (Any Date)</strong>
                  <div className="sr-editor-grid">
                    {spomModules.map((mod) => (
                      <label key={mod.code} className="sr-field">
                        <span>{mod.short_label} ({mod.code === 'LAW_SPOM' ? 'Law' : 'SCPM'})</span>
                        <input
                          type="date"
                          className="input"
                          lang="en-IN"
                          value={spomDrafts[mod.code] || ''}
                          onChange={(e) => setSpomDrafts((prev) => ({ ...prev, [mod.code]: e.target.value }))}
                        />
                      </label>
                    ))}
                  </div>
                  <p className="sr-meta-note" style={{ margin: 0 }}>
                    Daily on-demand CBTs via spmt.icai.org after 40 LMS hours (100 marks · 3h · 50% pass · no negative marking).
                  </p>
                </div>
              )}

              <div className="sr-modal-foot">
                <button type="button" className="btn btn-ghost btn-sm" onClick={closeModal}>Cancel</button>
                <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
                  {busy ? 'Saving...' : 'Save Settings'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Modal 3: Official ICAI Timetable */}
      {modal === 'timetable' && papers.length > 0 && (
        <div className="sr-modal-backdrop" role="dialog" aria-modal="true" aria-label="Official ICAI Timetable" onClick={closeModal}>
          <div className="sr-modal sr-modal--wide card" onClick={(e) => e.stopPropagation()}>
            <div className="sr-modal-head">
              <div>
                <span className="sr-mission-kicker">Official ICAI Timetable</span>
                <h4 className="sr-modal-title">CA Final {effectiveAttempt} · {GROUP_SHORT[effectiveGroup] || 'Both Groups'}</h4>
              </div>
              <button type="button" className="sr-micro-btn sr-micro-btn--icon" aria-label="Close" onClick={closeModal}>
                <IconClose style={{ width: 16, height: 16 }} />
              </button>
            </div>
            <div className="sr-timetable-scroll">
              <table className="sr-timetable-table">
                <thead>
                  <tr>
                    <th>Paper</th>
                    <th>Subject</th>
                    <th>Group</th>
                    <th>Date</th>
                    <th>Time (IST)</th>
                  </tr>
                </thead>
                <tbody>
                  {papers.map((p) => (
                    <tr key={p.code}>
                      <td><strong>P{p.paper_number}</strong></td>
                      <td>{p.name}</td>
                      <td style={{ whiteSpace: 'nowrap' }}>{p.group === 'group_1' ? 'Group I' : 'Group II'}</td>
                      <td style={{ whiteSpace: 'nowrap' }}>{fmtDateIN(p.date)}</td>
                      <td style={{ whiteSpace: 'nowrap' }}>
                        {fmtTime12h(p.start_time_ist)}–{fmtTime12h(p.end_time_ist)} ({p.duration_hours}h)
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {appWin && (
              <p className="sr-meta-note" style={{ margin: '10px 0 0' }}>
                Exam form: {fmtDateIN(appWin.start)} to {fmtDateIN(appWin.last_without_late_fee)} (without late fee)
                {' · '}Late fee till {fmtDateIN(appWin.last_with_late_fee)}
                {' · '}Corrections {fmtDateIN(appWin.correction_start)}–{fmtDateIN(appWin.correction_end)}.
                {' '}Verify updates on icai.org.
              </p>
            )}
          </div>
        </div>
      )}
    </>
  );
}
