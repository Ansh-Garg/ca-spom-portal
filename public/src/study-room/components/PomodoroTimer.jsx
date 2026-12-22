import React, { useState, useEffect, useMemo } from 'react';
import { SUBJECT_OPTIONS, SUBJECT_LABEL_MAP, pad2, fmtMinutes } from '../utils.js';
import { playChime, sendBrowserNotification } from '../audio.js';
import { IconPlay, IconPause, IconReset, IconSkip, IconVolume, IconVolumeOff } from '../icons.jsx';

const TIMER_KEY = 'pl_sr_pomodoro_v1';

const MODE_LABELS = {
  focus: 'Focus Block',
  short_break: 'Short Break',
  long_break: 'Long Break',
};

function readTimerState() {
  try {
    const raw = localStorage.getItem(TIMER_KEY);
    if (!raw) return null;
    return JSON.parse(raw);
  } catch (e) {
    return null;
  }
}

function writeTimerState(state) {
  try {
    localStorage.setItem(TIMER_KEY, JSON.stringify(state));
  } catch (e) {}
}

export default function PomodoroTimer({ targets = [], sessions = [], onLogSession }) {
  const saved = useMemo(() => readTimerState(), []);
  const [durations, setDurations] = useState(saved?.durations || { focus: 25, short_break: 5, long_break: 15 });
  const [mode, setMode] = useState(saved?.mode || 'focus');
  const [subjectCode, setSubjectCode] = useState(saved?.subjectCode || 'FR');
  const [targetId, setTargetId] = useState(saved?.targetId || '');
  const [soundOn, setSoundOn] = useState(saved?.soundOn !== false);
  const [running, setRunning] = useState(Boolean(saved?.running && saved?.endAt && saved.endAt > Date.now()));
  const [endAt, setEndAt] = useState(saved?.endAt || null);
  const [remainingSec, setRemainingSec] = useState(() => {
    if (saved?.running && saved?.endAt) {
      return Math.max(0, Math.ceil((saved.endAt - Date.now()) / 1000));
    }
    if (typeof saved?.remainingSec === 'number') return saved.remainingSec;
    return (saved?.durations?.focus || 25) * 60;
  });

  const totalSec = Math.max(60, Number(durations[mode] || 25) * 60);
  const pct = Math.max(0, Math.min(100, ((totalSec - remainingSec) / totalSec) * 100));
  const r = 82;
  const circ = 2 * Math.PI * r;
  const dashOffset = circ - (pct / 100) * circ;

  useEffect(() => {
    writeTimerState({ durations, mode, subjectCode, targetId, soundOn, running, endAt, remainingSec });
  }, [durations, mode, subjectCode, targetId, soundOn, running, endAt, remainingSec]);

  const completeBlock = async (completedMode) => {
    setRunning(false);
    setEndAt(null);
    if (soundOn) playChime('timer');
    sendBrowserNotification(
      completedMode === 'focus' ? 'Focus session complete' : 'Break complete',
      completedMode === 'focus'
        ? `Logged ${durations.focus} minutes for ${SUBJECT_LABEL_MAP[subjectCode] || subjectCode}.`
        : 'Ready to start your next focus block.'
    );
    try {
      await onLogSession({
        subject_code: subjectCode,
        mode: completedMode,
        duration_minutes: Math.max(1, Number(durations[completedMode] || 25)),
        target_id: targetId ? Number(targetId) : null,
      });
    } catch (e) {}
    const nextMode = completedMode === 'focus' ? 'short_break' : 'focus';
    setMode(nextMode);
    setRemainingSec(Math.max(60, Number(durations[nextMode] || 5) * 60));
  };

  useEffect(() => {
    if (!running || !endAt) return undefined;
    const id = setInterval(() => {
      const left = Math.max(0, Math.ceil((endAt - Date.now()) / 1000));
      setRemainingSec(left);
      if (left <= 0) {
        clearInterval(id);
        completeBlock(mode);
      }
    }, 500);
    return () => clearInterval(id);
  }, [running, endAt, mode]);

  const switchMode = (next) => {
    setRunning(false);
    setEndAt(null);
    setMode(next);
    setRemainingSec(Math.max(60, Number(durations[next] || 25) * 60));
  };

  const handleStartPause = () => {
    if (running) {
      setRunning(false);
      setEndAt(null);
    } else {
      const secs = remainingSec > 0 ? remainingSec : totalSec;
      setRemainingSec(secs);
      setEndAt(Date.now() + secs * 1000);
      setRunning(true);
    }
  };

  const handleReset = () => {
    setRunning(false);
    setEndAt(null);
    setRemainingSec(totalSec);
  };

  const updateDuration = (k, val) => {
    const num = Math.max(1, Math.min(180, Number(val) || 1));
    setDurations((prev) => ({ ...prev, [k]: num }));
    if (k === mode && !running) {
      setRemainingSec(num * 60);
    }
  };

  const pendingTargets = targets.filter((t) => t.status === 'pending');
  const recentFocus = sessions.filter((s) => s.mode === 'focus').slice(0, 6);

  return (
    <div className="card sr-panel">
      <div className="sr-panel-head">
        <div>
          <h3 className="sr-panel-title">Pomodoro Timer</h3>
          <p className="sr-muted">Completed focus blocks are saved to your study streak and subject minutes.</p>
        </div>
        <button
          type="button"
          className="btn btn-ghost btn-sm sr-icon-btn"
          aria-label={soundOn ? 'Mute timer chime' : 'Enable timer chime'}
          onClick={() => setSoundOn((v) => !v)}
        >
          {soundOn ? <IconVolume /> : <IconVolumeOff />}
        </button>
      </div>

      <div className="sr-seg" role="tablist" aria-label="Timer mode">
        {['focus', 'short_break', 'long_break'].map((m) => (
          <button
            key={m}
            type="button"
            role="tab"
            aria-selected={mode === m}
            className={`sr-seg-btn ${mode === m ? 'is-active' : ''}`}
            onClick={() => switchMode(m)}
          >
            {MODE_LABELS[m]}
          </button>
        ))}
      </div>

      <div className="sr-pomo-center">
        <svg width="200" height="200" viewBox="0 0 200 200" className="sr-pomo-ring" aria-hidden="true">
          <circle cx="100" cy="100" r={r} fill="none" stroke="var(--ds-surface-2)" strokeWidth="10" />
          <circle
            cx="100"
            cy="100"
            r={r}
            fill="none"
            stroke={mode === 'focus' ? 'var(--ds-primary)' : 'var(--ds-success)'}
            strokeWidth="10"
            strokeLinecap="round"
            strokeDasharray={circ}
            strokeDashoffset={dashOffset}
            transform="rotate(-90 100 100)"
            style={{ transition: 'stroke-dashoffset 300ms linear' }}
          />
          <text x="100" y="96" textAnchor="middle" fill="var(--ds-text)" fontSize="34" fontWeight="800" style={{ fontVariantNumeric: 'tabular-nums' }}>
            {pad2(remainingSec / 60)}:{pad2(remainingSec % 60)}
          </text>
          <text x="100" y="122" textAnchor="middle" fill="var(--ds-text-muted)" fontSize="12" fontWeight="600">
            {MODE_LABELS[mode]}
          </text>
        </svg>

        <div className="sr-pomo-controls">
          <button type="button" className="btn btn-primary" onClick={handleStartPause}>
            {running ? <IconPause /> : <IconPlay />}
            {running ? 'Pause' : 'Start'}
          </button>
          <button type="button" className="btn btn-secondary btn-sm" onClick={handleReset} aria-label="Reset timer">
            <IconReset />
            Reset
          </button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => completeBlock(mode)} aria-label="Complete and skip block">
            <IconSkip />
            Complete
          </button>
        </div>
      </div>

      <div className="sr-editor-grid">
        <label className="sr-field">
          <span>Subject</span>
          <select className="select" value={subjectCode} onChange={(e) => setSubjectCode(e.target.value)}>
            {SUBJECT_OPTIONS.map((s) => (
              <option key={s.code} value={s.code}>{s.label}</option>
            ))}
          </select>
        </label>
        <label className="sr-field">
          <span>Linked Target (optional)</span>
          <select className="select" value={targetId} onChange={(e) => setTargetId(e.target.value)}>
            <option value="">None</option>
            {pendingTargets.map((t) => (
              <option key={t.id} value={t.id}>{t.title}</option>
            ))}
          </select>
        </label>
        <label className="sr-field">
          <span>Focus (min)</span>
          <input type="number" className="input" min={1} max={180} value={durations.focus} onChange={(e) => updateDuration('focus', e.target.value)} />
        </label>
        <label className="sr-field">
          <span>Short / Long Break</span>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6 }}>
            <input type="number" className="input" min={1} max={60} aria-label="Short break minutes" value={durations.short_break} onChange={(e) => updateDuration('short_break', e.target.value)} />
            <input type="number" className="input" min={1} max={60} aria-label="Long break minutes" value={durations.long_break} onChange={(e) => updateDuration('long_break', e.target.value)} />
          </div>
        </label>
      </div>

      {recentFocus.length > 0 && (
        <div className="sr-sublist">
          <div className="pl-kicker" style={{ marginBottom: 6 }}>Recent Focus Sessions</div>
          {recentFocus.map((s) => (
            <div key={s.id} className="sr-session-row">
              <span className="badge badge-info">{SUBJECT_LABEL_MAP[s.subject_code] || s.subject_code}</span>
              <span>{fmtMinutes(s.duration_minutes)}</span>
              <span className="sr-muted">{s.session_date}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
