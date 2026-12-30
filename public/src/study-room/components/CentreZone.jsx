import React, { useState, useEffect, useMemo, useRef, memo } from 'react';
import { SUBJECT_LABEL_MAP, getActiveSubjectOptions, getChaptersForSubject, pad2 } from '../utils.js';
import {
  getNotificationPermission,
  playChime,
  playStartBeep,
  playTick,
  requestNotificationPermission,
  sendBrowserNotification,
  setWakeLock,
  unlockAudio,
} from '../audio.js';
import { QUOTE_TAGS, STUDY_QUOTES } from '../quotes.js';
import { chapterMetaKey } from '../storage.js';
import SearchableCombobox from './SearchableCombobox.jsx';
import {
  IconCopy,
  IconNote,
  IconPause,
  IconPin,
  IconPlay,
  IconPlus,
  IconRefresh,
  IconReset,
  IconSettings,
  IconSkip,
  IconTrash,
  IconVolume,
  IconVolumeOff,
} from '../icons.jsx';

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
  meta,
  dbChapters = [],
  checklist = [],
  nextAction = null,
  timerApiRef = null,
  onRunNextAction,
  onLogSession,
  onSaveSettings,
  onUpdateMeta,
  onOpenScratchpad,
  onNotify,
}) {
  const activeSubjects = useMemo(() => getActiveSubjectOptions(personalization), [personalization]);
  const durations = settings?.pomo_durations || { focus: 25, short_break: 5, long_break: 15 };
  const startBeepOn = settings?.start_beep_enabled !== false;
  const completeChimeOn = settings?.complete_chime_enabled !== false;
  const timerPrefs = meta?.timer_prefs || {};
  const autoStartNext = Boolean(timerPrefs.auto_start_next);
  const tickOn = Boolean(timerPrefs.tick_enabled);
  const wakeLockOn = Boolean(timerPrefs.wake_lock_enabled);
  const notifyOn = Boolean(timerPrefs.notify_enabled);

  const saved = useMemo(() => readRunState(), []);
  const [mode, setMode] = useState(saved?.mode || 'focus');
  const [subjectCode, setSubjectCode] = useState(() => {
    const c = saved?.subjectCode;
    return activeSubjects.some((s) => s.code === c) ? c : (activeSubjects[0]?.code || 'FR');
  });
  const [chapterLabel, setChapterLabel] = useState(saved?.chapterLabel || '');
  const [running, setRunning] = useState(Boolean(saved?.running && saved?.endAt && saved.endAt > Date.now()));
  const [endAt, setEndAt] = useState(saved?.endAt || null);
  const [customSec, setCustomSec] = useState(null);
  const [remainingSec, setRemainingSec] = useState(() => {
    if (saved?.running && saved?.endAt) return Math.max(0, Math.ceil((saved.endAt - Date.now()) / 1000));
    if (typeof saved?.remainingSec === 'number' && saved.remainingSec > 0) return saved.remainingSec;
    return Number(durations[saved?.mode || 'focus'] || 25) * 60;
  });

  // Popovers (all hidden until needed -> clean editorial canvas)
  const [gearOpen, setGearOpen] = useState(false);
  const [queueOpen, setQueueOpen] = useState(false);
  const [quoteAddOpen, setQuoteAddOpen] = useState(false);
  const [qText, setQText] = useState('');
  const [qAuthor, setQAuthor] = useState('');
  const [qTag, setQTag] = useState('Custom');
  const [quoteLocalIdx, setQuoteLocalIdx] = useState(Number(settings?.quote_index || 0));

  const sessionCuePlayedRef = useRef(Boolean(saved?.cuePlayed));
  const wasPausedMidSessionRef = useRef(Boolean(saved?.pausedMid));
  const gearRef = useRef(null);
  const queueRef = useRef(null);

  useEffect(() => {
    if (!gearOpen && !queueOpen) return undefined;
    const onDoc = (e) => {
      if (gearOpen && gearRef.current && !gearRef.current.contains(e.target)) setGearOpen(false);
      if (queueOpen && queueRef.current && !queueRef.current.contains(e.target)) setQueueOpen(false);
    };
    document.addEventListener('mousedown', onDoc);
    return () => document.removeEventListener('mousedown', onDoc);
  }, [gearOpen, queueOpen]);

  useEffect(() => {
    if (!activeSubjects.some((s) => s.code === subjectCode)) {
      setSubjectCode(activeSubjects[0]?.code || 'FR');
      setChapterLabel('');
    }
  }, [activeSubjects, subjectCode]);

  // Subject combobox options with logged-hour summaries from chapter_meta
  const subjectOptions = useMemo(() => {
    const chMeta = meta?.chapter_meta || {};
    return activeSubjects.map((s) => {
      const prefix = `${s.code.toUpperCase()}::`;
      let logged = 0;
      let target = 0;
      Object.entries(chMeta).forEach(([k, v]) => {
        if (k.startsWith(prefix)) {
          logged += Number(v?.logged_hours || 0);
          target += Number(v?.target_hours || 0);
        }
      });
      return {
        value: s.code,
        label: s.label,
        sublabel: s.name,
        meta: target > 0 ? `${logged.toFixed(1)}/${target}h` : (logged > 0 ? `${logged.toFixed(1)}h` : ''),
      };
    });
  }, [activeSubjects, meta?.chapter_meta]);

  // Chapter combobox options combining DB chapters + checklist + user custom chapters
  const chapterOptions = useMemo(() => {
    const base = getChaptersForSubject(subjectCode, dbChapters, checklist);
    const custom = Array.isArray(meta?.custom_chapters?.[subjectCode]) ? meta.custom_chapters[subjectCode] : [];
    const seen = new Set(base.map((c) => c.name.toLowerCase()));
    const merged = [...base];
    custom.forEach((c) => {
      if (c?.name && !seen.has(c.name.toLowerCase())) {
        seen.add(c.name.toLowerCase());
        merged.push(c);
      }
    });
    const chMeta = meta?.chapter_meta || {};
    return merged.map((ch) => {
      const cm = chMeta[chapterMetaKey(subjectCode, ch.name)] || {};
      const logged = Number(cm.logged_hours || 0);
      const target = Number(cm.target_hours || 0);
      return {
        value: ch.name,
        label: ch.name,
        sublabel: cm.status || undefined,
        badge: cm.priority ? `P-${cm.priority}` : undefined,
        meta: target > 0 ? `${logged.toFixed(1)}/${target}h` : (logged > 0 ? `${logged.toFixed(1)}h` : ''),
      };
    });
  }, [dbChapters, checklist, subjectCode, meta?.custom_chapters, meta?.chapter_meta]);

  const baseTotalSec = Math.max(60, Number(durations[mode] || 25) * 60);
  const totalSec = customSec || baseTotalSec;

  useEffect(() => {
    if (!running && !wasPausedMidSessionRef.current && !customSec) {
      setRemainingSec(baseTotalSec);
    }
  }, [baseTotalSec, running, customSec]);

  useEffect(() => {
    setWakeLock(running && wakeLockOn);
    return () => { if (running) setWakeLock(false); };
  }, [running, wakeLockOn]);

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

  useEffect(() => {
    if (!running) return undefined;
    const origTitle = 'PrepLedger · Study Room';
    document.title = `${pad2(remainingSec / 60)}:${pad2(remainingSec % 60)} · ${SUBJECT_LABEL_MAP[subjectCode] || subjectCode}`;
    return () => { document.title = origTitle; };
  }, [running, remainingSec, subjectCode]);

  const completeBlock = async (completedMode) => {
    const elapsedMin = Math.max(1, Math.round((totalSec - remainingSec) / 60) || Number(durations[completedMode] || 25));
    setRunning(false);
    setEndAt(null);
    setCustomSec(null);
    sessionCuePlayedRef.current = false;
    wasPausedMidSessionRef.current = false;
    if (completeChimeOn && timerPrefs.end_chime_enabled !== false) playChime('timer');
    if (notifyOn || getNotificationPermission() === 'granted') {
      sendBrowserNotification(
        completedMode === 'focus' ? 'Focus session complete' : 'Break complete',
        completedMode === 'focus'
          ? `${elapsedMin}m logged · ${SUBJECT_LABEL_MAP[subjectCode] || subjectCode}${chapterLabel ? ` · ${chapterLabel}` : ''}`
          : 'Ready for next focus block.',
      );
    }

    // Increment local chapter logged hours + optional queue advance
    if (completedMode === 'focus' && onUpdateMeta) {
      onUpdateMeta((cur) => {
        const nextMeta = { ...cur };
        if (chapterLabel) {
          const k = chapterMetaKey(subjectCode, chapterLabel);
          const prev = cur.chapter_meta?.[k] || {};
          nextMeta.chapter_meta = {
            ...cur.chapter_meta,
            [k]: {
              ...prev,
              logged_hours: Number((Number(prev.logged_hours || 0) + elapsedMin / 60).toFixed(2)),
              status: prev.status && prev.status !== 'Not Started' ? prev.status : 'In Progress',
            },
          };
        }
        return nextMeta;
      });
    }

    try {
      await onLogSession({
        subject_code: subjectCode,
        mode: completedMode,
        duration_minutes: elapsedMin,
      });
    } catch (e) {}

    // Advance queue if present and completing a focus block
    const queue = Array.isArray(meta?.session_queue) ? meta.session_queue : [];
    if (completedMode === 'focus' && queue.length > 0 && !autoStartNext) {
      onNotify?.(`Logged ${elapsedMin}m · ${SUBJECT_LABEL_MAP[subjectCode] || subjectCode}`, 'success');
    }

    const nextMode = completedMode === 'focus' ? 'short_break' : 'focus';
    const nextSec = Math.max(60, Number(durations[nextMode] || 5) * 60);
    setMode(nextMode);
    setRemainingSec(nextSec);
    if (autoStartNext) {
      setEndAt(Date.now() + nextSec * 1000);
      setRunning(true);
    }
  };

  useEffect(() => {
    if (!running || !endAt) return undefined;
    let lastInt = remainingSec;
    const id = setInterval(() => {
      const left = Math.max(0, Math.ceil((endAt - Date.now()) / 1000));
      if (left !== lastInt) {
        lastInt = left;
        if (tickOn && left > 0 && mode === 'focus') playTick();
        setRemainingSec(left);
      }
      if (left <= 0) {
        clearInterval(id);
        completeBlock(mode);
      }
    }, 500);
    return () => clearInterval(id);
  }, [running, endAt, mode, tickOn]);

  const switchMode = (next) => {
    setRunning(false);
    setEndAt(null);
    setCustomSec(null);
    sessionCuePlayedRef.current = false;
    wasPausedMidSessionRef.current = false;
    setMode(next);
    setRemainingSec(Math.max(60, Number(durations[next] || 25) * 60));
  };

  const handleStartPause = () => {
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
    setCustomSec(null);
    sessionCuePlayedRef.current = false;
    wasPausedMidSessionRef.current = false;
    setRemainingSec(baseTotalSec);
  };

  const nudgeMinutes = (deltaMin) => {
    if (running) return;
    const next = Math.max(60, Math.min(180 * 60, remainingSec + deltaMin * 60));
    setRemainingSec(next);
    setCustomSec(Math.max(totalSec, next));
  };

  const handleClockWheel = (e) => {
    if (running) return;
    e.preventDefault();
    nudgeMinutes(e.deltaY < 0 ? 1 : -1);
  };

  const handleAddCustomChapter = (name) => {
    onUpdateMeta?.((cur) => {
      const existing = Array.isArray(cur.custom_chapters?.[subjectCode]) ? cur.custom_chapters[subjectCode] : [];
      if (existing.some((c) => c.name.toLowerCase() === name.toLowerCase())) return cur;
      return {
        ...cur,
        custom_chapters: {
          ...cur.custom_chapters,
          [subjectCode]: [...existing, { code: `${subjectCode}_C_${Date.now()}`, name }],
        },
      };
    });
    setChapterLabel(name);
    onNotify?.(`Added chapter: ${name}`, 'success');
  };

  // Expose imperative controls for Command Palette & global keyboard shortcuts
  useEffect(() => {
    if (!timerApiRef) return;
    timerApiRef.current = {
      startPause: handleStartPause,
      reset: handleReset,
      complete: () => completeBlock(mode),
      setMode: switchMode,
      selectSubject: (code) => {
        if (activeSubjects.some((s) => s.code === code)) {
          setSubjectCode(code);
          setChapterLabel('');
        }
      },
      selectChapter: (code, name) => {
        if (activeSubjects.some((s) => s.code === code)) {
          setSubjectCode(code);
          setChapterLabel(name || '');
        }
      },
      getContext: () => ({ subjectCode, chapterLabel, mode, running }),
    };
  });

  // Session Queue helpers
  const queue = Array.isArray(meta?.session_queue) ? meta.session_queue : [];
  const nextQueued = queue[0] || null;

  const enqueueCurrent = () => {
    onUpdateMeta?.((cur) => ({
      ...cur,
      session_queue: [
        ...(cur.session_queue || []),
        {
          id: `q_${Date.now()}`,
          subject_code: subjectCode,
          chapter: chapterLabel,
          duration_min: Number(durations.focus || 25),
        },
      ],
    }));
    onNotify?.('Added to session queue', 'info');
  };

  const loadQueued = (item) => {
    if (activeSubjects.some((s) => s.code === item.subject_code)) {
      setSubjectCode(item.subject_code);
      setChapterLabel(item.chapter || '');
    }
    if (!running) {
      const sec = Math.max(60, Number(item.duration_min || 25) * 60);
      setMode('focus');
      setCustomSec(sec);
      setRemainingSec(sec);
    }
    onUpdateMeta?.((cur) => ({
      ...cur,
      session_queue: (cur.session_queue || []).filter((q) => q.id !== item.id),
    }));
    setQueueOpen(false);
  };

  const moveQueued = (idx, dir) => {
    const tgt = idx + dir;
    if (tgt < 0 || tgt >= queue.length) return;
    onUpdateMeta?.((cur) => {
      const arr = [...(cur.session_queue || [])];
      const [item] = arr.splice(idx, 1);
      arr.splice(tgt, 0, item);
      return { ...cur, session_queue: arr };
    });
  };

  // Quotes (pinned + custom + tag filter)
  const pinnedSet = useMemo(() => new Set(meta?.pinned_quotes || []), [meta?.pinned_quotes]);
  const selectedTag = meta?.ui_prefs?.selected_quote_tag || 'All';
  const allQuotes = useMemo(() => {
    const custom = (meta?.custom_quotes || []).map((q) => ({ ...q, tag: q.tag || 'Custom' }));
    return [...STUDY_QUOTES, ...custom];
  }, [meta?.custom_quotes]);

  const filteredQuotes = useMemo(() => {
    if (selectedTag === 'All') return allQuotes;
    if (selectedTag === 'Pinned') return allQuotes.filter((q) => pinnedSet.has(q.text));
    return allQuotes.filter((q) => q.tag === selectedTag);
  }, [allQuotes, selectedTag, pinnedSet]);

  const activeQuotes = filteredQuotes.length ? filteredQuotes : allQuotes;
  const quote = activeQuotes[Math.abs(quoteLocalIdx) % activeQuotes.length] || STUDY_QUOTES[0];
  const isPinned = pinnedSet.has(quote.text);

  const nextQuote = () => {
    const nxt = (quoteLocalIdx + 1) % activeQuotes.length;
    setQuoteLocalIdx(nxt);
    onSaveSettings({ quote_index: nxt });
  };

  const togglePinQuote = () => {
    onUpdateMeta?.((cur) => {
      const set = new Set(cur.pinned_quotes || []);
      if (set.has(quote.text)) set.delete(quote.text);
      else set.add(quote.text);
      return { ...cur, pinned_quotes: Array.from(set) };
    });
  };

  const copyQuote = async () => {
    try {
      await navigator.clipboard.writeText(`“${quote.text}” — ${quote.author}`);
      onNotify?.('Quote copied', 'info');
    } catch (e) {}
  };

  const saveCustomQuote = (e) => {
    e.preventDefault();
    if (qText.trim().length < 4) return;
    onUpdateMeta?.((cur) => ({
      ...cur,
      custom_quotes: [...(cur.custom_quotes || []), { text: qText.trim(), author: qAuthor.trim() || 'Me', tag: qTag }],
    }));
    setQText('');
    setQAuthor('');
    setQuoteAddOpen(false);
    onNotify?.('Custom quote added', 'success');
  };

  const updateTimerPref = (patch) => {
    onUpdateMeta?.((cur) => ({
      ...cur,
      timer_prefs: { ...cur.timer_prefs, ...patch },
    }));
  };

  const toggleNotify = async () => {
    if (!notifyOn) {
      const perm = await requestNotificationPermission();
      updateTimerPref({ notify_enabled: perm === 'granted' });
      if (perm !== 'granted') onNotify?.('Notifications blocked by browser', 'warning');
    } else {
      updateTimerPref({ notify_enabled: false });
    }
  };

  const pct = Math.max(0, Math.min(100, ((totalSec - remainingSec) / totalSec) * 100));
  const r = 112;
  const circ = 2 * Math.PI * r;
  const dashOffset = circ - (pct / 100) * circ;
  const isPaused = !running && wasPausedMidSessionRef.current && remainingSec > 0 && remainingSec < totalSec;

  return (
    <main className="sr-zone sr-zone-centre" aria-label="Pomodoro Focus Environment">
      {/* Compact Searchable Subject & Chapter Context Comboboxes */}
      <div className="sr-focus-context">
        <SearchableCombobox
          id="sr-subject-combo"
          label="Study subject"
          value={subjectCode}
          options={subjectOptions}
          placeholder="Search subject..."
          onChange={(val) => {
            setSubjectCode(val);
            setChapterLabel('');
          }}
          className="sr-combo--subj"
        />
        <SearchableCombobox
          id="sr-chapter-combo"
          label="Study chapter"
          value={chapterLabel}
          options={chapterOptions}
          allowEmpty
          emptyLabel="All chapters"
          placeholder="Search or add chapter..."
          onChange={setChapterLabel}
          onAddNew={handleAddCustomChapter}
          className="sr-combo--chap"
        />
      </div>

      {/* Mode Switcher + Hidden Timer Gear */}
      <div className="sr-centre-stage">
        <div className="sr-stage-top">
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

          <div className="sr-pop-anchor" ref={gearRef}>
            <button
              type="button"
              className="sr-micro-btn sr-micro-btn--icon sr-hover-subtle"
              aria-label="Timer options"
              title="Timer options"
              onClick={() => setGearOpen((v) => !v)}
            >
              <IconSettings style={{ width: 14, height: 14 }} />
            </button>
            {gearOpen && (
              <div className="sr-popover card" role="dialog" aria-label="Timer settings">
                <div className="sr-pop-title">Timer Options</div>
                <div className="sr-pop-durs">
                  {[
                    ['focus', 'Focus'],
                    ['short_break', 'Short'],
                    ['long_break', 'Long'],
                  ].map(([k, lbl]) => (
                    <label key={k} className="sr-field">
                      <span>{lbl} (m)</span>
                      <input
                        type="number"
                        className="input sr-pop-num"
                        min={1}
                        max={180}
                        value={durations[k] || 25}
                        onChange={(e) => {
                          const val = Math.max(1, Math.min(180, Number(e.target.value) || 1));
                          onSaveSettings({ pomo_durations: { ...durations, [k]: val } });
                        }}
                      />
                    </label>
                  ))}
                </div>
                <label className="sr-check-row">
                  <input type="checkbox" checked={startBeepOn} onChange={() => { unlockAudio(); onSaveSettings({ start_beep_enabled: !startBeepOn }); }} />
                  <span>Start beep cue</span>
                </label>
                <label className="sr-check-row">
                  <input type="checkbox" checked={completeChimeOn} onChange={() => { unlockAudio(); onSaveSettings({ complete_chime_enabled: !completeChimeOn }); }} />
                  <span>End phase chime</span>
                </label>
                <label className="sr-check-row">
                  <input type="checkbox" checked={tickOn} onChange={() => { unlockAudio(); updateTimerPref({ tick_enabled: !tickOn }); }} />
                  <span>Gentle tick sound</span>
                </label>
                <label className="sr-check-row">
                  <input type="checkbox" checked={autoStartNext} onChange={() => updateTimerPref({ auto_start_next: !autoStartNext })} />
                  <span>Auto-start next phase</span>
                </label>
                <label className="sr-check-row">
                  <input type="checkbox" checked={wakeLockOn} onChange={() => updateTimerPref({ wake_lock_enabled: !wakeLockOn })} />
                  <span>Keep screen awake</span>
                </label>
                <label className="sr-check-row">
                  <input type="checkbox" checked={notifyOn} onChange={toggleNotify} />
                  <span>Desktop notifications</span>
                </label>
              </div>
            )}
          </div>
        </div>

        {/* Large Minimalist Pomodoro Clock (wheel nudge + hover -5m/+5m chips) */}
        <div
          className={`sr-clock-wrap${!running ? ' is-adjustable' : ''}`}
          onWheel={handleClockWheel}
          title={running ? '' : 'Scroll to adjust minutes'}
        >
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
            {!running && (
              <div className="sr-nudge-chips">
                <button type="button" className="sr-nudge-btn" onClick={() => nudgeMinutes(-5)}>-5m</button>
                <button type="button" className="sr-nudge-btn" onClick={() => nudgeMinutes(5)}>+5m</button>
              </div>
            )}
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

        {/* Compact Beep + Scratchpad row */}
        <div className="sr-sub-controls">
          <button
            type="button"
            className={`sr-beep-toggle ${startBeepOn ? 'is-on' : ''}`}
            aria-pressed={startBeepOn}
            onClick={() => { unlockAudio(); onSaveSettings({ start_beep_enabled: !startBeepOn }); }}
            title="Starting beep cue (synced)"
          >
            {startBeepOn ? <IconVolume style={{ width: 13, height: 13 }} /> : <IconVolumeOff style={{ width: 13, height: 13 }} />}
            <span>Beep: {startBeepOn ? 'On' : 'Off'}</span>
          </button>
          {onOpenScratchpad && (
            <button
              type="button"
              className="sr-beep-toggle"
              onClick={onOpenScratchpad}
              title="Open session scratchpad"
            >
              <IconNote style={{ width: 13, height: 13 }} />
              <span>Notes{meta?.scratchpad_notes?.length ? ` (${meta.scratchpad_notes.length})` : ''}</span>
            </button>
          )}
        </div>

        {/* Session Queue / Up Next minimal pill (click to reorder or swap) */}
        <div className="sr-pop-anchor" ref={queueRef}>
          {nextQueued ? (
            <button
              type="button"
              className="sr-next-chip"
              onClick={() => setQueueOpen((v) => !v)}
              title="Manage session queue"
            >
              <span className="sr-next-chip-tag">Up Next</span>
              <span className="sr-next-chip-txt">
                {SUBJECT_LABEL_MAP[nextQueued.subject_code] || nextQueued.subject_code}
                {nextQueued.chapter ? ` · ${nextQueued.chapter}` : ''} ({nextQueued.duration_min}m)
              </span>
            </button>
          ) : nextAction && onRunNextAction ? (
            <button
              type="button"
              className="sr-next-chip"
              onClick={() => onRunNextAction(nextAction)}
              title={`${nextAction.action_label}: ${nextAction.title} (${nextAction.reason})`}
            >
              <span className="sr-next-chip-tag">Next</span>
              <span className="sr-next-chip-txt">{String(nextAction.title || '').replace(/\s*\([^)]*\)\s*/g, ' ').trim()}</span>
              {nextAction.reason && (
                <span style={{ fontSize: '11px', color: 'var(--ds-text-muted)', whiteSpace: 'nowrap', flexShrink: 0 }}>
                  {String(nextAction.reason).replace(/\baccuracy\b/i, 'acc')}
                </span>
              )}
            </button>
          ) : (
            <button type="button" className="sr-micro-btn sr-hover-subtle" onClick={enqueueCurrent}>
              <IconPlus style={{ width: 12, height: 12 }} />
              <span>Queue block</span>
            </button>
          )}

          {queueOpen && (
            <div className="sr-popover sr-popover--wide card" role="dialog" aria-label="Session queue">
              <div className="sr-pop-head">
                <span className="sr-pop-title">Session Queue</span>
                <button type="button" className="sr-micro-btn sr-micro-btn--outline" onClick={enqueueCurrent}>
                  <IconPlus style={{ width: 11, height: 11 }} />
                  <span>Add current</span>
                </button>
              </div>
              {queue.length === 0 ? (
                <div className="sr-cal-empty">Queue empty</div>
              ) : (
                <div className="sr-queue-list">
                  {queue.map((item, idx) => (
                    <div key={item.id} className="sr-queue-row">
                      <button type="button" className="sr-queue-load" onClick={() => loadQueued(item)}>
                        <strong>{SUBJECT_LABEL_MAP[item.subject_code] || item.subject_code}</strong>
                        <span>{item.chapter || 'All chapters'} · {item.duration_min}m</span>
                      </button>
                      <div className="sr-queue-btns">
                        <button type="button" className="sr-ev-act-btn" onClick={() => moveQueued(idx, -1)} aria-label="Move up">↑</button>
                        <button type="button" className="sr-ev-act-btn" onClick={() => moveQueued(idx, 1)} aria-label="Move down">↓</button>
                        <button
                          type="button"
                          className="sr-ev-act-btn is-del"
                          onClick={() => onUpdateMeta?.((cur) => ({ ...cur, session_queue: (cur.session_queue || []).filter((q) => q.id !== item.id) }))}
                          aria-label="Remove"
                        >
                          <IconTrash style={{ width: 11, height: 11 }} />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Subtle Motivational Quote with hover-only Pin / Copy / Filter / Add */}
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
          <span className="sr-quote-hover-actions">
            <button
              type="button"
              className={`sr-micro-btn sr-micro-btn--icon${isPinned ? ' is-pinned' : ''}`}
              aria-label={isPinned ? 'Unpin quote' : 'Pin quote'}
              title={isPinned ? 'Unpin quote' : 'Pin quote'}
              onClick={togglePinQuote}
            >
              <IconPin style={{ width: 12, height: 12 }} />
            </button>
            <button
              type="button"
              className="sr-micro-btn sr-micro-btn--icon"
              aria-label="Copy quote"
              title="Copy quote"
              onClick={copyQuote}
            >
              <IconCopy style={{ width: 12, height: 12 }} />
            </button>
            <select
              className="sr-quote-tag-sel"
              aria-label="Filter quote tag"
              value={selectedTag}
              onChange={(e) => {
                setQuoteLocalIdx(0);
                onUpdateMeta?.((cur) => ({ ...cur, ui_prefs: { ...cur.ui_prefs, selected_quote_tag: e.target.value } }));
              }}
            >
              {QUOTE_TAGS.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
            <button
              type="button"
              className="sr-micro-btn sr-micro-btn--icon"
              aria-label="Add custom quote"
              title="Add custom quote"
              onClick={() => setQuoteAddOpen((v) => !v)}
            >
              <IconPlus style={{ width: 12, height: 12 }} />
            </button>
          </span>
        </div>

        {quoteAddOpen && (
          <form className="sr-quote-add-form" onSubmit={saveCustomQuote}>
            <input type="text" className="input" placeholder="Quote text..." value={qText} onChange={(e) => setQText(e.target.value)} required minLength={4} />
            <div className="sr-quote-add-row">
              <input type="text" className="input" placeholder="Author" value={qAuthor} onChange={(e) => setQAuthor(e.target.value)} />
              <select className="select" value={qTag} onChange={(e) => setQTag(e.target.value)}>
                {QUOTE_TAGS.filter((t) => t !== 'All' && t !== 'Pinned').map((t) => <option key={t} value={t}>{t}</option>)}
              </select>
              <button type="submit" className="btn btn-primary btn-sm">Save</button>
            </div>
          </form>
        )}
      </footer>
    </main>
  );
}

export default memo(CentreZone);
