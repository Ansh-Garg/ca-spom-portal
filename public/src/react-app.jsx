import React, { useState, useEffect, useMemo, useRef } from 'react';
import { createRoot } from 'react-dom/client';

const fmtIN = (n) => {
  try {
    return Number(n || 0).toLocaleString('en-IN');
  } catch (e) {
    return String(n || 0);
  }
};

const stageLabelForPaper = (paperNumber) => {
  const p = Number(paperNumber || 0);
  if (p >= 100) return 'Stage 1 · SPOM Qualification';
  if (p >= 1 && p <= 3) return 'Stage 2 · CA Final Group I';
  if (p >= 4 && p <= 6) return 'Stage 3 · CA Final Group II';
  return 'CA Final';
};

/* =========================================================================
   1. PROGRESS RING (SVG animated ring for Daily Goal & Countdown)
   ========================================================================= */
function ProgressRing({ value = 0, max = 100, size = 64, stroke = 6, label, sublabel }) {
  const pct = max > 0 ? Math.max(0, Math.min(100, (value / max) * 100)) : 0;
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const offset = c - (pct / 100) * c;
  return (
    <div style={{ display: 'inline-flex', alignItems: 'center', gap: '12px' }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true" style={{ flexShrink: 0 }}>
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke="var(--ds-surface-2)"
          strokeWidth={stroke}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke="var(--ds-primary)"
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={offset}
          transform={`rotate(-90 ${size / 2} ${size / 2})`}
          style={{ transition: 'stroke-dashoffset 280ms ease' }}
        />
        <text
          x="50%"
          y="50%"
          dominantBaseline="central"
          textAnchor="middle"
          fill="var(--ds-text)"
          fontSize="12"
          fontWeight="700"
        >
          {Math.round(pct)}%
        </text>
      </svg>
      <div>
        {label && <div style={{ fontSize: '18px', fontWeight: 800, fontVariantNumeric: 'tabular-nums' }}>{label}</div>}
        {sublabel && <div style={{ fontSize: '12px', color: 'var(--ds-text-muted)' }}>{sublabel}</div>}
      </div>
    </div>
  );
}

/* =========================================================================
   2. DASHBOARD COMMAND CENTRE
   ========================================================================= */
function DashboardCommandCentre({ data, subject }) {
  const s = data || {};
  const tp = s.today_plan || null;
  const sp = s.study_plan || {};
  const rd = s.readiness_estimate || {};
  const ch = s.cohorts || {};
  const hv = s.heatmap_view || { mode: 'full', window_days: 90, label: 'Last 90 Days' };
  const subj = subject || { id: 1, name: 'Corporate & Economic Laws (SPOM Set A)', paper_number: 101 };
  const stageTag = stageLabelForPaper(subj.paper_number);

  const countdownText = useMemo(() => {
    if (sp.days_left === null || sp.days_left === undefined) return 'Set exam date in Settings';
    if (sp.days_left < 0) return 'Exam window passed';
    if (sp.days_left === 0) return 'Exam Day';
    return `${fmtIN(sp.days_left)} days left`;
  }, [sp.days_left]);

  const heatCells = useMemo(() => {
    if (hv.mode === 'empty' || hv.mode === 'countdown') return [];
    const wDays = Math.max(1, Math.min(90, Number(hv.window_days || 90)));
    const today = new Date();
    const out = [];
    for (let i = wDays - 1; i >= 0; i -= 1) {
      const dt = new Date(today.getTime() - i * 86400000).toISOString().slice(0, 10);
      const cnt = s.heatmap?.[dt] || 0;
      const lvl = cnt === 0 ? 0 : cnt < 5 ? 1 : cnt < 15 ? 2 : 3;
      out.push({ dt, cnt, lvl });
    }
    return out;
  }, [hv.mode, hv.window_days, s.heatmap]);

  const showAch = s.preferences?.prefs?.achievements !== false;
  const weakList = (s.weak_chapters || []).slice(0, 3);

  return (
    <div className="pl-react-enter">
      {/* Stage & Syllabus Track Bar */}
      <div className="card syllabus-track-bar" style={{ marginBottom: 'var(--ds-space-4)' }}>
        <div className="card-body" style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '12px' }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '8px' }}>
            <span className="badge badge-info">{stageTag}</span>
            <strong style={{ fontSize: '15px' }}>{subj.name}</strong>
          </div>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => window.plReact.openSyllabusHub()}
          >
            Browse All 8 Papers
          </button>
        </div>
      </div>

      {/* Today's Plan Hero Card */}
      {tp && (
        <div className="ui-card pl-today-card" style={{ marginBottom: '16px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px' }}>
            <div>
              <div className="pl-kicker">Today's Focus &middot; {subj.name}</div>
              <div style={{ fontSize: '20px', fontWeight: 800, letterSpacing: '-0.01em', marginTop: '2px', fontVariantNumeric: 'tabular-nums' }}>
                {fmtIN(tp.done_today)} / {fmtIN(tp.daily_target)} questions completed
              </div>
            </div>
            <button
              type="button"
              className="ui-btn ui-btn--primary"
              onClick={() => window.plFeatures?.startTodaySession?.()}
            >
              Start Today's Session &rarr;
            </button>
          </div>
          {(tp.blocks || []).length > 0 && (
            <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginTop: '12px' }}>
              {tp.blocks.map((b, i) => (
                <span key={i} className="ui-badge">{b.label}: {fmtIN(b.count)} (~{fmtIN(b.est_minutes)}m)</span>
              ))}
            </div>
          )}
          {tp.diagnosis && tp.diagnosis.sample_size > 0 && (
            <div style={{ marginTop: '10px', fontSize: '13px', color: 'var(--ds-text-muted)', lineHeight: 1.5 }}>
              <strong>Diagnosis:</strong> {tp.diagnosis.label} — {tp.diagnosis.evidence} <em>{tp.diagnosis.action}</em>
            </div>
          )}
          {(tp.needle_movers || []).length > 0 && (
            <div style={{ marginTop: '10px', fontSize: '13px', display: 'flex', gap: '6px', flexWrap: 'wrap', alignItems: 'center' }}>
              <strong>High-yield next:</strong>
              {tp.needle_movers.map((m, idx) => (
                <span key={idx} className="ui-badge">{m.chapter} (+~{m.expected_marks_gain}m / {m.est_hours}h)</span>
              ))}
            </div>
          )}
          {tp.exam_day_mode && tp.exam_day_plan && (
            <div style={{ marginTop: '10px', padding: '10px 12px', borderRadius: 'var(--rad-md)', background: 'var(--ds-warning-bg)', fontSize: '13px' }}>
              <strong>Exam-Day Mode ({fmtIN(tp.exam_day_plan.days_left ?? 0)}d left):</strong> {tp.exam_day_plan.focus}
            </div>
          )}
        </div>
      )}

      {/* Quick Actions */}
      <div className="pl-quick-bar">
        <div className="pl-quick-group">
          <button type="button" className="ui-btn ui-btn--primary" onClick={() => window.app?.startMockTest?.(window.app?.currentSet || 'A', 'full_mock_50')}>Full Mock (50M)</button>
          <button type="button" className="ui-btn ui-btn--secondary" onClick={() => { window.app?.showTab?.('practice'); window.app?.startPracticeSession?.('mixed', 10); }}>10Q Drill</button>
          <button type="button" className="ui-btn ui-btn--secondary" onClick={() => { window.app?.showTab?.('practice'); window.app?.startPracticeSession?.('mixed', 25); }}>25Q Drill</button>
          <button type="button" className="ui-btn ui-btn--secondary" onClick={() => window.plFeatures?.openReviewQueue?.()}>Review Queue</button>
        </div>
        <div className="pl-quick-group">
          <button type="button" className="ui-btn ui-btn--ghost" onClick={() => window.plFeatures?.openNotesDrawer?.()}>My Notes</button>
          <button type="button" className="ui-btn ui-btn--ghost" onClick={() => window.plFeatures?.openRevisionSheet?.()}>Revision Sheet</button>
          <button type="button" className="ui-btn ui-btn--ghost" onClick={() => window.plReact.openCommandPalette()}>Search (Ctrl+K)</button>
          <button type="button" className="ui-btn ui-btn--ghost" onClick={() => window.plFeatures?.openSettingsModal?.()}>Settings</button>
        </div>
      </div>

      {/* 4-Card Command Grid */}
      <div className="pl-dash-grid">
        {/* Card 1: Readiness & Streak */}
        <div className="ui-card pl-dash-card">
          <div className="pl-kicker">Study Plan &amp; Readiness</div>
          <div style={{ fontSize: '19px', fontWeight: 800, margin: '6px 0 4px', fontVariantNumeric: 'tabular-nums' }}>{countdownText}</div>
          <div style={{ fontSize: '13px', color: 'var(--ds-text-muted)', marginBottom: '10px' }}>
            Readiness: <strong style={{ color: 'var(--ds-text)' }}>{rd.label || 'Not enough data yet'}</strong>
          </div>
          <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap', marginTop: 'auto' }}>
            <span className="ui-badge ui-badge--success">{fmtIN(s.streak_days)}d streak{s.grace_used ? ' (grace)' : ''}</span>
            <span className="ui-badge">Unseen {fmtIN(ch.unseen || 0)}</span>
            <span className="ui-badge">Mastered {fmtIN(ch.mastered || 0)}</span>
            <span className="ui-badge">Due {fmtIN(s.revision_due_count)}</span>
          </div>
        </div>

        {/* Card 2: Daily Goal Ring */}
        <div className="ui-card pl-dash-card">
          <div className="pl-kicker" style={{ marginBottom: '8px' }}>Daily Goal</div>
          <ProgressRing
            value={s.today_count || 0}
            max={s.daily_goal || 20}
            label={`${fmtIN(s.today_count)} / ${fmtIN(s.daily_goal)} Qs`}
            sublabel="Today's progress"
          />
          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginTop: 'auto', paddingTop: '12px' }}>
            {s.resume_practice ? (
              <button type="button" className="ui-btn ui-btn--primary" onClick={() => window.plFeatures?.resumePracticeSession?.()}>
                Resume Practice (Q{(s.resume_practice.current_index || 0) + 1})
              </button>
            ) : s.resume_mock ? (
              <button type="button" className="ui-btn ui-btn--primary" onClick={() => window.plFeatures?.resumeMockSession?.()}>
                Resume Active Mock
              </button>
            ) : (
              <button type="button" className="ui-btn ui-btn--primary" onClick={() => { window.app?.showTab?.('practice'); window.app?.startPracticeSession?.('mixed', 10); }}>
                Quick 10Q Drill
              </button>
            )}
          </div>
        </div>

        {/* Card 3: Adaptive Heatmap or Countdown */}
        {hv.mode === 'empty' ? (
          <div className="ui-card pl-dash-card" id="pl-heatmap-card" data-heatmap-mode="empty">
            <div className="pl-kicker">Study Consistency</div>
            <div style={{ fontSize: '15px', fontWeight: 600, margin: '8px 0' }}>{hv.label}</div>
            <button type="button" className="ui-btn ui-btn--primary" onClick={() => { window.app?.showTab?.('practice'); window.app?.startPracticeSession?.('mixed', 10); }}>Start First 10 Qs</button>
          </div>
        ) : hv.mode === 'countdown' ? (
          <div className="ui-card pl-dash-card" id="pl-heatmap-card" data-heatmap-mode="countdown">
            <div className="pl-kicker">Exam Countdown</div>
            <div style={{ fontSize: '15px', fontWeight: 600, margin: '8px 0' }}>{hv.label}</div>
            <button type="button" className="ui-btn ui-btn--secondary" onClick={() => window.plFeatures?.openSettingsPage?.('prefs')}>Set Exam Date</button>
          </div>
        ) : (
          <div className="ui-card" id="pl-heatmap-card" data-heatmap-mode={hv.mode}>
            <div style={{ fontSize: '12px', color: 'var(--ds-text-muted)', marginBottom: '6px' }}>Study Consistency &middot; {hv.label}</div>
            <div className="pl-heatmap">
              {heatCells.map((cell) => (
                <div key={cell.dt} className="pl-heat-cell" data-lvl={cell.lvl} title={`${cell.dt}: ${cell.cnt} Qs`} />
              ))}
            </div>
          </div>
        )}

        {/* Card 4: Weak Chapters */}
        <div className="ui-card pl-dash-card">
          <div className="pl-kicker" style={{ marginBottom: '6px' }}>Weak Chapters &middot; One-Click Drill</div>
          {weakList.length > 0 ? (
            weakList.map((w) => (
              <div key={w.code} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', padding: '6px 0', borderBottom: '1px solid var(--ds-border)' }}>
                <span style={{ fontSize: '13px' }}>{w.name} ({w.accuracy}%)</span>
                <button
                  type="button"
                  className="ui-btn ui-btn--secondary"
                  style={{ minHeight: '44px', padding: '0 12px' }}
                  onClick={() => { window.app?.showTab?.('practice'); window.app?.startPracticeSession?.('chapter', 10, w.code); }}
                >
                  Drill these 10
                </button>
              </div>
            ))
          ) : (
            <div className="empty-state" style={{ padding: '12px' }}>No weak chapters yet — keep practicing!</div>
          )}
        </div>
      </div>

      {/* Achievements */}
      {showAch && (s.achievements || []).length > 0 && (
        <div className="ui-card" style={{ marginTop: '14px' }}>
          <h4 style={{ margin: '0 0 8px' }}>Achievements</h4>
          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
            {(s.achievements || []).map((a, idx) => (
              <span key={idx} className={`ui-badge ${a.unlocked ? 'ui-badge--success' : ''}`} title={a.desc}>
                {a.unlocked ? '✓' : '○'} {a.title}
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

/* =========================================================================
   3. PROGRESS & CHAPTER MASTERY EXPLORER
   ========================================================================= */
function ProgressExplorer({ chapters, subject }) {
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState('all');

  const filtered = useMemo(() => {
    const ql = query.trim().toLowerCase();
    return (chapters || []).filter((c) => {
      if (ql && !String(c.name || '').toLowerCase().includes(ql) && !String(c.code || '').toLowerCase().includes(ql)) {
        return false;
      }
      const total = Number(c.total_mcqs || 0);
      const mast = Number(c.mastered_mcqs || 0);
      const pct = total ? (mast / total) * 100 : 0;
      if (filter === 'mastered') return total > 0 && pct >= 70;
      if (filter === 'focus') return pct < 70;
      return true;
    });
  }, [chapters, query, filter]);

  if (!chapters || chapters.length === 0) {
    return (
      <div className="empty-state">
        <p>No chapters published yet for {subject?.name || 'this subject'}.</p>
        <button type="button" className="btn btn-secondary" onClick={() => window.plReact.openSyllabusHub()}>
          Switch to a Live Paper
        </button>
      </div>
    );
  }

  return (
    <div className="pl-react-enter">
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '10px', marginBottom: 'var(--ds-space-4)', alignItems: 'center' }}>
        <input
          type="search"
          className="input"
          placeholder="Search chapters..."
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          style={{ flex: '1 1 240px' }}
        />
        <div className="tabs" style={{ borderBottom: 'none', paddingBottom: 0 }}>
          {[
            { id: 'all', label: 'All' },
            { id: 'focus', label: 'Needs Focus' },
            { id: 'mastered', label: 'Mastered (70%+)' },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              className={`btn btn-sm ${filter === t.id ? 'btn-primary' : 'btn-ghost'}`}
              onClick={() => setFilter(t.id)}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="empty-state">
          <p>No chapters match your current filter.</p>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => { setQuery(''); setFilter('all'); }}>
            Clear filters
          </button>
        </div>
      ) : (
        <div className="table-card">
          {filtered.map((c) => {
            const total = Number(c.total_mcqs || 0);
            const att = Number(c.attempted_mcqs || 0);
            const mast = Number(c.mastered_mcqs || 0);
            const pct = total ? Math.round((mast / total) * 100) : 0;
            return (
              <div key={c.code || c.id} className="card">
                <div className="card-body" style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '12px' }}>
                  <div style={{ flex: 1, minWidth: '220px' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                      <strong>{c.name}</strong>
                      <span className="badge badge-neutral">{c.weightage || 0}% weight</span>
                      <span className={`badge ${pct >= 70 ? 'badge-success' : 'badge-info'}`}>{pct}% mastered</span>
                    </div>
                    <div style={{ fontSize: '13px', color: 'var(--ds-text-muted)', marginTop: '4px' }}>
                      {fmtIN(mast)} / {fmtIN(total)} mastered &middot; {fmtIN(att)} attempted
                    </div>
                    <div className="ui-progress" style={{ marginTop: '8px' }}>
                      <div className="ui-progress__fill" style={{ width: `${pct}%` }} />
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => { window.app?.showTab?.('practice'); window.app?.startPracticeSession?.('mixed', 10, c.code); }}
                  >
                    Drill 10 Qs
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

/* =========================================================================
   4. STUDY PLAN VIEW
   ========================================================================= */
function PlanView({ todayPlan }) {
  const tp = todayPlan || {};
  const blocks = tp.blocks || [];
  return (
    <div className="pl-react-enter pl-dash-grid">
      <div className="card">
        <div className="card-body">
          <h3>Daily Target</h3>
          <p style={{ fontSize: '20px', fontWeight: 800, margin: '4px 0', fontVariantNumeric: 'tabular-nums' }}>
            {fmtIN(tp.done_today || 0)} / {fmtIN(tp.daily_target || 20)} Qs today
          </p>
          <p style={{ fontSize: '13px', color: 'var(--ds-text-muted)' }}>
            Due reviews: {fmtIN(tp.due_now || 0)} &middot; Unseen: {fmtIN(tp.unseen || 0)}
          </p>
        </div>
      </div>
      {blocks.map((b, i) => (
        <div key={i} className="card">
          <div className="card-body">
            <h3>{b.label}</h3>
            <p style={{ margin: '4px 0', color: 'var(--ds-text-muted)' }}>
              {fmtIN(b.count)} items (~{fmtIN(b.est_minutes)} min)
            </p>
          </div>
        </div>
      ))}
    </div>
  );
}

/* =========================================================================
   5. GLOBAL FLOATING OVERLAYS (SYLLABUS HUB + COMMAND PALETTE)
   ========================================================================= */
function GlobalOverlays() {
  const [modalMode, setModalMode] = useState(null); // 'syllabus' | 'cmdk' | null
  const [subjects, setSubjects] = useState([]);
  const [activeId, setActiveId] = useState(1);
  const [search, setSearch] = useState('');
  const [cmdIdx, setCmdIdx] = useState(0);
  const searchInputRef = useRef(null);

  const syncSubjects = () => {
    if (window.plSubjectCtx) {
      setSubjects(window.plSubjectCtx.getSubjects());
      setActiveId(window.plSubjectCtx.getSubjectId());
    }
  };

  useEffect(() => {
    window.plReact._setOverlayMode = (mode) => {
      syncSubjects();
      setSearch('');
      setCmdIdx(0);
      setModalMode(mode);
      if (mode) document.body.classList.add('modal-open');
      else document.body.classList.remove('modal-open');
    };
    const onKey = (e) => {
      if (e.key === 'Escape' && modalMode) {
        e.preventDefault();
        setModalMode(null);
        document.body.classList.remove('modal-open');
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [modalMode]);

  useEffect(() => {
    if (modalMode && searchInputRef.current) {
      setTimeout(() => {
        try { searchInputRef.current.focus({ preventScroll: true }); } catch (e) {}
      }, 20);
    }
  }, [modalMode]);

  const close = () => {
    setModalMode(null);
    document.body.classList.remove('modal-open');
  };

  const toggleNotify = async (sid) => {
    const subj = subjects.find((x) => Number(x.id) === Number(sid));
    const next = !(subj && subj.notify_on_launch);
    try {
      const res = await window.app.apiFetch(`/api/v1/subjects/${sid}/enroll`, {
        method: 'POST',
        body: { notify_on_launch: next },
      });
      const d = await res.json();
      if (d && d.success && Array.isArray(d.data)) {
        setSubjects(d.data);
        await window.plSubjectCtx?.loadSubjects?.(activeId);
        window.app?.showToast?.(next ? `We'll notify you when ${subj?.name || 'this paper'} launches.` : 'Launch notification removed.', 'info');
      }
    } catch (e) {}
  };

  const ql = search.trim().toLowerCase();

  const cmdItems = useMemo(() => {
    if (modalMode !== 'cmdk') return [];
    const base = [
      { label: "Start Today's Session", hint: 'Practice', fn: () => { close(); window.plFeatures?.startTodaySession?.(); } },
      { label: 'Browse All 8 CA Final & SPOM Papers', hint: 'Syllabus', fn: () => { setSearch(''); setModalMode('syllabus'); } },
      { label: 'Unified Review Queue (Due + Mistakes + Starred)', hint: 'Revision', fn: () => { close(); window.plFeatures?.openReviewQueue?.(); } },
      { label: 'My Private Notes (Search & Export)', hint: 'Notes', fn: () => { close(); window.plFeatures?.openNotesDrawer?.(); } },
      { label: 'One-Page Revision Sheet (Print / PDF)', hint: 'Print', fn: () => { close(); window.plFeatures?.openRevisionSheet?.(); } },
      { label: 'Open Mocks', hint: 'Navigate', fn: () => { close(); window.app?.showTab?.('mocks'); } },
      { label: 'Open Progress & Mastery', hint: 'Navigate', fn: () => { close(); window.app?.showTab?.('progress'); } },
      { label: 'Open Settings & Theme', hint: 'Settings', fn: () => { close(); window.plFeatures?.openSettingsPage?.('prefs'); } },
    ];
    subjects.filter((s) => s.is_published).forEach((s) => {
      base.push({
        label: `Switch to ${s.name}`,
        hint: 'Paper',
        fn: () => { close(); window.app?.switchSubject?.(s.id); },
      });
    });
    return base.filter((item) => !ql || item.label.toLowerCase().includes(ql) || item.hint.toLowerCase().includes(ql));
  }, [modalMode, subjects, ql]);

  if (!modalMode) return null;

  if (modalMode === 'cmdk') {
    return (
      <div className="ui-modal-backdrop active" role="dialog" aria-modal="true" aria-label="Quick Command Palette" onClick={(e) => { if (e.target === e.currentTarget) close(); }}>
        <div className="ui-modal" style={{ maxWidth: '620px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
            <h3 style={{ margin: 0 }}>Quick Command Palette</h3>
            <button type="button" className="btn btn-ghost btn-sm" onClick={close} aria-label="Close">✕</button>
          </div>
          <input
            ref={searchInputRef}
            type="search"
            className="input"
            placeholder="Jump to a paper, tool, or screen..."
            value={search}
            onChange={(e) => { setSearch(e.target.value); setCmdIdx(0); }}
            onKeyDown={(e) => {
              if (e.key === 'ArrowDown') { e.preventDefault(); setCmdIdx((i) => Math.min(cmdItems.length - 1, i + 1)); }
              if (e.key === 'ArrowUp') { e.preventDefault(); setCmdIdx((i) => Math.max(0, i - 1)); }
              if (e.key === 'Enter' && cmdItems[cmdIdx]) { e.preventDefault(); cmdItems[cmdIdx].fn(); }
            }}
            style={{ width: '100%', marginBottom: '10px' }}
          />
          <div style={{ display: 'flex', flexDirection: 'column', gap: '4px', maxHeight: '55vh', overflowY: 'auto' }}>
            {cmdItems.length === 0 ? (
              <div className="empty-state" style={{ padding: '16px' }}>No matching command.</div>
            ) : cmdItems.map((item, idx) => (
              <button
                key={idx}
                type="button"
                className="pl-cmdk-item"
                style={idx === cmdIdx ? { background: 'var(--ds-surface-2)', borderColor: 'var(--ds-primary)' } : undefined}
                onClick={item.fn}
              >
                <span>{item.label}</span>
                <span className="badge badge-neutral">{item.hint}</span>
              </button>
            ))}
          </div>
        </div>
      </div>
    );
  }

  const groups = [
    {
      title: 'Stage 1 · Self-Paced Online Modules (SPOM)',
      subtitle: 'Mandatory pre-exam qualification (50% pass in 100M CBT, zero negative marking)',
      items: subjects.filter((s) => Number(s.paper_number || 0) >= 100),
    },
    {
      title: 'Stage 2 · CA Final Group I',
      subtitle: 'Core Financial Reporting, Valuation & Assurance (Papers 1–3)',
      items: subjects.filter((s) => Number(s.paper_number || 0) >= 1 && Number(s.paper_number || 0) <= 3),
    },
    {
      title: 'Stage 3 · CA Final Group II',
      subtitle: 'Taxation & Multidisciplinary Case Studies (Papers 4–6)',
      items: subjects.filter((s) => Number(s.paper_number || 0) >= 4 && Number(s.paper_number || 0) <= 6),
    },
  ].map((g) => ({
    ...g,
    items: g.items.filter((s) => !ql || String(s.name || '').toLowerCase().includes(ql) || String(s.code || '').toLowerCase().includes(ql)),
  })).filter((g) => g.items.length > 0);

  return (
    <div className="ui-modal-backdrop active" role="dialog" aria-modal="true" aria-label="CA Final & SPOM Syllabus Hub" onClick={(e) => { if (e.target === e.currentTarget) close(); }}>
      <div className="ui-modal">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
          <h3 style={{ margin: 0 }}>CA Final &amp; SPOM Syllabus Hub</h3>
          <button type="button" className="btn btn-ghost btn-sm" onClick={close} aria-label="Close">✕</button>
        </div>
        <input
          ref={searchInputRef}
          type="search"
          className="input"
          placeholder="Filter by paper name or code (e.g. FR, Audit, Law)..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          style={{ width: '100%', marginBottom: '14px' }}
        />
        {groups.length === 0 ? (
          <div className="empty-state">No papers match "{search}".</div>
        ) : groups.map((g) => (
          <div key={g.title} className="syllabus-stage-group">
            <div className="syllabus-stage-head">
              <h4>{g.title}</h4>
              <p>{g.subtitle}</p>
            </div>
            <div className="syllabus-paper-grid">
              {g.items.map((s) => {
                const isActive = Number(s.id) === Number(activeId);
                const paperTag = Number(s.paper_number) >= 100
                  ? (s.code === 'LAW_SPOM' ? 'Set A' : 'Set B')
                  : `Paper ${s.paper_number}`;
                if (s.is_published) {
                  return (
                    <div key={s.id} className={`syllabus-paper-card ${isActive ? 'is-active' : ''}`}>
                      <div className="syllabus-paper-top">
                        <span className="badge badge-info">{paperTag}</span>
                        <span className="badge badge-success">{isActive ? 'Active' : 'Live'}</span>
                      </div>
                      <strong>{s.name}</strong>
                      <span className="syllabus-paper-meta">{fmtIN(s.chapter_count)} chapters &middot; {fmtIN(s.mcq_count)} MCQs</span>
                      <button
                        type="button"
                        className={`btn ${isActive ? 'btn-secondary' : 'btn-primary'} btn-sm`}
                        onClick={() => { window.app?.switchSubject?.(s.id); close(); }}
                      >
                        {isActive ? 'Selected' : 'Switch to Paper'}
                      </button>
                    </div>
                  );
                }
                return (
                  <div key={s.id} className="syllabus-paper-card is-upcoming">
                    <div className="syllabus-paper-top">
                      <span className="badge badge-neutral">{paperTag}</span>
                      <span className="badge badge-neutral">Coming Soon</span>
                    </div>
                    <strong>{s.name}</strong>
                    <span className="syllabus-paper-meta">ICAI New Scheme syllabus</span>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => toggleNotify(s.id)}
                    >
                      {s.notify_on_launch ? '✓ Notifying on Launch' : 'Notify Me'}
                    </button>
                  </div>
                );
              })}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

/* =========================================================================
   MOUNT & BRIDGE API (window.plReact)
   ========================================================================= */
const _roots = new WeakMap();
function _getRoot(el) {
  let root = _roots.get(el);
  if (!root) {
    root = createRoot(el);
    _roots.set(el, root);
  }
  return root;
}

function ensureOverlayHost() {
  let host = document.getElementById('pl-react-overlay-host');
  if (!host) {
    host = document.createElement('div');
    host.id = 'pl-react-overlay-host';
    document.body.appendChild(host);
  }
  _getRoot(host).render(<GlobalOverlays />);
}

window.plReact = {
  _setOverlayMode: null,
  renderDashboard(hostEl, data, subject) {
    if (!hostEl) return;
    _getRoot(hostEl).render(<DashboardCommandCentre data={data} subject={subject} />);
  },
  renderProgress(hostEl, chapters, subject) {
    if (!hostEl) return;
    _getRoot(hostEl).render(<ProgressExplorer chapters={chapters} subject={subject} />);
  },
  renderPlan(hostEl, todayPlan) {
    if (!hostEl) return;
    _getRoot(hostEl).render(<PlanView todayPlan={todayPlan} />);
  },
  openSyllabusHub() {
    ensureOverlayHost();
    setTimeout(() => window.plReact._setOverlayMode?.('syllabus'), 0);
  },
  openCommandPalette() {
    ensureOverlayHost();
    setTimeout(() => window.plReact._setOverlayMode?.('cmdk'), 0);
  },
};

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', ensureOverlayHost);
} else {
  ensureOverlayHost();
}
