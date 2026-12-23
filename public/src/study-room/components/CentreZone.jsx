import React, { useState, useEffect, useMemo, useRef, memo } from 'react';
import { SUBJECT_LABEL_MAP, getActiveSubjectOptions, pad2 } from '../utils.js';
import { playChime, playStartBeep, sendBrowserNotification, unlockAudio } from '../audio.js';
import { STUDY_QUOTES } from '../quotes.js';
import { IconPause, IconPlay, IconRefresh, IconReset, IconSkip, IconVolume, IconVolumeOff } from '../icons.jsx';

const TIMER_KEY = 'pl_sr_pomodoro_run_v2';

const MODE_LABELS = {
  focus: 'Focus',
  short_break: 'Short Break',
  long_break: 'Long Break',
};

function readRunState() {
  try {
    const raw = localStorage.getItem(TIMER_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch (e) {
    return null;
  }
}

function writeRunState(state) {
  try {
    localStorage.setItem(TIMER_KEY, JSON.stringify(state));
  } catch (e) {}
}

function CentreZone({
  personalization,
  settings,
  dbChapters = [],
  checklist = [],
  nextAction = null,
  onRunNextAction,
  onLogSession,
  onSaveSettings,
}) {
  const activeSubjects = useMemo(() => getActiveSubjectOptions(personalization), [personalization]);
  const durations = settings?.pomo_durations || { focus: 25, short_break: 5, long_break: 15 };
  const startBeepOn = settings?.start_beep_enabled !== false;
  const completeChimeOn = settings?.complete_chime_enabled !== false;
  const quoteIndex = Number(settings?.quote_index || 0) % STUDY_QUOTES.length;

  const saved = useMemo(() => readRunState(), []);
  const [mode, setMode] = useState(saved?.mode || 'focus');
  const [subjectCode, setSubjectCode] = useState(() => {
    const c = saved?.subjectCode;
    return activeSubjects.some((s) => s.code === c) ? c : (activeSubjects[0]?.code || 'FR');
  });
  const [chapterLabel, setChapterLabel] = useState(saved?.chapterLabel || '');
  const [running, setRunning] = useState(Boolean(saved?.running && saved?.endAt && saved.endAt > Date.now()));
  const [endAt, setEndAt] = useState(saved?.endAt || null);
  const [remainingSec, setRemainingSec] = useState(() => {
    if (saved?.running && saved?.endAt) return Math.max(0, Math.ceil((saved.endAt - Date.now()) / 1000));
    if (typeof saved?.remainingSec === 'number' && saved.remainingSec > 0) return saved.remainingSec;
    return Number(durations[saved?.mode || 'focus'] || 25) * 60;
  });

  // Tracks whether the current focus session already played its one-time initiation beep
  const sessionCuePlayedRef = useRef(Boolean(saved?.cuePlayed));
  const wasPausedMidSessionRef = useRef(Boolean(saved?.pausedMid));

  // Keep subjectCode strictly inside user's personalized active subjects
  useEffect(() => {
    if (!activeSubjects.some((s) => s.code === subjectCode)) {
      const fallback = activeSubjects[0]?.code || 'FR';
      setSubjectCode(fallback);
      setChapterLabel('');
    }
  }, [activeSubjects, subjectCode]);

  // Dependent chapter list filtered exclusively for the selected subject
  const chapterOptions = useMemo(() => {
    const names = [];
    const seen = new Set();
    const push = (t) => {
      const s = String(t || '').trim();
      if (s && !seen.has(s.toLowerCase())) {
        seen.add(s.toLowerCase());
        names.push(s);
      }
    };
    const subMatch = subjectCode.toUpperCase();
    dbChapters.forEach((ch) => {
      const setCode = String(ch.set_name || '').toUpperCase();
      if (
        (subMatch === 'LAW_SPOM' && setCode === 'A') ||
        (subMatch === 'SCPM_SPOM' && setCode === 'B') ||
        setCode === subMatch ||
        String(ch.code || '').toUpperCase().startsWith(`${subMatch}_`)
      ) {
        push(ch.name);
      }
    });
    checklist.forEach((c) => {
      if (String(c.subject_code || '').toUpperCase() === subMatch && c.status !== 'revised') {
        push(c.title);
      }
    });
    return names;
  }, [dbChapters, checklist, subjectCode]);

  const totalSec = Math.max(60, Number(durations[mode] || 25) * 60);

  // Sync remainingSec when user updates Pomodoro durations in Settings (only if idle at full duration)
  useEffect(() => {
    if (!running && !wasPausedMidSessionRef.current) {
      setRemainingSec(totalSec);
    }
  }, [totalSec, running]);

  // Persist ONLY on discrete state transitions (0 localStorage writes per tick while running!)
  useEffect(() => {
    writeRunState({
      mode,
      subjectCode,
      chapterLabel,
      running,
      endAt,
      remainingSec: running ? null : remainingSec,
      cuePlayed: sessionCuePlayedRef.current,
      pausedMid: wasPausedMidSessionRef.current,
    });
  }, [mode, subjectCode, chapterLabel, running, endAt]);

  // Also persist exact paused second when user hits pause
  useEffect(() => {
    if (!running && wasPausedMidSessionRef.current) {
      writeRunState({
        mode,
        subjectCode,
        chapterLabel,
        running: false,
        endAt: null,
        remainingSec,
        cuePlayed: sessionCuePlayedRef.current,
        pausedMid: true,
      });
    }
  }, [running, remainingSec]);

  // Reflect active countdown in tab title when running; restore cleanly on pause/unmount
  useEffect(() => {
    if (!running) return undefined;
    const origTitle = 'PrepLedger · Study Room';
    document.title = `${pad2(remainingSec / 60)}:${pad2(remainingSec % 60)} · ${SUBJECT_LABEL_MAP[subjectCode] || subjectCode}`;
    return () => { document.title = origTitle; };
  }, [running, remainingSec, subjectCode]);

  const completeBlock = async (completedMode) => {
    setRunning(false);
    setEndAt(null);
    sessionCuePlayedRef.current = false;
    wasPausedMidSessionRef.current = false;
    if (completeChimeOn) playChime('timer');
    sendBrowserNotification(
      completedMode === 'focus' ? 'Focus session complete' : 'Break complete',
      completedMode === 'focus'
        ? `${durations.focus}m logged · ${SUBJECT_LABEL_MAP[subjectCode] || subjectCode}`
        : 'Ready for next focus block.'
    );
    try {
      await onLogSession({
        subject_code: subjectCode,
        mode: completedMode,
        duration_minutes: Math.max(1, Number(durations[completedMode] || 25)),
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
      // Avoid redundant React state commits when the integer second has not changed
      setRemainingSec((prev) => (prev === left ? prev : left));
      if (left <= 0) {
        clearInterval(id);
        completeBlock(mode);
      }
    }, 500);
    return () => clearInterval(id);
  }, [running, endAt, mode]);

  const switchMode = (next) => {
    // Switching modes never plays sound
    setRunning(false);
    setEndAt(null);
    sessionCuePlayedRef.current = false;
    wasPausedMidSessionRef.current = false;
    setMode(next);
    setRemainingSec(Math.max(60, Number(durations[next] || 25) * 60));
  };

  const handleStartPause = () => {
    // Unlock audio context strictly inside user click gesture
    unlockAudio();
    if (running) {
      setRunning(false);
      setEndAt(null);
      wasPausedMidSessionRef.current = true;
    } else {
      const isFreshInitiation = !wasPausedMidSessionRef.current && !sessionCuePlayedRef.current;
      if (isFreshInitiation && mode === 'focus' && startBeepOn) {
        playStartBeep();
        sessionCuePlayedRef.current = true;
      }
      wasPausedMidSessionRef.current = false;
      const secs = remainingSec > 0 ? remainingSec : totalSec;
      setRemainingSec(secs);
      setEndAt(Date.now() + secs * 1000);
      setRunning(true);
    }
  };

  const handleReset = () => {
    setRunning(false);
    setEndAt(null);
    sessionCuePlayedRef.current = false;
    wasPausedMidSessionRef.current = false;
    setRemainingSec(totalSec);
  };

  const toggleStartBeep = () => {
    unlockAudio();
    const next = !startBeepOn;
    onSaveSettings({ start_beep_enabled: next });
  };

  const nextQuote = () => {
    const nxt = (quoteIndex + 1) % STUDY_QUOTES.length;
    onSaveSettings({ quote_index: nxt });
  };

  const pct = Math.max(0, Math.min(100, ((totalSec - remainingSec) / totalSec) * 100));
  const r = 112;
  const circ = 2 * Math.PI * r;
  const dashOffset = circ - (pct / 100) * circ;
  const quote = STUDY_QUOTES[quoteIndex];
  const isPaused = !running && wasPausedMidSessionRef.current && remainingSec > 0 && remainingSec < totalSec;

  return (
    <main className="sr-zone sr-zone-centre" aria-label="Pomodoro Focus Environment">
      {/* Compact Dependent Subject & Chapter Context */}
      <div className="sr-focus-context">
        <select
          className="select sr-ctx-select"
          aria-label="Study subject"
          value={subjectCode}
          onChange={(e) => {
            setSubjectCode(e.target.value);
            setChapterLabel('');
          }}
        >
          {activeSubjects.map((s) => (
            <option key={s.code} value={s.code}>{s.label}</option>
          ))}
        </select>
        {chapterOptions.length > 0 && (
          <select
            className="select sr-ctx-select sr-ctx-select--chapter"
            aria-label="Study chapter"
            value={chapterLabel}
            onChange={(e) => setChapterLabel(e.target.value)}
          >
            <option value="">All chapters</option>
            {chapterOptions.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
        )}
      </div>

      {/* Mode Switcher */}
      <div className="sr-centre-stage">
        <div className="sr-seg sr-seg--calm" role="tablist" aria-label="Timer mode">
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

        {/* Large Minimalist Pomodoro Clock */}
        <div className="sr-clock-wrap">
          <svg width="260" height="260" viewBox="0 0 260 260" className="sr-clock-svg" aria-hidden="true">
            <circle cx="130" cy="130" r={r} fill="none" stroke="var(--ds-surface-2)" strokeWidth="6" />
            <circle
              cx="130"
              cy="130"
              r={r}
              fill="none"
              stroke={mode === 'focus' ? 'var(--ds-text)' : 'var(--ds-bronze)'}
              strokeWidth="6"
              strokeLinecap="round"
              strokeDasharray={circ}
              strokeDashoffset={dashOffset}
              transform="rotate(-90 130 130)"
              style={{ transition: 'stroke-dashoffset 280ms linear' }}
            />
          </svg>
          <div className="sr-clock-readout">
            <strong className="sr-clock-time" aria-live="off">
              {pad2(remainingSec / 60)}:{pad2(remainingSec % 60)}
            </strong>
            <span className="sr-clock-sub">
              {SUBJECT_LABEL_MAP[subjectCode] || subjectCode}
              {chapterLabel ? ` · ${chapterLabel}` : ''}
            </span>
          </div>
        </div>

        {/* Clean Primary Controls */}
        <div className="sr-pomo-controls">
          <button type="button" className="btn btn-primary sr-pomo-primary" onClick={handleStartPause}>
            {running ? <IconPause style={{ width: 15, height: 15 }} /> : <IconPlay style={{ width: 15, height: 15 }} />}
            <span>{running ? 'Pause' : (isPaused ? 'Resume' : 'Start')}</span>
          </button>
          <button type="button" className="btn btn-secondary btn-sm" onClick={handleReset} aria-label="Reset timer">
            <IconReset style={{ width: 14, height: 14 }} />
            <span>Reset</span>
          </button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => completeBlock(mode)} aria-label="Complete session">
            <IconSkip style={{ width: 14, height: 14 }} />
            <span>Complete</span>
          </button>
        </div>

        {/* Compact Server-Synced Start Beep Control */}
        <button
          type="button"
          className={`sr-beep-toggle ${startBeepOn ? 'is-on' : ''}`}
          aria-pressed={startBeepOn}
          onClick={toggleStartBeep}
          title="Starting beep cue (synced)"
        >
          {startBeepOn ? <IconVolume style={{ width: 13, height: 13 }} /> : <IconVolumeOff style={{ width: 13, height: 13 }} />}
          <span>Start beep: {startBeepOn ? 'On' : 'Off'}</span>
        </button>

        {/* Single unified recommendation from question_state / attempt_events / revisions */}
        {nextAction && onRunNextAction && (
          <button
            type="button"
            className="sr-next-chip"
            onClick={() => onRunNextAction(nextAction)}
            title={`${nextAction.action_label}: ${nextAction.title} (${nextAction.reason})`}
          >
            <span className="sr-next-chip-tag">Next</span>
            <span className="sr-next-chip-txt">{nextAction.title} · {nextAction.reason}</span>
          </button>
        )}
      </div>

      {/* Subtle Motivational Quote */}
      <footer className="sr-quote">
        <p className="sr-quote-text">&ldquo;{quote.text}&rdquo;</p>
        <div className="sr-quote-foot">
          <span className="sr-quote-author">{quote.author}</span>
          <button
            type="button"
            className="sr-micro-btn sr-micro-btn--icon"
            aria-label="Next quote"
            title="Next quote"
            onClick={nextQuote}
          >
            <IconRefresh style={{ width: 12, height: 12 }} />
          </button>
        </div>
      </footer>
    </main>
  );
}

export default memo(CentreZone);
