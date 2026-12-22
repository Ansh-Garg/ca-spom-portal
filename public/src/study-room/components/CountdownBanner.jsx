import React, { useState, useEffect } from 'react';
import { fmtDateIN, fmtMinutes, fmtNumIN, pad2 } from '../utils.js';
import { IconCalendar, IconEdit, IconCheck } from '../icons.jsx';

const GROUP_LABELS = {
  both: 'Both Groups (I & II)',
  group_1: 'Group I (Papers 1–3)',
  group_2: 'Group II (Papers 4–6)',
};

const FALLBACK_ATTEMPTS = [
  { label: 'May 2027', status: 'official', papers: [] },
  { label: 'Nov 2027', status: 'tentative', papers: [] },
  { label: 'May 2028', status: 'tentative', papers: [] },
  { label: 'Nov 2028', status: 'tentative', papers: [] },
];

function computeLiveParts(examDateIso, startTimeIst = '14:00') {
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
    minutes: Math.floor((absSec % 3600) / 60),
    seconds: absSec % 60,
  };
}

function fmtTime12h(hhmm) {
  if (!hhmm || !/^\d{2}:\d{2}$/.test(hhmm)) return hhmm || '';
  const [hStr, mStr] = hhmm.split(':');
  let h = Number(hStr);
  const ampm = h >= 12 ? 'PM' : 'AM';
  h = h % 12 || 12;
  return `${h}:${mStr} ${ampm}`;
}

export default function CountdownBanner({
  examDate,
  targetAttempt,
  icaiSchedule,
  streaks,
  stats,
  onSaveCaFinalSchedule,
  onSaveSpomDate,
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

  const [live, setLive] = useState(() => computeLiveParts(effectiveDate, effectiveTime));
  const [editing, setEditing] = useState(false);
  const [attemptDraft, setAttemptDraft] = useState(effectiveAttempt || 'May 2027');
  const [groupDraft, setGroupDraft] = useState(effectiveGroup);
  const [showTimetable, setShowTimetable] = useState(false);
  const [saving, setSaving] = useState(false);

  // Local SPOM date editing state
  const [editingSpom, setEditingSpom] = useState(null);
  const [spomDraft, setSpomDraft] = useState('');
  const [spomBusy, setSpomBusy] = useState(false);

  useEffect(() => {
    setAttemptDraft(effectiveAttempt || 'May 2027');
    setGroupDraft(effectiveGroup);
    setLive(computeLiveParts(effectiveDate, effectiveTime));
    if (!effectiveDate) return undefined;
    const id = setInterval(() => setLive(computeLiveParts(effectiveDate, effectiveTime)), 1000);
    return () => clearInterval(id);
  }, [effectiveDate, effectiveTime, effectiveAttempt, effectiveGroup]);

  const handleSaveCaFinal = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      await onSaveCaFinalSchedule(attemptDraft, groupDraft);
      setEditing(false);
    } finally {
      setSaving(false);
    }
  };

  const openSpomEdit = (mod) => {
    setEditingSpom(mod.code);
    setSpomDraft(mod.booked_date || '');
  };

  const handleSaveSpom = async (e, code) => {
    e.preventDefault();
    setSpomBusy(true);
    try {
      await onSaveSpomDate(code, spomDraft);
      setEditingSpom(null);
    } finally {
      setSpomBusy(false);
    }
  };

  const selectedAttemptSpec = attempts.find((a) => a.label === attemptDraft);
  const st = streaks || {};
  const sm = stats || {};
  const isOfficial = ca.status === 'official';
  const isTentative = ca.status === 'tentative';

  return (
    <div className="sr-hero card">
      <div className="sr-hero-top">
        <div className="sr-countdown-block">
          <div className="sr-hero-badges">
            <span className="pl-kicker">
              <IconCalendar style={{ width: 13, height: 13, verticalAlign: '-2px', marginRight: 6 }} />
              CA Final Attempt
              {effectiveAttempt ? ` · ${effectiveAttempt}` : ''}
              {effectiveAttempt ? ` · ${GROUP_LABELS[effectiveGroup] || 'Both Groups'}` : ''}
            </span>
            {isOfficial && <span className="badge badge-success">Official ICAI Timetable</span>}
            {isTentative && <span className="badge badge-warning">Tentative · Dates awaited</span>}
          </div>

          {live ? (
            <>
              <div className="sr-countdown-grid" aria-live="off">
                <div className="sr-cd-unit">
                  <strong>{fmtNumIN(live.days)}</strong>
                  <span>{live.isPast ? 'Days past' : 'Days'}</span>
                </div>
                <div className="sr-cd-unit">
                  <strong>{pad2(live.hours)}</strong>
                  <span>Hours</span>
                </div>
                <div className="sr-cd-unit">
                  <strong>{pad2(live.minutes)}</strong>
                  <span>Mins</span>
                </div>
                <div className="sr-cd-unit">
                  <strong>{pad2(live.seconds)}</strong>
                  <span>Secs</span>
                </div>
              </div>
              <p className="sr-meta-note">
                Starts {fmtDateIN(effectiveDate)} at {fmtTime12h(effectiveTime)} IST
                {papers.length > 0 ? ` (${papers[0].code} Paper ${papers[0].paper_number})` : ''}.
                {' '}{ca.source_note || 'Verify latest schedule on icai.org.'}
              </p>
            </>
          ) : isTentative ? (
            <p className="sr-countdown-placeholder">
              Official ICAI exam dates for <strong>{effectiveAttempt}</strong> are not yet released.
              CA Final exams are held twice a year (May and November); verify announcements on icai.org.
            </p>
          ) : (
            <p className="sr-countdown-placeholder">
              Select your CA Final attempt (May or November). ICAI fixes the paper dates automatically.
            </p>
          )}

          {sched.legacy_attempt_notice && (
            <p className="sr-meta-note sr-meta-note--warn">{sched.legacy_attempt_notice}</p>
          )}
        </div>

        <div className="sr-hero-actions">
          {papers.length > 0 && (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => setShowTimetable((v) => !v)}
              aria-expanded={showTimetable}
            >
              {showTimetable ? 'Hide Timetable' : `View ${effectiveAttempt} Timetable`}
            </button>
          )}
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => setEditing((v) => !v)}
          >
            <IconEdit style={{ width: 14, height: 14 }} />
            {effectiveAttempt ? 'Change Attempt' : 'Select Attempt'}
          </button>
        </div>
      </div>

      {editing && (
        <form className="sr-inline-form" onSubmit={handleSaveCaFinal}>
          <label className="sr-field">
            <span>CA Final Attempt (ICAI fixed dates)</span>
            <select className="select" value={attemptDraft} onChange={(e) => setAttemptDraft(e.target.value)}>
              {attempts.map((a) => (
                <option key={a.label} value={a.label}>
                  {a.label} · {a.status === 'official' ? 'Official ICAI timetable' : 'Tentative (dates awaited)'}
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
          <div className="sr-form-btns">
            <button type="submit" className="btn btn-primary btn-sm" disabled={saving}>
              <IconCheck style={{ width: 14, height: 14 }} />
              {saving ? 'Saving...' : 'Save Attempt'}
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditing(false)}>Cancel</button>
          </div>
          <p className="sr-meta-note sr-field--wide" style={{ margin: 0 }}>
            {selectedAttemptSpec?.status === 'official'
              ? `Dates auto-filled from ICAI's official ${attemptDraft} timetable (no manual date needed).`
              : 'CA Final runs twice yearly (May & November). Exact dates will update when ICAI publishes them.'}
          </p>
        </form>
      )}

      {showTimetable && papers.length > 0 && (
        <div className="sr-timetable-wrap">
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
                    <td>{p.group === 'group_1' ? 'Group I' : 'Group II'}</td>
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
            <p className="sr-meta-note" style={{ margin: '8px 0 0' }}>
              Exam form: {fmtDateIN(appWin.start)} to {fmtDateIN(appWin.last_without_late_fee)} (without late fee)
              {' · '}Late fee till {fmtDateIN(appWin.last_with_late_fee)}
              {' · '}Corrections {fmtDateIN(appWin.correction_start)}–{fmtDateIN(appWin.correction_end)}.
              {' '}Verify updates on icai.org.
            </p>
          )}
        </div>
      )}

      {spomModules.length > 0 && (
        <div className="sr-spom-strip">
          <div className="sr-spom-strip-head">
            <span className="pl-kicker">SPOM Slot-Booked Exam Dates</span>
            <span className="sr-meta-note" style={{ margin: 0 }}>
              On-demand daily CBTs via spmt.icai.org after 40 LMS hours (100 marks · 3h · 50% pass · no negative marking)
            </span>
          </div>
          <div className="sr-spom-grid">
            {spomModules.map((mod) => {
              const isEd = editingSpom === mod.code;
              const cd = mod.countdown || {};
              return (
                <div key={mod.code} className="sr-spom-card">
                  <div className="sr-spom-card-top">
                    <div>
                      <strong>{mod.short_label}</strong>
                      <div className="sr-spom-sub">{mod.name}</div>
                    </div>
                    {!isEd && (
                      <button type="button" className="btn btn-ghost btn-sm" onClick={() => openSpomEdit(mod)}>
                        <IconEdit style={{ width: 13, height: 13 }} />
                        {mod.booked_date ? 'Edit' : 'Set Date'}
                      </button>
                    )}
                  </div>

                  {isEd ? (
                    <form className="sr-spom-form" onSubmit={(e) => handleSaveSpom(e, mod.code)}>
                      <input
                        type="date"
                        className="input"
                        lang="en-IN"
                        aria-label={`${mod.short_label} booked date`}
                        value={spomDraft}
                        onChange={(e) => setSpomDraft(e.target.value)}
                      />
                      <button type="submit" className="btn btn-primary btn-sm" disabled={spomBusy}>
                        Save
                      </button>
                      {mod.booked_date && (
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          disabled={spomBusy}
                          onClick={async () => {
                            setSpomBusy(true);
                            try {
                              await onSaveSpomDate(mod.code, '');
                              setEditingSpom(null);
                            } finally {
                              setSpomBusy(false);
                            }
                          }}
                        >
                          Clear
                        </button>
                      )}
                      <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditingSpom(null)}>
                        Cancel
                      </button>
                    </form>
                  ) : mod.booked_date ? (
                    <div className="sr-spom-val">
                      <span>{fmtDateIN(mod.booked_date)}</span>
                      <span className={`badge ${cd.is_past ? 'badge-warning' : 'badge-info'}`}>
                        {cd.is_past ? `${fmtNumIN(cd.days)}d ago` : `${fmtNumIN(cd.days)}d left`}
                      </span>
                    </div>
                  ) : (
                    <div className="sr-meta-note" style={{ margin: 0 }}>
                      Not booked yet · enter your booked slot date
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      <div className="sr-kpi-row">
        <div className="sr-kpi">
          <span className="sr-kpi-label">Study Streak</span>
          <strong className="sr-kpi-val">{fmtNumIN(st.current_streak || 0)}d</strong>
          <span className="sr-kpi-sub">Best {fmtNumIN(st.longest_streak || 0)}d</span>
        </div>
        <div className="sr-kpi">
          <span className="sr-kpi-label">Focus Today</span>
          <strong className="sr-kpi-val">{fmtMinutes(sm.today_focus_minutes || 0)}</strong>
          <span className="sr-kpi-sub">{fmtNumIN(sm.today_focus_sessions || 0)} {(sm.today_focus_sessions || 0) === 1 ? 'session' : 'sessions'}</span>
        </div>
        <div className="sr-kpi">
          <span className="sr-kpi-label">Daily Targets</span>
          <strong className="sr-kpi-val">{fmtNumIN(sm.today_targets_done || 0)} / {fmtNumIN(sm.today_targets_total || 0)}</strong>
          <span className="sr-kpi-sub">Completed today</span>
        </div>
        <div className="sr-kpi">
          <span className="sr-kpi-label">Revisions Due</span>
          <strong className="sr-kpi-val">{fmtNumIN(sm.revisions_due_today || 0)}</strong>
          <span className="sr-kpi-sub">Scheduled items</span>
        </div>
      </div>
    </div>
  );
}
