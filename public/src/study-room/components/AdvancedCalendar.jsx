import React, { useState, useEffect, useMemo, useCallback, memo } from 'react';
import {
  SUBJECT_LABEL_MAP,
  fmtClock,
  fmtDateOrdinal,
  fmtDateOrdinalShort,
  fmtDateWithDayOrdinal,
  fmtTimePref,
  getActiveSubjectOptions,
  todayISO,
} from '../utils.js';
import { IconChevLeft, IconChevRight, IconClose, IconPlus, IconTrash } from '../icons.jsx';

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const MONTH_NAMES = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

const CAT_LABELS = {
  study: 'Study',
  revision: 'Revision',
  focus: 'Focus',
  exam: 'Exam / Milestone',
  custom: 'Custom',
};

function toIso(dt) {
  return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}-${String(dt.getDate()).padStart(2, '0')}`;
}

function parseIso(iso) {
  const [y, m, d] = String(iso || todayISO()).slice(0, 10).split('-').map(Number);
  return new Date(y, (m || 1) - 1, d || 1);
}

function getWeekStart(dt) {
  const copy = new Date(dt.getFullYear(), dt.getMonth(), dt.getDate());
  const offset = (copy.getDay() + 6) % 7; // Monday = 0
  copy.setDate(copy.getDate() - offset);
  return copy;
}

const LiveClock = memo(function LiveClock({ clockFormat, onToggleFormat }) {
  const [nowTick, setNowTick] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNowTick(new Date()), 1000);
    return () => clearInterval(id);
  }, []);
  return (
    <div className="sr-live-clock">
      <div>
        <strong className="sr-live-time">{fmtClock(nowTick, clockFormat)}</strong>
        <div className="sr-live-date">{fmtDateWithDayOrdinal(nowTick)}</div>
      </div>
      <button
        type="button"
        className="sr-micro-btn sr-micro-btn--outline"
        onClick={onToggleFormat}
        title="Toggle 12h / 24h clock"
      >
        {clockFormat.toUpperCase()}
      </button>
    </div>
  );
});

function AdvancedCalendar({
  events = [],
  targets = [],
  revisions = [],
  sessions = [],
  milestones = [],
  icaiSchedule,
  personalization,
  settings,
  dbChapters = [],
  expanded = false,
  onSaveSettings,
  onUpsertEvent,
  onMoveEvent,
  onDeleteEvent,
  onToggleTarget,
}) {
  const todayStr = todayISO();
  const clockFormat = settings?.clock_format || '12h';
  const view = settings?.calendar_view || 'month';
  const activeSubjects = useMemo(() => getActiveSubjectOptions(personalization), [personalization]);
  const activeCodes = useMemo(() => new Set(activeSubjects.map((s) => s.code)), [activeSubjects]);

  const [cursorIso, setCursorIso] = useState(todayStr);
  const [selectedDate, setSelectedDate] = useState(todayStr);
  const [dragEvent, setDragEvent] = useState(null);
  const [dropDate, setDropDate] = useState(null);

  // Event editor modal
  const [evModal, setEvModal] = useState(false);
  const [evForm, setEvForm] = useState(null);
  const [saving, setSaving] = useState(false);

  // Build unified calendar items map keyed by YYYY-MM-DD
  const itemsByDate = useMemo(() => {
    const map = {};
    const add = (iso, item) => {
      if (!iso) return;
      const key = String(iso).slice(0, 10);
      if (!map[key]) map[key] = [];
      map[key].push(item);
    };

    events.forEach((e) => {
      add(e.event_date, {
        uid: `ev-${e.id}`,
        id: e.id,
        kind: 'event',
        draggable: true,
        title: e.title,
        category: e.category || 'study',
        subject_code: e.subject_code,
        chapter_code: e.chapter_code || '',
        date: e.event_date,
        start_time: e.start_time || '',
        end_time: e.end_time || '',
        duration_minutes: e.duration_minutes || 60,
        status: e.status || 'scheduled',
        notes: e.notes || '',
        updated_at: e.updated_at || '',
      });
    });

    targets.forEach((t) => {
      add(t.target_date, {
        uid: `tgt-${t.id}`,
        id: t.id,
        kind: 'target',
        draggable: false,
        title: t.title,
        category: 'study',
        subject_code: t.subject_code,
        date: t.target_date,
        start_time: '',
        status: t.status || 'pending',
      });
    });

    revisions.forEach((r) => {
      if (r.status === 'completed') return;
      add(r.due_date, {
        uid: `rev-${r.id}`,
        id: r.id,
        kind: 'revision',
        draggable: false,
        title: `Rev · ${r.topic_title}`,
        category: 'revision',
        subject_code: r.subject_code,
        date: r.due_date,
        start_time: '',
        status: r.status,
      });
    });

    sessions.forEach((s) => {
      if (s.mode !== 'focus') return;
      add(s.session_date, {
        uid: `ses-${s.id}`,
        id: s.id,
        kind: 'session',
        draggable: false,
        title: `${SUBJECT_LABEL_MAP[s.subject_code] || s.subject_code} · ${s.duration_minutes}m`,
        category: 'focus',
        subject_code: s.subject_code,
        date: s.session_date,
        start_time: '',
        status: 'completed',
      });
    });

    milestones.forEach((m) => {
      if (!m.target_date) return;
      add(m.target_date, {
        uid: `ms-${m.id}`,
        kind: 'milestone',
        draggable: false,
        title: m.title,
        category: 'exam',
        date: m.target_date,
        start_time: '',
        status: m.completed ? 'completed' : 'scheduled',
      });
    });

    (icaiSchedule?.ca_final?.papers || []).forEach((p) => {
      if (!activeCodes.has(p.code)) return;
      add(p.date, {
        uid: `ex-${p.code}`,
        kind: 'exam',
        draggable: false,
        title: `P${p.paper_number} ${p.code} Exam`,
        category: 'exam',
        subject_code: p.code,
        date: p.date,
        start_time: p.start_time_ist || '14:00',
        end_time: p.end_time_ist || '17:00',
        status: 'scheduled',
      });
    });

    Object.keys(map).forEach((k) => {
      map[k].sort((a, b) => (a.start_time || '99:99').localeCompare(b.start_time || '99:99'));
    });
    return map;
  }, [events, targets, revisions, sessions, milestones, icaiSchedule, activeCodes]);

  const cursorDt = useMemo(() => parseIso(cursorIso), [cursorIso]);

  const setView = (nextView) => {
    if (nextView === view) return;
    onSaveSettings({ calendar_view: nextView });
  };

  const navigate = (delta) => {
    const dt = parseIso(cursorIso);
    if (view === 'month') dt.setMonth(dt.getMonth() + delta);
    else if (view === 'week') dt.setDate(dt.getDate() + delta * 7);
    else if (view === 'day') dt.setDate(dt.getDate() + delta);
    else dt.setDate(dt.getDate() + delta * 14);
    const iso = toIso(dt);
    setCursorIso(iso);
    if (view === 'day') setSelectedDate(iso);
  };

  const openCreate = (dateIso = selectedDate) => {
    setEvForm({
      id: null,
      title: '',
      category: 'study',
      subject_code: activeSubjects[0]?.code || 'FR',
      chapter_code: '',
      event_date: dateIso || todayStr,
      start_time: '09:00',
      end_time: '10:30',
      duration_minutes: 90,
      notes: '',
      status: 'scheduled',
      expected_updated_at: '',
    });
    setEvModal(true);
  };

  const openItem = (item) => {
    if (item.kind === 'event') {
      setEvForm({
        id: item.id,
        title: item.title,
        category: item.category,
        subject_code: item.subject_code || activeSubjects[0]?.code || 'FR',
        chapter_code: item.chapter_code || '',
        event_date: item.date,
        start_time: item.start_time || '',
        end_time: item.end_time || '',
        duration_minutes: item.duration_minutes || 60,
        notes: item.notes || '',
        status: item.status || 'scheduled',
        expected_updated_at: item.updated_at || '',
      });
      setEvModal(true);
    } else if (item.kind === 'target') {
      onToggleTarget(item.id);
    }
  };

  const handleSaveEvent = async (e) => {
    e.preventDefault();
    if (!evForm?.title?.trim()) return;
    setSaving(true);
    try {
      await onUpsertEvent(evForm);
      setEvModal(false);
    } finally {
      setSaving(false);
    }
  };

  const handleDropOnDate = async (targetIso) => {
    setDropDate(null);
    if (!dragEvent || dragEvent.date === targetIso) {
      setDragEvent(null);
      return;
    }
    const moving = dragEvent;
    setDragEvent(null);
    await onMoveEvent({ id: moving.id, event_date: targetIso });
  };

  const toggleClockFormat = useCallback(() => {
    onSaveSettings({ clock_format: clockFormat === '12h' ? '24h' : '12h' });
  }, [onSaveSettings, clockFormat]);

  const monthCells = useMemo(() => {
    if (view !== 'month') return [];
    const first = new Date(cursorDt.getFullYear(), cursorDt.getMonth(), 1);
    const offset = (first.getDay() + 6) % 7;
    const count = new Date(cursorDt.getFullYear(), cursorDt.getMonth() + 1, 0).getDate();
    const out = [];
    for (let i = 0; i < offset; i += 1) out.push(null);
    for (let d = 1; d <= count; d += 1) {
      const iso = toIso(new Date(cursorDt.getFullYear(), cursorDt.getMonth(), d));
      out.push({ day: d, iso, items: itemsByDate[iso] || [] });
    }
    return out;
  }, [view, cursorDt, itemsByDate]);

  const weekDays = useMemo(() => {
    if (view !== 'week') return [];
    const start = getWeekStart(cursorDt);
    return Array.from({ length: 7 }, (_, i) => {
      const dt = new Date(start.getFullYear(), start.getMonth(), start.getDate() + i);
      const iso = toIso(dt);
      return { iso, dt, label: WEEKDAYS[i], num: dt.getDate(), items: itemsByDate[iso] || [] };
    });
  }, [view, cursorDt, itemsByDate]);

  const agendaDays = useMemo(() => {
    if (view !== 'agenda') return [];
    const start = parseIso(cursorIso);
    const list = [];
    for (let i = 0; i < 30; i += 1) {
      const dt = new Date(start.getFullYear(), start.getMonth(), start.getDate() + i);
      const iso = toIso(dt);
      const its = itemsByDate[iso] || [];
      if (its.length > 0 || iso === todayStr) list.push({ iso, items: its });
    }
    return list;
  }, [view, cursorIso, itemsByDate, todayStr]);

  const selectedItems = itemsByDate[selectedDate] || [];

  const evChapters = useMemo(() => {
    if (!evForm?.subject_code) return [];
    const sc = evForm.subject_code.toUpperCase();
    return dbChapters.filter((ch) => {
      const sn = String(ch.set_name || '').toUpperCase();
      return (sc === 'LAW_SPOM' && sn === 'A') || (sc === 'SCPM_SPOM' && sn === 'B') || sn === sc || String(ch.code || '').toUpperCase().startsWith(`${sc}_`);
    });
  }, [evForm?.subject_code, dbChapters]);

  const headerTitle = (() => {
    if (view === 'month') return `${MONTH_NAMES[cursorDt.getMonth()]} ${cursorDt.getFullYear()}`;
    if (view === 'week') {
      const s = weekDays[0]?.iso;
      const e = weekDays[6]?.iso;
      return `${fmtDateOrdinalShort(s, false)} – ${fmtDateOrdinalShort(e, true)}`;
    }
    if (view === 'day') return fmtDateOrdinal(selectedDate);
    return 'Next 30 Days';
  })();

  const renderPill = (it) => (
    <button
      key={it.uid}
      type="button"
      draggable={it.draggable}
      onDragStart={() => it.draggable && setDragEvent(it)}
      onDragEnd={() => { setDragEvent(null); setDropDate(null); }}
      className={`sr-ev-pill is-${it.category}${it.status === 'completed' ? ' is-done' : ''}`}
      onClick={() => openItem(it)}
      title={it.draggable ? `${it.title} (drag to reschedule)` : it.title}
    >
      <span className={`sr-ev-dot is-${it.category}`} aria-hidden="true" />
      <span className="sr-ev-pill-txt">
        {it.start_time ? `${fmtTimePref(it.start_time, clockFormat)} ` : ''}
        {it.title}
      </span>
    </button>
  );

  return (
    <aside className={`sr-zone sr-zone-right${expanded ? ' is-expanded' : ''}`} aria-label="Calendar and Live Clock">
      {/* Isolated Live Local Clock (ticks 1Hz without re-rendering calendar grid) */}
      {!expanded && (
        <LiveClock
          clockFormat={clockFormat}
          onToggleFormat={toggleClockFormat}
        />
      )}

      {/* Calendar Controls */}
      <div className="sr-cal-bar">
        <div className="sr-cal-view-seg" role="tablist" aria-label="Calendar view">
          {[
            { id: 'month', short: 'M', full: 'Month' },
            { id: 'week', short: 'W', full: 'Week' },
            { id: 'day', short: 'D', full: 'Day' },
            { id: 'agenda', short: 'A', full: 'Agenda' },
          ].map((v) => (
            <button
              key={v.id}
              type="button"
              role="tab"
              aria-selected={view === v.id}
              aria-label={`${v.full} view`}
              title={v.full}
              className={`sr-view-btn${view === v.id ? ' is-active' : ''}`}
              onClick={() => setView(v.id)}
            >
              {expanded ? v.full : v.short}
            </button>
          ))}
        </div>

        <div className="sr-cal-nav-mini">
          <button type="button" className="sr-micro-btn sr-micro-btn--icon" aria-label="Previous" onClick={() => navigate(-1)}>
            <IconChevLeft style={{ width: 13, height: 13 }} />
          </button>
          <button
            type="button"
            className="sr-micro-btn"
            onClick={() => { setCursorIso(todayStr); setSelectedDate(todayStr); }}
          >
            Today
          </button>
          <button type="button" className="sr-micro-btn sr-micro-btn--icon" aria-label="Next" onClick={() => navigate(1)}>
            <IconChevRight style={{ width: 13, height: 13 }} />
          </button>
          <button
            type="button"
            className="sr-micro-btn sr-micro-btn--outline sr-micro-btn--icon"
            aria-label="Add event"
            title="Add event"
            onClick={() => openCreate(selectedDate)}
          >
            <IconPlus style={{ width: 13, height: 13 }} />
          </button>
        </div>
      </div>

      <div className="sr-cal-heading">{headerTitle}</div>

      {/* MONTH VIEW */}
      {view === 'month' && (
        <div key="month" className="sr-cal-body sr-view-enter">
          <div className="sr-mcal-grid" role="grid">
            {WEEKDAYS.map((w) => (
              <div key={w} className="sr-mcal-wd">{w[0]}</div>
            ))}
            {monthCells.map((cell, idx) => {
              if (!cell) return <div key={`e-${idx}`} className="sr-mcal-cell is-empty" />;
              const isToday = cell.iso === todayStr;
              const isSel = cell.iso === selectedDate;
              const isDrop = dropDate === cell.iso;
              return (
                <button
                  key={cell.iso}
                  type="button"
                  onDragOver={(e) => { e.preventDefault(); setDropDate((prev) => (prev === cell.iso ? prev : cell.iso)); }}
                  onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setDropDate((prev) => (prev === cell.iso ? null : prev)); }}
                  onDrop={(e) => { e.preventDefault(); handleDropOnDate(cell.iso); }}
                  onClick={() => { setSelectedDate(cell.iso); setCursorIso(cell.iso); }}
                  className={`sr-mcal-cell${isToday ? ' is-today' : ''}${isSel ? ' is-selected' : ''}${isDrop ? ' is-drop' : ''}`}
                  aria-label={fmtDateOrdinal(cell.iso)}
                >
                  <span className="sr-mcal-num">{cell.day}</span>
                  {cell.items.length > 0 && (
                    <span className="sr-mcal-dots">
                      {cell.items.slice(0, 3).map((it) => (
                        <i key={it.uid} className={`sr-ev-dot is-${it.category}`} />
                      ))}
                    </span>
                  )}
                </button>
              );
            })}
          </div>

          <div className="sr-cal-day-feed">
            <div className="sr-day-feed-head">
              <strong>{fmtDateOrdinal(selectedDate)}</strong>
              <button type="button" className="sr-link-btn" onClick={() => openCreate(selectedDate)}>+ Event</button>
            </div>
            {selectedItems.length === 0 ? (
              <div className="sr-cal-empty">No events</div>
            ) : (
              <div className="sr-ev-list">
                {selectedItems.map(renderPill)}
              </div>
            )}
          </div>
        </div>
      )}

      {/* WEEK VIEW */}
      {view === 'week' && (
        <div key="week" className="sr-week-list sr-view-enter">
          {weekDays.map((wd) => {
            const isToday = wd.iso === todayStr;
            const isDrop = dropDate === wd.iso;
            return (
              <div
                key={wd.iso}
                className={`sr-week-row${isToday ? ' is-today' : ''}${isDrop ? ' is-drop' : ''}`}
                onDragOver={(e) => { e.preventDefault(); setDropDate((prev) => (prev === wd.iso ? prev : wd.iso)); }}
                onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setDropDate((prev) => (prev === wd.iso ? null : prev)); }}
                onDrop={(e) => { e.preventDefault(); handleDropOnDate(wd.iso); }}
              >
                <button
                  type="button"
                  className="sr-week-date"
                  onClick={() => { setSelectedDate(wd.iso); openCreate(wd.iso); }}
                  title="Add event on this date"
                >
                  <span>{wd.label}</span>
                  <strong>{wd.num}</strong>
                </button>
                <div className="sr-week-events">
                  {wd.items.length === 0 ? <span className="sr-cal-empty">—</span> : wd.items.map(renderPill)}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* DAY VIEW */}
      {view === 'day' && (
        <div key="day" className="sr-day-view sr-view-enter">
          <div className="sr-day-feed-head">
            <strong>{fmtDateOrdinal(selectedDate)}</strong>
            <button type="button" className="sr-link-btn" onClick={() => openCreate(selectedDate)}>+ Add event</button>
          </div>
          {selectedItems.length === 0 ? (
            <div className="sr-cal-empty">No events scheduled.</div>
          ) : (
            <div className="sr-ev-list">
              {selectedItems.map(renderPill)}
            </div>
          )}
        </div>
      )}

      {/* AGENDA VIEW */}
      {view === 'agenda' && (
        <div key="agenda" className="sr-agenda-list sr-view-enter">
          {agendaDays.map((ag) => (
            <div key={ag.iso} className="sr-agenda-group">
              <div className="sr-agenda-date">
                {ag.iso === todayStr ? `Today · ${fmtDateOrdinal(ag.iso)}` : fmtDateOrdinal(ag.iso)}
              </div>
              {ag.items.length === 0 ? (
                <div className="sr-cal-empty">No events</div>
              ) : (
                <div className="sr-ev-list">
                  {ag.items.map(renderPill)}
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Compact Color Legend */}
      <div className="sr-ev-legend">
        <span><i className="sr-ev-dot is-study" />Study</span>
        <span><i className="sr-ev-dot is-revision" />Revision</span>
        <span><i className="sr-ev-dot is-focus" />Focus</span>
        <span><i className="sr-ev-dot is-exam" />Exam</span>
      </div>

      {/* Event Editor Modal */}
      {evModal && evForm && (
        <div className="sr-modal-backdrop" role="dialog" aria-modal="true" aria-label="Calendar event" onClick={() => setEvModal(false)}>
          <div className="sr-modal card" onClick={(e) => e.stopPropagation()}>
            <div className="sr-modal-head">
              <h4 className="sr-modal-title">{evForm.id ? 'Edit Event' : 'New Event'}</h4>
              <button type="button" className="sr-micro-btn sr-micro-btn--icon" aria-label="Close" onClick={() => setEvModal(false)}>
                <IconClose style={{ width: 16, height: 16 }} />
              </button>
            </div>
            <form className="sr-modal-form" onSubmit={handleSaveEvent}>
              <label className="sr-field">
                <span>Title</span>
                <input
                  type="text"
                  className="input"
                  required
                  minLength={2}
                  maxLength={160}
                  value={evForm.title}
                  onChange={(e) => setEvForm((f) => ({ ...f, title: e.target.value }))}
                />
              </label>
              <div className="sr-editor-grid">
                <label className="sr-field">
                  <span>Category</span>
                  <select className="select" value={evForm.category} onChange={(e) => setEvForm((f) => ({ ...f, category: e.target.value }))}>
                    {Object.entries(CAT_LABELS).map(([k, v]) => (
                      <option key={k} value={k}>{v}</option>
                    ))}
                  </select>
                </label>
                <label className="sr-field">
                  <span>Subject</span>
                  <select
                    className="select"
                    value={evForm.subject_code}
                    onChange={(e) => setEvForm((f) => ({ ...f, subject_code: e.target.value, chapter_code: '' }))}
                  >
                    {activeSubjects.map((s) => (
                      <option key={s.code} value={s.code}>{s.label}</option>
                    ))}
                    <option value="GENERAL">General</option>
                  </select>
                </label>
                {evChapters.length > 0 && (
                  <label className="sr-field sr-field--wide">
                    <span>Chapter</span>
                    <select className="select" value={evForm.chapter_code} onChange={(e) => setEvForm((f) => ({ ...f, chapter_code: e.target.value }))}>
                      <option value="">All chapters</option>
                      {evChapters.map((ch) => (
                        <option key={ch.code || ch.name} value={ch.code || ch.name}>{ch.name}</option>
                      ))}
                    </select>
                  </label>
                )}
                <label className="sr-field">
                  <span>Date ({fmtDateOrdinal(evForm.event_date)})</span>
                  <input type="date" className="input" value={evForm.event_date} onChange={(e) => setEvForm((f) => ({ ...f, event_date: e.target.value }))} required />
                </label>
                <label className="sr-field">
                  <span>Time (Start / End)</span>
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6 }}>
                    <input type="time" className="input" value={evForm.start_time} onChange={(e) => setEvForm((f) => ({ ...f, start_time: e.target.value }))} />
                    <input type="time" className="input" value={evForm.end_time} onChange={(e) => setEvForm((f) => ({ ...f, end_time: e.target.value }))} />
                  </div>
                </label>
              </div>
              <label className="sr-field">
                <span>Notes</span>
                <input type="text" className="input" maxLength={500} value={evForm.notes} onChange={(e) => setEvForm((f) => ({ ...f, notes: e.target.value }))} />
              </label>
              <label className="sr-check-row">
                <input
                  type="checkbox"
                  checked={evForm.status === 'completed'}
                  onChange={(e) => setEvForm((f) => ({ ...f, status: e.target.checked ? 'completed' : 'scheduled' }))}
                />
                <span>Completed</span>
              </label>
              <div className="sr-modal-foot" style={{ justifyContent: evForm.id ? 'space-between' : 'flex-end' }}>
                {evForm.id && (
                  <button
                    type="button"
                    className="btn btn-danger btn-sm"
                    onClick={async () => { await onDeleteEvent(evForm.id); setEvModal(false); }}
                  >
                    <IconTrash style={{ width: 13, height: 13 }} />
                    Delete
                  </button>
                )}
                <div style={{ display: 'flex', gap: 8 }}>
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEvModal(false)}>Cancel</button>
                  <button type="submit" className="btn btn-primary btn-sm" disabled={saving}>{saving ? 'Saving...' : 'Save'}</button>
                </div>
              </div>
            </form>
          </div>
        </div>
      )}
    </aside>
  );
}

export default memo(AdvancedCalendar);
