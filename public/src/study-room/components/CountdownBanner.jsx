import React, { useState, useEffect } from 'react';
import { fmtDateIN, fmtMinutes, fmtNumIN, pad2 } from '../utils.js';
import { IconCalendar, IconEdit, IconCheck } from '../icons.jsx';

function computeLiveParts(examDateIso) {
  if (!examDateIso) return null;
  const target = new Date(`${examDateIso}T09:00:00+05:30`).getTime();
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

export default function CountdownBanner({ examDate, targetAttempt, streaks, stats, onSaveExamDate }) {
  const [live, setLive] = useState(() => computeLiveParts(examDate));
  const [editing, setEditing] = useState(false);
  const [dateDraft, setDateDraft] = useState(examDate || '');
  const [attemptDraft, setAttemptDraft] = useState(targetAttempt || 'May 2027');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setDateDraft(examDate || '');
    setAttemptDraft(targetAttempt || 'May 2027');
    setLive(computeLiveParts(examDate));
    if (!examDate) return undefined;
    const id = setInterval(() => setLive(computeLiveParts(examDate)), 1000);
    return () => clearInterval(id);
  }, [examDate, targetAttempt]);

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      await onSaveExamDate(dateDraft, attemptDraft);
      setEditing(false);
    } finally {
      setSaving(false);
    }
  };

  const st = streaks || {};
  const sm = stats || {};

  return (
    <div className="sr-hero card">
      <div className="sr-hero-top">
        <div className="sr-countdown-block">
          <div className="pl-kicker">
            <IconCalendar style={{ width: 13, height: 13, verticalAlign: '-2px', marginRight: 6 }} />
            CA Final Exam Countdown{examDate ? ` · ${fmtDateIN(examDate)}` : ''}
            {targetAttempt ? ` · ${targetAttempt}` : ''}
          </div>
          {live ? (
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
          ) : (
            <p className="sr-muted" style={{ margin: '8px 0 0' }}>
              Set your target CA Final exam date to start the live countdown.
            </p>
          )}
        </div>

        <div className="sr-hero-actions">
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => setEditing((v) => !v)}
          >
            <IconEdit style={{ width: 14, height: 14 }} />
            {examDate ? 'Edit Date' : 'Set Exam Date'}
          </button>
        </div>
      </div>

      {editing && (
        <form className="sr-inline-form" onSubmit={handleSave}>
          <label className="sr-field">
            <span>Exam Date</span>
            <input
              type="date"
              className="input"
              value={dateDraft}
              onChange={(e) => setDateDraft(e.target.value)}
            />
          </label>
          <label className="sr-field">
            <span>Attempt</span>
            <select className="select" value={attemptDraft} onChange={(e) => setAttemptDraft(e.target.value)}>
              <option value="May 2027">May 2027</option>
              <option value="Sep 2027">Sep 2027</option>
              <option value="Nov 2027">Nov 2027</option>
              <option value="Jan 2028">Jan 2028</option>
              <option value="May 2028">May 2028</option>
            </select>
          </label>
          <div className="sr-form-btns">
            <button type="submit" className="btn btn-primary btn-sm" disabled={saving}>
              <IconCheck style={{ width: 14, height: 14 }} />
              {saving ? 'Saving...' : 'Save'}
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditing(false)}>Cancel</button>
          </div>
        </form>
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
