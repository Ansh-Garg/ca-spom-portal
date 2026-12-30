import React, { useState, useEffect, useMemo, useRef } from 'react';
import { createRoot } from 'react-dom/client';

const fmtIN = (n) => {
  try {
    return Number(n || 0).toLocaleString('en-IN');
  } catch (e) {
    return String(n || 0);
  }
};

/* =========================================================================
   1. PROGRESS RING (SVG animated ring for Daily Goal)
   ========================================================================= */
function ProgressRing({ value = 0, max = 100, size = 60, stroke = 6, label, sublabel }) {
  const pct = max > 0 ? Math.max(0, Math.min(100, (value / max) * 100)) : 0;
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const offset = c - (pct / 100) * c;
  return (
    <div style={{ display: 'inline-flex', alignItems: 'center', gap: '12px' }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true" style={{ flexShrink: 0 }}>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--ds-surface-2)" strokeWidth={stroke} />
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
          style={{ transition: 'stroke-dashoffset 240ms ease' }}
        />
        <text x="50%" y="50%" dominantBaseline="central" textAnchor="middle" fill="var(--ds-text)" fontSize="12" fontWeight="700">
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
   2. INLINE PAPER BAR (1-Click Segmented SPOM + Anchored CA Final Popover)
   ========================================================================= */
function InlinePaperBar() {
  const [subjects, setSubjects] = useState(() => window.plSubjectCtx?.getSubjects?.() || []);
  const [activeId, setActiveId] = useState(() => window.plSubjectCtx?.getSubjectId?.() || 1);
  const [popoverOpen, setPopoverOpen] = useState(false);
  const popRef = useRef(null);

  useEffect(() => {
    const sync = () => {
      if (window.plSubjectCtx) {
        setSubjects(window.plSubjectCtx.getSubjects());
        setActiveId(window.plSubjectCtx.getSubjectId());
      }
    };
    window.plReact._syncPaperBar = sync;
    const unsub = window.plSubjectCtx?.subscribe?.(() => sync());
    sync();
    return () => {
      if (typeof unsub === 'function') unsub();
    };
  }, []);

  useEffect(() => {
    if (!popoverOpen) return undefined;
    const onDocClick = (e) => {
      if (popRef.current && !popRef.current.contains(e.target)) {
        setPopoverOpen(false);
      }
    };
    const onKey = (e) => {
      if (e.key === 'Escape') setPopoverOpen(false);
    };
    document.addEventListener('mousedown', onDocClick);
    window.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDocClick);
      window.removeEventListener('keydown', onKey);
    };
  }, [popoverOpen]);

  const spomPapers = useMemo(() => subjects.filter((s) => Number(s.paper_number) >= 100), [subjects]);
  const group1 = useMemo(() => subjects.filter((s) => Number(s.paper_number) >= 1 && Number(s.paper_number) <= 3), [subjects]);
  const group2 = useMemo(() => subjects.filter((s) => Number(s.paper_number) >= 4 && Number(s.paper_number) < 100), [subjects]);
  const activeSubj = useMemo(() => subjects.find((s) => Number(s.id) === Number(activeId)) || subjects[0], [subjects, activeId]);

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
        window.app?.showToast?.(next ? `Launch alert enabled for ${subj?.code || 'paper'}.` : 'Launch alert removed.', 'info');
      }
    } catch (e) {}
  };

  const shortPaperName = (name) => String(name || '')
    .replace(/\s*\(SPOM Set [AB]\)\s*/i, '')
    .replace(/\s*\(Multidisciplinary Case Study\)\s*/i, '')
    .trim();

  const renderGroup = (title, items) => items.length > 0 && (
    <div className="pl-pop-section">
      <div className="pl-pop-title">{title}</div>
      {items.map((s) => {
        const isAct = Number(s.id) === Number(activeId);
        const tag = s.code === 'LAW_SPOM' ? 'Set A' : s.code === 'SCPM_SPOM' ? 'Set B' : `P${s.paper_number} ${s.code}`;
        const cleanName = shortPaperName(s.name);
        const selectPaper = () => {
          if (s.is_published) {
            window.app?.switchSubject?.(s.id);
            setPopoverOpen(false);
          }
        };
        return (
          <div
            key={s.id}
            className={`pl-pop-row${s.is_published ? ' pl-pop-row--clickable' : ''}`}
            onClick={s.is_published ? selectPaper : undefined}
            role={s.is_published ? 'menuitem' : undefined}
          >
            <span className="pl-pop-row-main">
              <strong>{tag}</strong> &middot; {cleanName}
            </span>
            <span className="pl-pop-row-meta">
              {s.is_published && Number(s.mcq_count || 0) > 0 && (
                <span className="pl-pop-row-cnt">{s.mcq_count} Qs</span>
              )}
              {s.is_published ? (
                <button
                  type="button"
                  className={`btn btn-sm ${isAct ? 'btn-primary' : 'btn-secondary'}`}
                  onClick={(e) => { e.stopPropagation(); selectPaper(); }}
                >
                  {isAct ? 'Active' : 'Open'}
                </button>
              ) : (
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={(e) => { e.stopPropagation(); toggleNotify(s.id); }}
                >
                  {s.notify_on_launch ? '✓ Alert' : 'Notify'}
                </button>
              )}
            </span>
          </div>
        );
      })}
    </div>
  );

  if (!subjects.length || !activeSubj) return null;
  const activeTag = activeSubj.code === 'LAW_SPOM' ? 'Set A' : activeSubj.code === 'SCPM_SPOM' ? 'Set B' : `P${activeSubj.paper_number} ${activeSubj.code}`;
  const activeLabel = shortPaperName(activeSubj.name);

  return (
    <div className="pl-paper-bar" role="region" aria-label="Active Paper Switcher">
      <div className="pl-cafinal-pop-wrap" ref={popRef}>
        <button
          type="button"
          className="pl-paper-switch-btn"
          aria-expanded={popoverOpen}
          onClick={() => setPopoverOpen((o) => !o)}
        >
          <span className="badge badge-neutral pl-paper-switch-tag">{activeTag}</span>
          <span className="pl-paper-switch-lbl">{activeLabel}</span>
          {Number(activeSubj.mcq_count || 0) > 0 && (
            <span className="pl-paper-switch-cnt">{activeSubj.mcq_count} Qs</span>
          )}
          <span aria-hidden="true" style={{ fontSize: '11px', color: 'var(--ds-text-muted)', flexShrink: 0 }}>{popoverOpen ? '▴' : '▾'}</span>
        </button>

        {popoverOpen && (
          <div className="pl-cafinal-popover" role="menu">
            {renderGroup('SPOM (Self-Paced Online Modules)', spomPapers)}
            {renderGroup('CA Final · Group I (Papers 1–3)', group1)}
            {renderGroup('CA Final · Group II (Papers 4–6)', group2)}
          </div>
        )}
      </div>
    </div>
  );
}

/* =========================================================================
   3. DASHBOARD COMMAND CENTRE (Clean, Uncluttered High-Signal View)
   ========================================================================= */
function DashboardCommandCentre({ data, subject }) {
  const s = data || {};
  const tp = s.today_plan || null;
  const sp = s.study_plan || {};
  const rd = s.readiness_estimate || {};
  const ch = s.cohorts || {};
  const hv = s.heatmap_view || { mode: 'full', window_days: 90, label: 'Last 90 Days' };
  const subj = subject || { id: 1, name: 'Corporate & Economic Laws (SPOM Set A)' };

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

  const weakList = (s.weak_chapters || []).slice(0, 3);
  const isTouch = useMemo(() => {
    try {
      return window.matchMedia?.('(pointer: coarse)').matches || 'ontouchstart' in window;
    } catch (e) {
      return false;
    }
  }, []);

  const hasExamDate = Boolean(s.preferences?.exam_date);
  const examPassedDue = Boolean(hasExamDate && sp.days_left !== null && sp.days_left !== undefined && sp.days_left < 0);
  const hasAttempts = Number(s.counts?.attempted_mcqs || s.today_count || 0) > 0;
  const [outcomeBusy, setOutcomeBusy] = useState(false);

  const handleExamOutcome = async (outcome) => {
    setOutcomeBusy(true);
    try {
      const existingPrefs = s.preferences?.prefs || {};
      await window.app.apiFetch('/api/user/preferences', {
        method: 'POST',
        body: {
          exam_date: '',
          prefs: { ...existingPrefs, exam_outcome: outcome, exam_outcome_at: new Date().toISOString().slice(0, 10) }
        }
      });
      if (outcome === 'passed') {
        const pubs = (window.plSubjectCtx?.getSubjects?.() || []).filter((x) => x.is_published);
        const nextSubj = pubs.find((x) => Number(x.id) !== Number(subj.id));
        if (nextSubj) {
          await window.app?.switchSubject?.(nextSubj.id);
          window.app?.showToast?.(`Result recorded. Switched to ${nextSubj.name}.`, 'success');
        } else {
          window.app?.showToast?.('Result recorded. You can now switch papers or review weak areas.', 'success');
        }
      } else {
        window.app?.showToast?.('Result noted. Continuing targeted preparation on this paper.', 'info');
        window.plFeatures?.openSettingsPage?.('prefs');
      }
      await window.plFeatures?.loadDashboardSummary?.();
    } catch (e) {
    } finally {
      setOutcomeBusy(false);
    }
  };

  return (
    <div className="pl-react-enter">
      {/* Post-Exam Result Check-in (shown any day after scheduled exam date) */}
      {examPassedDue && (
        <div className="card" style={{ marginBottom: 'var(--ds-space-4)', borderColor: 'var(--ds-focus)' }}>
          <div className="card-body" style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '12px' }}>
            <div>
              <span className="badge badge-warning">Exam Check-in</span>
              <h3 style={{ margin: '6px 0 4px' }}>Your scheduled exam date ({s.preferences.exam_date}) has passed</h3>
              <p style={{ margin: 0, fontSize: '13px', color: 'var(--ds-text-muted)' }}>
                Did you clear {subj.name}? Choose whether to move on to your next paper or continue preparation on this subject.
              </p>
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
              <button type="button" className="btn btn-primary btn-sm" disabled={outcomeBusy} onClick={() => handleExamOutcome('passed')}>
                Passed · Switch paper
              </button>
              <button type="button" className="btn btn-secondary btn-sm" disabled={outcomeBusy} onClick={() => handleExamOutcome('retry')}>
                Need more preparation
              </button>
            </div>
          </div>
        </div>
      )}
      {/* Minimalist Focus Header — 1 primary CTA, zero navbar duplication */}
      <div className="page-header" style={{ marginBottom: 'var(--ds-space-4)', alignItems: 'center' }}>
        <div>
          <h2 className="page-header__title" style={{ margin: 0 }}>{subj.name}</h2>
          <p className="page-header__subtitle" style={{ margin: '4px 0 0' }}>
            {hasExamDate ? `${countdownText} · ` : ''}{fmtIN(s.streak_days || 0)}d streak &middot; {fmtIN(s.revision_due_count || 0)} due for review
          </p>
        </div>
        <div className="page-header__actions">
          <button type="button" className="btn btn-primary" onClick={() => window.plFeatures?.startTodaySession?.()}>
            Start Session &rarr;
          </button>
          <button type="button" className="btn btn-secondary" onClick={() => { window.app?.showTab?.('practice'); window.app?.startPracticeSession?.('mixed', 10); }}>
            10Q Drill
          </button>
          {!isTouch && (
            <button type="button" className="btn btn-secondary btn-sm kbd-hint" style={{ minHeight: '44px', padding: '0 12px', fontVariantNumeric: 'tabular-nums' }} onClick={() => window.plReact.openCommandPalette()} title="Command Palette (Ctrl+K)">&#8984;K</button>
          )}
        </div>
      </div>

      {/* Calm 2-Column Core Grid (no duplicate Daily Goal, no empty 90-day grid) */}
      <div className="pl-dash-2col pl-dash-grid">
        {/* Left: Single Daily Goal + Readiness */}
        <div className="card pl-dash-card">
          <div className="card-body" style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
            <div className="pl-kicker" style={{ marginBottom: '10px' }}>Daily Goal</div>
            <ProgressRing
              value={tp ? tp.done_today : (s.today_count || 0)}
              max={tp ? tp.daily_target : (s.daily_goal || 20)}
              label={`${fmtIN(tp ? tp.done_today : (s.today_count || 0))} / ${fmtIN(tp ? tp.daily_target : (s.daily_goal || 20))} Qs`}
              sublabel={rd.label ? `Readiness: ${rd.label}` : 'Complete 15 Qs to calibrate readiness'}
            />
            <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginTop: 'auto', paddingTop: '14px' }}>
              <span className="badge badge-neutral">Unseen {fmtIN(ch.unseen || 0)}</span>
              <span className="badge badge-success">Mastered {fmtIN(ch.mastered || 0)}</span>
              {s.resume_practice ? (
                <button type="button" className="btn btn-primary btn-sm" style={{ marginLeft: 'auto' }} onClick={() => window.plFeatures?.resumePracticeSession?.()}>
                  Resume Q{(s.resume_practice.current_index || 0) + 1}
                </button>
              ) : s.resume_mock ? (
                <button type="button" className="btn btn-primary btn-sm" style={{ marginLeft: 'auto' }} onClick={() => window.plFeatures?.resumeMockSession?.()}>
                  Resume Mock
                </button>
              ) : null}
            </div>
          </div>
        </div>

        {/* Right: Start Here Checklist (fresh user) OR Consistency + Weak Chapters */}
        {!hasAttempts ? (
          <div className="card pl-dash-card" id="pl-heatmap-card" data-heatmap-mode="empty">
            <div className="card-body" style={{ display: 'flex', flexDirection: 'column', gap: '10px', height: '100%' }}>
              <div className="pl-kicker">Start here</div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px' }}>
                <span style={{ fontSize: '13.5px' }}>{hasExamDate ? '✓ Exam date set' : '1. Set your exam date'}</span>
                <button type="button" className="btn btn-secondary btn-sm pl-btn-eq" onClick={() => window.plFeatures?.openSettingsPage?.('prefs')}>
                  {hasExamDate ? 'Edit' : 'Set date'}
                </button>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px' }}>
                <span style={{ fontSize: '13.5px' }}>2. Take 15-question baseline</span>
                <button type="button" className="btn btn-secondary btn-sm pl-btn-eq" onClick={() => { window.app?.showTab?.('practice'); window.app?.startPracticeSession?.('mixed', 15); }}>
                  Baseline
                </button>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px' }}>
                <span style={{ fontSize: '13.5px' }}>3. Plan your desk &amp; timer</span>
                <button type="button" className="btn btn-secondary btn-sm pl-btn-eq" onClick={() => window.app?.showTab?.('study-room')}>
                  Study Room
                </button>
              </div>
            </div>
          </div>
        ) : (
          <div className="card pl-dash-card" id="pl-heatmap-card" data-heatmap-mode={hv.mode}>
            <div className="card-body" style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
              <div className="pl-kicker" style={{ marginBottom: '8px' }}>{weakList.length > 0 ? 'Focus Areas' : 'Consistency'}</div>
              {heatCells.length > 0 && weakList.length === 0 && (
                <div className="pl-heatmap" style={{ marginBottom: '10px' }}>
                  {heatCells.map((cell) => (
                    <div key={cell.dt} className="pl-heat-cell" data-lvl={cell.lvl} title={`${cell.dt}: ${cell.cnt} Qs`} />
                  ))}
                </div>
              )}
              {weakList.length > 0 ? (
                weakList.map((w) => (
                  <div key={w.code} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', padding: '6px 0', borderBottom: '1px solid var(--ds-border)' }}>
                    <span style={{ fontSize: '13px' }}>{w.name} ({w.accuracy}%)</span>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => { window.app?.showTab?.('practice'); window.app?.startPracticeSession?.('chapter', 10, w.code); }}
                    >
                      Drill 10
                    </button>
                  </div>
                ))
              ) : (
                <div style={{ fontSize: '13px', color: 'var(--ds-text-muted)', marginTop: 'auto' }}>{countdownText}</div>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Quiet 3-Tile Quick Navigation Row */}
      <div className="pl-dash-3col">
        <button type="button" className="pl-quiet-tile" onClick={() => window.app?.showTab?.('conceptual')}>
          <div><strong>Conceptual Framework</strong><span>Non-basic doctrines across all 8 papers</span></div>
          <span aria-hidden="true">&rarr;</span>
        </button>
        <button type="button" className="pl-quiet-tile" onClick={() => window.app?.showTab?.('mistakes')}>
          <div><strong>Mistakes Book</strong><span>Spaced review of wrong answers</span></div>
          <span aria-hidden="true">&rarr;</span>
        </button>
        <button type="button" className="pl-quiet-tile" onClick={() => window.app?.showTab?.('progress')}>
          <div><strong>Progress &amp; Mastery</strong><span>Chapter readiness and mock trend</span></div>
          <span aria-hidden="true">&rarr;</span>
        </button>
      </div>
    </div>
  );
}

/* =========================================================================
   4. PROGRESS & CHAPTER MASTERY EXPLORER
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
      </div>
    );
  }

  const dash = window.plFeatures?._lastDashData || {};
  const readiness = dash.readiness || window.app?.readinessState || {};
  const readinessPct = Math.round(Number(readiness.score || readiness.readiness_score || 0));
  const recentMocks = Array.isArray(dash.recent_mocks) ? dash.recent_mocks.slice(0, 8).reverse() : [];

  return (
    <div className="pl-react-enter">
      <div className="pl-dash-grid" style={{ marginBottom: 'var(--ds-space-4)' }}>
        <div className="card">
          <div className="card-body">
            <div className="pl-kicker">Exam Readiness</div>
            <div style={{ fontSize: '24px', fontWeight: 800, margin: '4px 0', fontVariantNumeric: 'tabular-nums' }}>
              {readinessPct}% readiness
            </div>
            <div style={{ fontSize: '13px', color: 'var(--ds-text-muted)' }}>
              {readinessPct >= 50 ? 'Above the 50% SPOM pass benchmark. Maintain with timed mocks.' : 'Build toward the 50% benchmark with unseen & weak-chapter drills.'}
            </div>
          </div>
        </div>
        <div className="card">
          <div className="card-body">
            <div className="pl-kicker">Mock Performance Trend</div>
            {recentMocks.length > 0 ? (
              <div>
                <svg viewBox="0 0 240 56" width="100%" height="56" aria-label="Mock score trend" style={{ display: 'block', marginTop: '6px' }}>
                  {recentMocks.length === 1 ? (
                    <circle cx="120" cy={48 - (Math.min(100, Math.max(0, Number(recentMocks[0].percentage || 0))) / 100) * 40} r="4" fill="var(--ds-primary)" />
                  ) : (
                    <polyline
                      fill="none"
                      stroke="var(--ds-primary)"
                      strokeWidth="2.5"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      points={recentMocks.map((m, i) => {
                        const x = 8 + (i / (recentMocks.length - 1)) * 224;
                        const y = 48 - (Math.min(100, Math.max(0, Number(m.percentage || 0))) / 100) * 40;
                        return `${x.toFixed(1)},${y.toFixed(1)}`;
                      }).join(' ')}
                    />
                  )}
                </svg>
                <div style={{ fontSize: '12px', color: 'var(--ds-text-muted)', marginTop: '4px' }}>
                  Latest: <strong>{Math.round(Number(recentMocks[recentMocks.length - 1]?.percentage || 0))}%</strong> across {recentMocks.length} mock{recentMocks.length > 1 ? 's' : ''}
                </div>
              </div>
            ) : (
              <div style={{ fontSize: '13px', color: 'var(--ds-text-muted)', marginTop: '6px' }}>
                Complete your first timed mock to see your score trend.
              </div>
            )}
          </div>
        </div>
      </div>

      <div className="pl-toolbar-row">
        <input
          type="search"
          className="input"
          placeholder="Search chapters..."
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <div className="pl-subnav" role="tablist" aria-label="Chapter filter">
          {[
            { id: 'all', label: 'All' },
            { id: 'focus', label: 'Needs Focus' },
            { id: 'mastered', label: 'Mastered (70%+)' },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              className={filter === t.id ? 'is-active' : ''}
              onClick={() => setFilter(t.id)}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="empty-state">
          <p>No chapters match your filter.</p>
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
            const wt = String(c.weightage || '').trim();
            const wtLabel = !wt ? '' : (/mark|%/i.test(wt) ? wt : `${wt}% weight`);
            return (
              <div key={c.code || c.id} className="card pl-chapter-row">
                <div className="card-body" style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '12px' }}>
                  <div style={{ flex: 1, minWidth: '220px' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                      <strong>{c.name}</strong>
                      {wtLabel && <span className="badge badge-neutral">{wtLabel}</span>}
                      <span className={`badge ${pct >= 70 ? 'badge-success' : 'badge-info'}`}>{pct}% mastered</span>
                    </div>
                    <div style={{ fontSize: '12.5px', color: 'var(--ds-text-muted)', marginTop: '4px', fontVariantNumeric: 'tabular-nums' }}>
                      {fmtIN(mast)} / {fmtIN(total)} mastered &middot; {fmtIN(att)} attempted
                    </div>
                    <div className="ui-progress" style={{ marginTop: '8px' }}>
                      <div className="ui-progress__fill" style={{ width: `${pct}%` }} />
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm pl-btn-eq"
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
   5. STUDY PLAN VIEW
   ========================================================================= */
function PlanView({ todayPlan }) {
  const tp = todayPlan || {};
  const blocks = tp.blocks || [];
  return (
    <div className="pl-react-enter pl-dash-grid">
      <div className="card pl-plan-card">
        <div className="card-body">
          <div className="pl-kicker">Daily Target</div>
          <h3 style={{ fontSize: '22px', fontVariantNumeric: 'tabular-nums' }}>
            {fmtIN(tp.done_today || 0)} / {fmtIN(tp.daily_target || 20)} Qs
          </h3>
          <p>
            Due reviews: {fmtIN(tp.due_now || 0)} &middot; Unseen: {fmtIN(tp.unseen || 0)}
          </p>
          <button type="button" className="btn btn-primary btn-sm" onClick={() => window.plFeatures?.startTodaySession?.()}>
            Start Session &rarr;
          </button>
        </div>
      </div>
      {blocks.map((b, i) => (
        <div key={i} className="card pl-plan-card">
          <div className="card-body">
            <div className="pl-kicker">Block {i + 1}</div>
            <h3>{b.label}</h3>
            <p>{fmtIN(b.count)} items (~{fmtIN(b.est_minutes)} min)</p>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => {
                window.app?.showTab?.('practice');
                window.app?.startPracticeSession?.(b.mode || (i === 0 ? 'weak' : 'unseen'), Math.min(20, Math.max(5, Number(b.count || 10))));
              }}
            >
              Launch Block &rarr;
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}

/* =========================================================================
   5B. CONCEPTUAL FRAMEWORK SECTION (All 8 Papers — Non-Basic Nuances)
   ========================================================================= */
function ConceptualFrameworkView({ summary, activeSubject }) {
  const s = summary || {};
  const papers = Array.isArray(s.by_paper) ? s.by_paper : [];
  const activeId = activeSubject ? Number(activeSubject.id) : 0;
  const activeCard = papers.find((p) => Number(p.subject_id) === activeId) || null;

  const launchPaper = (p, mode = 'conceptual') => {
    window.app?.startPracticeSession?.(mode, Math.max(10, p.total), null, null, {
      subjectId: p.subject_id,
      scope: 'subject',
      openPracticeTab: true,
    });
  };

  const launchAll = (mode = 'conceptual') => {
    window.app?.startPracticeSession?.(mode, Math.min(20, Math.max(10, s.total || 20)), null, null, {
      scope: 'all',
      openPracticeTab: true,
    });
  };

  return (
    <div className="pl-react-enter">
      <div className="page-header">
        <div>
          <h2 className="page-header__title">Conceptual Framework</h2>
          <p className="page-header__subtitle">
            Non-basic principles, standard logic, statutory doctrines, and cross-chapter nuances across all 8 papers.
          </p>
        </div>
        <div className="page-header__actions">
          {activeCard && (
            <button type="button" className="btn btn-secondary" onClick={() => launchPaper(activeCard)}>
              Drill {activeCard.label} ({activeCard.total})
            </button>
          )}
          <button type="button" className="btn btn-primary" onClick={() => launchAll('conceptual')}>
            Drill All 8 Papers (Mixed)
          </button>
        </div>
      </div>

      <div className="pl-cf-kpis">
        <div className="card pl-cf-kpi">
          <div className="pl-kicker">Total Bank</div>
          <div className="pl-cf-kpi-val">{fmtIN(s.total || 0)}</div>
          <div className="pl-cf-kpi-sub">Conceptual MCQs</div>
        </div>
        <div className="card pl-cf-kpi">
          <div className="pl-kicker">Attempted</div>
          <div className="pl-cf-kpi-val">{fmtIN(s.attempted || 0)}</div>
          <div className="pl-cf-kpi-sub">{fmtIN(s.unseen || 0)} unseen</div>
        </div>
        <div className="card pl-cf-kpi">
          <div className="pl-kicker">Mastered</div>
          <div className="pl-cf-kpi-val">{fmtIN(s.mastered || 0)}</div>
          <div className="pl-cf-kpi-sub">{s.total ? `${Math.round(((s.mastered || 0) / s.total) * 100)}%` : '0%'} coverage</div>
        </div>
        <div className="card pl-cf-kpi">
          <div className="pl-kicker">Due / Weak</div>
          <div className="pl-cf-kpi-val">{fmtIN(s.weak || 0)}</div>
          <button type="button" className="btn btn-ghost btn-sm pl-cf-mini-cta" onClick={() => launchAll('conceptual_due')}>
            Drill Unmastered &rarr;
          </button>
        </div>
      </div>

      {papers.length === 0 ? (
        <div className="empty-state">
          <p>No Conceptual Framework questions are available yet.</p>
          <button type="button" className="btn btn-primary btn-sm" onClick={() => window.app?.loadConceptualTab?.()}>Reload</button>
        </div>
      ) : (
        <div className="pl-cf-grid">
          {papers.map((p) => {
            const pct = p.total > 0 ? Math.round(((p.mastered || 0) / p.total) * 100) : 0;
            const isActive = Number(p.subject_id) === activeId;
            const cleanName = String(p.name || '')
              .replace(/\s*\(SPOM Set [AB]\)\s*/i, '')
              .replace(/\s*\(Multidisciplinary Case Study\)\s*/i, '')
              .trim();
            return (
              <div key={p.set_name} className={`card pl-cf-card${isActive ? ' is-active' : ''}`}>
                <div className="card-body pl-cf-card-body">
                  <div className="pl-cf-card-head">
                    <div>
                      <div className="pl-kicker">{p.label}{isActive ? ' · Active' : ''}</div>
                      <h3 className="pl-cf-card-title">{cleanName}</h3>
                    </div>
                    <span className="badge badge-neutral">{p.total} Qs</span>
                  </div>

                  <div className="pl-cf-bar" aria-hidden="true">
                    <div className="pl-cf-bar-fill" style={{ width: `${pct}%` }} />
                  </div>
                  <div className="pl-cf-meta">
                    <span>{fmtIN(p.attempted)} attempted · {fmtIN(p.mastered)} mastered</span>
                    {p.weak > 0 && <span className="badge badge-warning">{p.weak} weak</span>}
                  </div>

                  {Array.isArray(p.themes) && p.themes.length > 0 && (
                    <div className="pl-cf-chips">
                      {p.themes.map((t) => (
                        <span key={t} className="pl-cf-chip">{t}</span>
                      ))}
                    </div>
                  )}

                  <div className="pl-cf-card-actions">
                    <button type="button" className="btn btn-primary btn-sm" onClick={() => launchPaper(p, 'conceptual')}>
                      Drill {p.total} Qs
                    </button>
                    <button type="button" className="btn btn-secondary btn-sm" onClick={() => launchPaper(p, 'conceptual_due')}>
                      Unmastered
                    </button>
                  </div>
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
   6. COMMAND PALETTE OVERLAY (Ctrl+K)
   ========================================================================= */
function GlobalOverlays() {
  const [open, setOpen] = useState(false);
  const [subjects, setSubjects] = useState([]);
  const [search, setSearch] = useState('');
  const [cmdIdx, setCmdIdx] = useState(0);
  const inputRef = useRef(null);

  useEffect(() => {
    window.plReact._openCmdk = () => {
      if (window.plSubjectCtx) setSubjects(window.plSubjectCtx.getSubjects());
      setSearch('');
      setCmdIdx(0);
      setOpen(true);
      document.body.classList.add('modal-open');
    };
    const onKey = (e) => {
      if (e.key === 'Escape' && open) {
        e.preventDefault();
        setOpen(false);
        document.body.classList.remove('modal-open');
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open]);

  useEffect(() => {
    if (open && inputRef.current) {
      setTimeout(() => {
        try { inputRef.current.focus({ preventScroll: true }); } catch (e) {}
      }, 20);
    }
  }, [open]);

  const close = () => {
    setOpen(false);
    document.body.classList.remove('modal-open');
  };

  const ql = search.trim().toLowerCase();
  const cmdItems = useMemo(() => {
    if (!open) return [];
    const base = [
      { label: "Start Today's Session", hint: 'Practice', fn: () => { close(); window.plFeatures?.startTodaySession?.(); } },
      { label: 'Unified Review Queue (Due + Mistakes + Starred)', hint: 'Revision', fn: () => { close(); window.plFeatures?.openReviewQueue?.(); } },
      { label: 'My Private Notes (Search & Export)', hint: 'Notes', fn: () => { close(); window.plFeatures?.openNotesDrawer?.(); } },
      { label: 'One-Page Revision Sheet (Print / PDF)', hint: 'Print', fn: () => { close(); window.plFeatures?.openRevisionSheet?.(); } },
      { label: 'Quick 10Q Practice Drill', hint: 'Practice', fn: () => { close(); window.app?.showTab?.('practice'); window.app?.startPracticeSession?.('mixed', 10); } },
      { label: 'Open Conceptual Framework (All 8 Papers)', hint: 'Conceptual', fn: () => { close(); window.app?.showTab?.('conceptual'); } },
      { label: 'Open Mistakes Book', hint: 'Navigate', fn: () => { close(); window.app?.showTab?.('mistakes'); } },
      { label: 'Open CA Final Study Room (Targets, Calendar, Pomodoro)', hint: 'Study Room', fn: () => { close(); window.app?.showTab?.('study-room'); } },
      { label: 'Open Mocks', hint: 'Navigate', fn: () => { close(); window.app?.showTab?.('mocks'); } },
      { label: 'Open Progress & Mastery', hint: 'Navigate', fn: () => { close(); window.app?.showTab?.('progress'); } },
      { label: 'Toggle Light / Dark Theme', hint: 'Theme', fn: () => { close(); window.app?.toggleTheme?.(); } },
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
  }, [open, subjects, ql]);

  if (!open) return null;

  return (
    <div className="ui-modal-backdrop active" role="dialog" aria-modal="true" aria-label="Quick Command Palette" onClick={(e) => { if (e.target === e.currentTarget) close(); }}>
      <div className="ui-modal" style={{ maxWidth: '600px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
          <h3 style={{ margin: 0 }}>Quick Command Palette</h3>
          <button type="button" className="btn btn-ghost btn-sm" onClick={close} aria-label="Close">✕</button>
        </div>
        <input
          ref={inputRef}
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

function mountShell() {
  const barHost = document.getElementById('pl-paper-bar');
  if (barHost) _getRoot(barHost).render(<InlinePaperBar />);

  let ovHost = document.getElementById('pl-react-overlay-host');
  if (!ovHost) {
    ovHost = document.createElement('div');
    ovHost.id = 'pl-react-overlay-host';
    document.body.appendChild(ovHost);
  }
  _getRoot(ovHost).render(<GlobalOverlays />);
}

window.plReact = {
  _openCmdk: null,
  _syncPaperBar: null,
  renderDashboard(hostEl, data, subject) {
    if (!hostEl) return;
    const tabHome = document.getElementById('tab-home');
    if (tabHome) tabHome.classList.add('pl-react-active');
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
  renderConceptual(hostEl, summary, activeSubject) {
    if (!hostEl) return;
    _getRoot(hostEl).render(<ConceptualFrameworkView summary={summary} activeSubject={activeSubject} />);
  },
  renderStudyRoom(hostEl) {
    if (!hostEl) return;
    if (window.plStudyRoom && window.plStudyRoom.render) {
      window.plStudyRoom.render(hostEl);
      return;
    }
    if (window.app && window.app._ensureStudyRoomLoaded) {
      hostEl.innerHTML = '<div class="sr-lazy-skeleton" style="padding:24px"><div class="skeleton" style="height:260px;border-radius:12px"></div></div>';
      window.app._ensureStudyRoomLoaded().then(() => {
        if (window.plStudyRoom && window.plStudyRoom.render) {
          window.plStudyRoom.render(hostEl);
        }
      });
    }
  },
  refreshPaperBar() {
    mountShell();
    window.plReact._syncPaperBar?.();
  },
  openCommandPalette() {
    mountShell();
    setTimeout(() => window.plReact._openCmdk?.(), 0);
  },
};

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', mountShell);
} else {
  mountShell();
}
