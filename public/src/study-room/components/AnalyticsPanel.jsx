import React, { useMemo } from 'react';
import { fmtDateOrdinalShort, fmtMinutes, fmtNumIN, todayISO } from '../utils.js';

export default function AnalyticsPanel({
  subjects = [],
  sessions = [],
  streaks = {},
  stats = {},
  mission = {},
}) {
  const activeSubjects = useMemo(() => subjects.filter((s) => s.is_active !== false), [subjects]);

  const totalFocusMins = useMemo(
    () => sessions.filter((s) => s.mode === 'focus').reduce((acc, s) => acc + Number(s.duration_minutes || 0), 0),
    [sessions]
  );

  const last7Days = useMemo(() => {
    const out = [];
    const now = new Date();
    for (let i = 6; i >= 0; i -= 1) {
      const dt = new Date(now.getFullYear(), now.getMonth(), now.getDate() - i);
      const iso = `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}-${String(dt.getDate()).padStart(2, '0')}`;
      const mins = sessions
        .filter((s) => s.mode === 'focus' && String(s.session_date || '').slice(0, 10) === iso)
        .reduce((acc, s) => acc + Number(s.duration_minutes || 0), 0);
      out.push({ iso, label: iso === todayISO() ? 'Today' : fmtDateOrdinalShort(iso, false).split(' ')[0], mins });
    }
    return out;
  }, [sessions]);

  const maxDayMins = Math.max(30, ...last7Days.map((d) => d.mins));

  return (
    <div className="sr-stack">
      <div className="sr-an-kpis">
        <div className="card sr-an-kpi">
          <span className="sr-label-caps">Total Focus</span>
          <strong>{fmtMinutes(totalFocusMins)}</strong>
        </div>
        <div className="card sr-an-kpi">
          <span className="sr-label-caps">Streak</span>
          <strong>{fmtNumIN(streaks.current_streak || 0)}d</strong>
          <span className="sr-muted" style={{ fontSize: 11 }}>Best {fmtNumIN(streaks.longest_streak || 0)}d</span>
        </div>
        <div className="card sr-an-kpi">
          <span className="sr-label-caps">Milestones</span>
          <strong>{mission.completed_count || 0} / {mission.total_milestones || 4}</strong>
        </div>
        <div className="card sr-an-kpi">
          <span className="sr-label-caps">Mocks Done</span>
          <strong>{fmtNumIN(stats.mocks_completed || 0)}</strong>
        </div>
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
        <h4 className="sr-panel-title">Active Subjects</h4>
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
