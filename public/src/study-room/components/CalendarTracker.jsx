import React, { useState, useMemo } from 'react';
import { SUBJECT_LABEL_MAP, fmtDateIN, fmtMinutes, todayISO } from '../utils.js';
import { IconChevLeft, IconChevRight, IconCheck } from '../icons.jsx';

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const MONTH_NAMES = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

function toIso(y, m, d) {
  return `${y}-${String(m + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
}

export default function CalendarTracker({ calendar = {}, targets = [], onToggleTarget, onSelectDate }) {
  const todayStr = todayISO();
  const now = new Date();
  const [cursor, setCursor] = useState({ year: now.getFullYear(), month: now.getMonth() });
  const [selectedDate, setSelectedDate] = useState(todayStr);

  const cells = useMemo(() => {
    const first = new Date(cursor.year, cursor.month, 1);
    const startOffset = (first.getDay() + 6) % 7; // Monday = 0
    const daysInMonth = new Date(cursor.year, cursor.month + 1, 0).getDate();
    const out = [];
    for (let i = 0; i < startOffset; i += 1) {
      out.push(null);
    }
    for (let d = 1; d <= daysInMonth; d += 1) {
      const iso = toIso(cursor.year, cursor.month, d);
      const info = calendar[iso] || { total_targets: 0, completed_targets: 0, focus_minutes: 0, status: 'none' };
      out.push({ day: d, iso, ...info });
    }
    return out;
  }, [cursor, calendar]);

  const monthStats = useMemo(() => {
    let completeDays = 0;
    let partialDays = 0;
    let focusMins = 0;
    cells.forEach((c) => {
      if (!c) return;
      if (c.status === 'complete') completeDays += 1;
      else if (c.status === 'partial') partialDays += 1;
      focusMins += Number(c.focus_minutes || 0);
    });
    return { completeDays, partialDays, focusMins };
  }, [cells]);

  const selectedTargets = useMemo(() => targets.filter((t) => t.target_date === selectedDate), [targets, selectedDate]);
  const selectedInfo = calendar[selectedDate] || { total_targets: 0, completed_targets: 0, focus_minutes: 0, sessions_count: 0 };

  const shiftMonth = (delta) => {
    setCursor((prev) => {
      const dt = new Date(prev.year, prev.month + delta, 1);
      return { year: dt.getFullYear(), month: dt.getMonth() };
    });
  };

  const handlePick = (iso) => {
    setSelectedDate(iso);
    if (onSelectDate) onSelectDate(iso);
  };

  return (
    <div className="card sr-panel">
      <div className="sr-panel-head">
        <div>
          <h3 className="sr-panel-title">Calendar Tracker</h3>
          <p className="sr-muted">
            {MONTH_NAMES[cursor.month]} {cursor.year} · {monthStats.completeDays} complete · {monthStats.partialDays} active · {fmtMinutes(monthStats.focusMins)} focused
          </p>
        </div>
        <div className="sr-cal-nav">
          <button type="button" className="btn btn-secondary btn-sm sr-icon-btn" aria-label="Previous month" onClick={() => shiftMonth(-1)}>
            <IconChevLeft />
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => {
              const t = new Date();
              setCursor({ year: t.getFullYear(), month: t.getMonth() });
              handlePick(todayStr);
            }}
          >
            Today
          </button>
          <button type="button" className="btn btn-secondary btn-sm sr-icon-btn" aria-label="Next month" onClick={() => shiftMonth(1)}>
            <IconChevRight />
          </button>
        </div>
      </div>

      <div className="sr-cal-legend">
        <span><i className="sr-cal-dot is-complete" />Complete</span>
        <span><i className="sr-cal-dot is-partial" />Partial / Focus</span>
        <span><i className="sr-cal-dot is-planned" />Planned</span>
      </div>

      <div className="sr-cal-grid" role="grid" aria-label="Study completion calendar">
        {WEEKDAYS.map((w) => (
          <div key={w} className="sr-cal-weekday">{w}</div>
        ))}
        {cells.map((cell, idx) => {
          if (!cell) return <div key={`empty-${idx}`} className="sr-cal-cell is-empty" />;
          const isToday = cell.iso === todayStr;
          const isSelected = cell.iso === selectedDate;
          return (
            <button
              key={cell.iso}
              type="button"
              className={`sr-cal-cell is-${cell.status} ${isToday ? 'is-today' : ''} ${isSelected ? 'is-selected' : ''}`}
              onClick={() => handlePick(cell.iso)}
              aria-label={`${fmtDateIN(cell.iso)}: ${cell.completed_targets}/${cell.total_targets} targets, ${cell.focus_minutes} minutes`}
            >
              <span className="sr-cal-day">{cell.day}</span>
              {(cell.total_targets > 0 || cell.focus_minutes > 0) && (
                <span className="sr-cal-meta">
                  {cell.total_targets > 0 ? `${cell.completed_targets}/${cell.total_targets}` : fmtMinutes(cell.focus_minutes)}
                </span>
              )}
            </button>
          );
        })}
      </div>

      <div className="sr-cal-detail">
        <div className="sr-cal-detail-head">
          <strong>{fmtDateIN(selectedDate)}</strong>
          <span className="sr-muted">
            {selectedInfo.completed_targets || 0}/{selectedInfo.total_targets || 0} targets · {fmtMinutes(selectedInfo.focus_minutes || 0)} focused
          </span>
        </div>
        {selectedTargets.length === 0 ? (
          <p className="sr-muted" style={{ margin: '6px 0 0' }}>No targets scheduled for this day.</p>
        ) : (
          <div className="sr-list" style={{ marginTop: 8 }}>
            {selectedTargets.map((t) => {
              const done = t.status === 'completed';
              return (
                <div key={t.id} className={`sr-item sr-item--compact ${done ? 'is-done' : ''}`}>
                  <button
                    type="button"
                    className={`sr-check-btn ${done ? 'is-checked' : ''}`}
                    aria-label={done ? 'Mark pending' : 'Mark complete'}
                    onClick={() => onToggleTarget(t.id)}
                  >
                    {done && <IconCheck style={{ width: 14, height: 14 }} />}
                  </button>
                  <div className="sr-item-body">
                    <div className="sr-item-title">{t.title}</div>
                    <div className="sr-item-meta">
                      <span className="badge badge-info">{SUBJECT_LABEL_MAP[t.subject_code] || t.subject_code}</span>
                      <span>{t.period}</span>
                      <span>{fmtMinutes(t.target_minutes)}</span>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
