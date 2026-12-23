import React, { useMemo } from 'react';
import { fmtDateOrdinalShort, fmtMinutes, fmtNumIN, todayISO } from '../utils.js';

export default function AnalyticsPanel({
  subjects = [],
  sessions = [],
  streaks = {},
  stats = {},
  mission = {},
  examDate = null,
}) {
  const activeSubjects = useMemo(() => subjects.filter((s) => s.is_active !== false), [subjects]);

  const { totalFocusMins, weekMins, monthMins } = useMemo(() => {
    const focus = sessions.filter((s) => s.mode === 'focus');
    const now = new Date();
    const wkCut = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 6).toISOString().slice(0, 10);
    const moCut = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 29).toISOString().slice(0, 10);
    let tot = 0; let wk = 0; let mo = 0;
    focus.forEach((s) => {
      const m = Number(s.duration_minutes || 0);
      const d = String(s.session_date || '').slice(0, 10);
      tot += m;
      if (d >= wkCut) wk += m;
      if (d >= moCut) mo += m;
    });
    return { totalFocusMins: tot, weekMins: wk, monthMins: mo };
  }, [sessions]);

  const last14 = useMemo(() => {
    const out = [];
    const now = new Date();
    for (let i = 13; i >= 0; i -= 1) {
      const dt = new Date(now.getFullYear(), now.getMonth(), now.getDate() - i);
      const iso = `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}-${String(dt.getDate()).padStart(2, '0')}`;
      const mins = sessions
        .filter((s) => s.mode === 'focus' && String(s.session_date || '').slice(0, 10) === iso)
        .reduce((acc, s) => acc + Number(s.duration_minutes || 0), 0);
      out.push({ iso, label: iso === todayISO() ? 'T' : fmtDateOrdinalShort(iso, false).split(' ')[0].replace(/\D/g, ''), mins });
    }
    return out;
  }, [sessions]);

  const last7Days = last14.slice(-7);
  const maxDayMins = Math.max(30, ...last7Days.map((d) => d.mins));
  const sparkMax = Math.max(30, ...last14.map((d) => d.mins));
  const sparkPts = last14.map((d, i) => {
    const x = (i / 13) * 280;
    const y = 44 - (d.mins / sparkMax) * 38;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(' ');

  const pace = useMemo(() => {
    const doneTopics = activeSubjects.reduce((acc, s) => acc + Number(s.checklist_completed || 0), 0);
    const totalTopics = activeSubjects.reduce((acc, s) => acc + Number(s.checklist_total || 0), 0);
    if (!examDate || !totalTopics) return null;
    const today = new Date();
    const tParts = String(examDate).slice(0, 10).split('-').map(Number);
    const daysLeft = Math.max(1, Math.round((new Date(tParts[0], tParts[1] - 1, tParts[2]) - new Date(today.getFullYear(), today.getMonth(), today.getDate())) / 86400000));
    const rem = Math.max(0, totalTopics - doneTopics);
    return { doneTopics, totalTopics, daysLeft, neededPerDay: (rem / daysLeft).toFixed(2) };
  }, [activeSubjects, examDate]);

  return (
    <div className="sr-stack">
      <div className="sr-an-kpis">
        <div className="card sr-an-kpi">
          <span className="sr-label-caps">This Week</span>
          <strong>{fmtMinutes(weekMins)}</strong>
          <span className="sr-muted" style={{ fontSize: 11 }}>30d: {fmtMinutes(monthMins)}</span>
        </div>
        <div className="card sr-an-kpi">
          <span className="sr-label-caps">Streak</span>
          <strong>{fmtNumIN(streaks.current_streak || 0)}d</strong>
          <span className="sr-muted" style={{ fontSize: 11 }}>Best {fmtNumIN(streaks.longest_streak || 0)}d</span>
        </div>
        <div className="card sr-an-kpi">
          <span className="sr-label-caps">Milestones</span>
          <strong>{mission.completed_count || 0} / {mission.total_milestones || 4}</strong>
          <span className="sr-muted" style={{ fontSize: 11 }}>All-time: {fmtMinutes(totalFocusMins)}</span>
        </div>
        <div className="card sr-an-kpi">
          <span className="sr-label-caps">Mocks Done</span>
          <strong>{fmtNumIN(stats.mocks_completed || 0)}</strong>
          {pace && <span className="sr-muted" style={{ fontSize: 11 }}>Pace: {pace.neededPerDay} top/d</span>}
        </div>
      </div>

      {/* Pure SVG 14-day Trend Sparkline */}
      <div className="card sr-panel">
        <div className="sr-panel-head">
          <h4 className="sr-panel-title">14-Day Focus Trend</h4>
          <span className="sr-muted" style={{ fontSize: 11.5 }}>{fmtMinutes(last14.reduce((a, b) => a + b.mins, 0))}</span>
        </div>
        <svg viewBox="0 0 280 50" className="sr-sparkline" role="img" aria-label="14-day focus trend">
          <polyline fill="none" stroke="var(--ds-bronze)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" points={sparkPts} />
          {last14.map((d, i) => (
            <circle key={d.iso} cx={(i / 13) * 280} cy={44 - (d.mins / sparkMax) * 38} r="2.2" fill="var(--ds-text)">
              <title>{`${d.iso}: ${fmtMinutes(d.mins)}`}</title>
            </circle>
          ))}
        </svg>
      </div>

      <div className="card sr-panel">
        <h4 className="sr-panel-title">Last 7 Days Focus</h4>
        <div className="sr-bar-chart">
          {last7Days.map((d) => (
            <div key={d.iso} className="sr-bar-col">
              <span className="sr-bar-val">{d.mins ? fmtMinutes(d.mins) : ''}</span>
              <div className="sr-bar-track">
                <div className="sr-bar-fill" style={{ height: `${Math.round((d.mins / maxDayMins) * 100)}%` }} />
              </div>
              <span className="sr-bar-lbl">{d.label}</span>
            </div>
          ))}
        </div>
      </div>

      <div className="card sr-panel">
        <h4 className="sr-panel-title">Subject Balance</h4>
        <div className="sr-list">
          {activeSubjects.map((s) => (
            <div key={s.code} className="sr-an-subj">
              <div className="sr-an-subj-head">
                <strong>{s.code === 'LAW_SPOM' ? 'SPOM Set A' : s.code === 'SCPM_SPOM' ? 'SPOM Set B' : `P${s.paper_number} · ${s.code}`}</strong>
                <span className="sr-muted">{fmtMinutes(s.focus_minutes)} · {s.overall_pct}%</span>
              </div>
              <div className="ui-progress">
                <div className="ui-progress__fill" style={{ width: `${s.overall_pct}%` }} />
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
