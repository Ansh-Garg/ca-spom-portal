import React, { useState, useEffect, useMemo, useCallback, useRef, memo } from 'react';
import { createPortal } from 'react-dom';
import {
  SUBJECT_LABEL_MAP,
  fmtClock,
  fmtDateOrdinal,
  fmtDateOrdinalShort,
  fmtDateWithDayOrdinal,
  fmtTimePref,
  getActiveSubjectOptions,
  getChaptersForSubject,
  pad2,
  todayISO,
} from '../utils.js';
import { parseQuickEvent } from '../storage.js';
import { IconArrowRight, IconCheck, IconChevLeft, IconChevRight, IconClose, IconCopy, IconEdit, IconFilter, IconPlus, IconTrash } from '../icons.jsx';

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const MONTH_NAMES = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const GRID_START_HOUR = 5;
const GRID_END_HOUR = 23;
const STRIP_START_MIN = 6 * 60;
const STRIP_END_MIN = 23 * 60;
const STRIP_SPAN_MIN = STRIP_END_MIN - STRIP_START_MIN;

function parseTimeMinutes(hhmm) {
  if (!hhmm || !/^\d{2}:\d{2}$/.test(String(hhmm))) return null;
  const [h, m] = String(hhmm).split(':').map(Number);
  if (Number.isNaN(h) || Number.isNaN(m)) return null;
  return h * 60 + m;
}

function formatMinutesHHMM(mins) {
  const clamped = Math.max(0, Math.min(23 * 60 + 55, Math.round(mins)));
  return `${pad2(Math.floor(clamped / 60))}:${pad2(clamped % 60)}`;
}

function fmtHourLabel(hour, clockFormat = '12h') {
  if (clockFormat === '24h') return `${pad2(hour)}:00`;
  const ampm = hour >= 12 ? 'PM' : 'AM';
  return `${hour % 12 || 12} ${ampm}`;
}

function getEventRange(item) {
  const s = parseTimeMinutes(item.start_time);
  if (s === null) return null;
  let e = parseTimeMinutes(item.end_time);
  const fallbackDur = Math.max(30, Number(item.duration_minutes) || 60);
  if (e === null || e <= s) e = Math.min(24 * 60, s + fallbackDur);
  return { startMin: s, endMin: e, durMin: Math.max(15, e - s) };
}

function getExecutionState(item, isToday, nowMin) {
  if (item.status === 'completed') return 'done';
  const range = getEventRange(item);
  if (!range || !isToday) return 'upcoming';
  if (nowMin >= range.startMin && nowMin < range.endMin) return 'active';
  if (nowMin >= range.endMin) return 'past';
  return 'upcoming';
}

function layoutDayBlocks(timedItems) {
  const entries = timedItems
    .map((it) => ({ item: it, range: getEventRange(it) }))
    .filter((x) => x.range)
    .sort((a, b) => a.range.startMin - b.range.startMin || b.range.durMin - a.range.durMin);

  const active = [];
  const placed = entries.map((entry) => {
    for (let i = active.length - 1; i >= 0; i -= 1) {
      if (active[i].endMin <= entry.range.startMin) active.splice(i, 1);
    }
    const used = new Set(active.map((a) => a.col));
    let col = 0;
    while (used.has(col)) col += 1;
    const obj = { ...entry, col, cols: 1 };
    active.push({ endMin: entry.range.endMin, col, ref: obj });
    const maxCols = Math.max(active.length, ...active.map((a) => a.col + 1));
    active.forEach((a) => {
      if (a.ref.cols < maxCols) a.ref.cols = maxCols;
    });
    return obj;
  });
  return placed;
}

function useNowMinutes() {
  const get = () => {
    const n = new Date();
    return n.getHours() * 60 + n.getMinutes();
  };
  const [mins, setMins] = useState(get);
  useEffect(() => {
    const id = setInterval(() => setMins(get()), 30000);
    return () => clearInterval(id);
  }, []);
  return mins;
}

const DayTimeStrip = memo(function DayTimeStrip({
  dateIso,
  isToday,
  items,
  clockFormat,
  onSelectBlock,
  onMoveBlock,
  onCreateAtHour,
  onOpenDayView,
}) {
  const nowMin = useNowMinutes();
  const trackRef = useRef(null);
  const [scrubState, setScrubState] = useState(null); // { item, startMin, endMin, originX, origStart, origEnd }
  const timed = useMemo(() => items.filter((it) => getEventRange(it)), [items]);
  const showNow = isToday && nowMin >= STRIP_START_MIN && nowMin <= STRIP_END_MIN;
  const nowPct = ((nowMin - STRIP_START_MIN) / STRIP_SPAN_MIN) * 100;

  useEffect(() => {
    if (!scrubState) return undefined;
    const onMove = (e) => {
      const rect = trackRef.current?.getBoundingClientRect();
      if (!rect || !rect.width) return;
      const dx = e.clientX - scrubState.originX;
      const snap = e.shiftKey ? 5 : 15;
      const dMin = Math.round(((dx / rect.width) * STRIP_SPAN_MIN) / snap) * snap;
      const dur = scrubState.origEnd - scrubState.origStart;
      const ns = Math.max(STRIP_START_MIN, Math.min(STRIP_END_MIN - dur, scrubState.origStart + dMin));
      setScrubState((prev) => (prev ? { ...prev, startMin: ns, endMin: ns + dur } : null));
    };
    const onUp = () => {
      if (scrubState.startMin !== scrubState.origStart && onMoveBlock) {
        onMoveBlock({
          id: scrubState.item.id,
          event_date: dateIso,
          start_time: formatMinutesHHMM(scrubState.startMin),
          end_time: formatMinutesHHMM(scrubState.endMin),
        });
      }
      setScrubState(null);
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp, { once: true });
    return () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
    };
  }, [scrubState, dateIso, onMoveBlock]);

  const handleTrackClick = (e) => {
    if (scrubState) return;
    const rect = e.currentTarget.getBoundingClientRect();
    if (!rect.width) return;
    const pct = Math.max(0, Math.min(0.99, (e.clientX - rect.left) / rect.width));
    const clickedHour = Math.min(22, Math.max(6, Math.floor((STRIP_START_MIN + pct * STRIP_SPAN_MIN) / 60)));
    onCreateAtHour(dateIso, clickedHour);
  };

  const ticks = [6, 10, 14, 18, 22];

  return (
    <div className="sr-timestrip" aria-label="Time placement overview">
      <div className="sr-timestrip-head">
        <span className="sr-timestrip-lbl">
          Time placement
          {timed.length > 0 && <strong className="sr-timestrip-cnt">{timed.length}</strong>}
        </span>
        <button type="button" className="sr-link-btn" onClick={onOpenDayView}>
          Day grid
        </button>
      </div>
      <div
        ref={trackRef}
        className="sr-timestrip-track"
        onClick={handleTrackClick}
        title="Click any hour to add a block · Drag a block left/right to shift (Shift = 5m)"
        role="button"
        tabIndex={0}
        onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onOpenDayView(); } }}
      >
        {ticks.map((h) => {
          const left = ((h * 60 - STRIP_START_MIN) / STRIP_SPAN_MIN) * 100;
          return <span key={h} className="sr-timestrip-tick" style={{ left: `${left}%` }} />;
        })}
        {timed.map((it) => {
          const r = getEventRange(it);
          const isScrubbing = scrubState?.item?.uid === it.uid;
          const s = Math.max(STRIP_START_MIN, isScrubbing ? scrubState.startMin : r.startMin);
          const en = Math.min(STRIP_END_MIN, isScrubbing ? scrubState.endMin : r.endMin);
          if (en <= s) return null;
          const left = ((s - STRIP_START_MIN) / STRIP_SPAN_MIN) * 100;
          const width = Math.max(3.5, ((en - s) / STRIP_SPAN_MIN) * 100);
          const execState = getExecutionState(it, isToday, nowMin);
          return (
            <button
              key={it.uid}
              type="button"
              className={`sr-timestrip-blk is-${it.category} is-exec-${execState}${isScrubbing ? ' is-dragging' : ''}`}
              style={{ left: `${left}%`, width: `${width}%` }}
              onPointerDown={(e) => {
                if (!it.draggable) return;
                e.stopPropagation();
                setScrubState({
                  item: it,
                  startMin: r.startMin,
                  endMin: r.endMin,
                  originX: e.clientX,
                  origStart: r.startMin,
                  origEnd: r.endMin,
                });
              }}
              onClick={(e) => { e.stopPropagation(); if (!scrubState) onSelectBlock(it); }}
              title={`${it.title} · ${fmtTimePref(formatMinutesHHMM(s), clockFormat)}–${fmtTimePref(formatMinutesHHMM(en), clockFormat)}${it.draggable ? ' (drag to shift)' : ''}`}
              aria-label={it.title}
            />
          );
        })}
        {showNow && (
          <span
            className="sr-timestrip-now"
            style={{ left: `${nowPct}%` }}
            title={`Now · ${formatMinutesHHMM(nowMin)}`}
            aria-hidden="true"
          />
        )}
      </div>
      <div className="sr-timestrip-axis" aria-hidden="true">
        {ticks.map((h) => (
          <span key={h}>{clockFormat === '24h' ? pad2(h) : `${h > 12 ? h - 12 : h}${h >= 12 ? 'p' : 'a'}`}</span>
        ))}
      </div>
    </div>
  );
});

const DayTimeGrid = memo(function DayTimeGrid({
  dateIso,
  isToday,
  items,
  clockFormat,
  expanded,
  onSelectBlock,
  onToggleDone,
  onDeleteBlock,
  onCreateAtHour,
  onMoveBlock,
}) {
  const nowMin = useNowMinutes();
  const scrollRef = useRef(null);
  const [dragBlock, setDragBlock] = useState(null);
  const [dropHour, setDropHour] = useState(null);
  const [resizeState, setResizeState] = useState(null); // { item, startMin, origEnd, endMin, originY }

  const hourPx = expanded ? 50 : 40;

  useEffect(() => {
    if (!resizeState) return undefined;
    const onMove = (e) => {
      const dy = e.clientY - resizeState.originY;
      const snap = e.shiftKey ? 5 : 15;
      const dMin = Math.round(((dy / hourPx) * 60) / snap) * snap;
      const nextEnd = Math.max(resizeState.startMin + 15, Math.min(23 * 60 + 55, resizeState.origEnd + dMin));
      setResizeState((prev) => (prev ? { ...prev, endMin: nextEnd } : null));
    };
    const onUp = () => {
      if (resizeState.endMin !== resizeState.origEnd) {
        onMoveBlock({
          id: resizeState.item.id,
          event_date: dateIso,
          start_time: formatMinutesHHMM(resizeState.startMin),
          end_time: formatMinutesHHMM(resizeState.endMin),
        });
      }
      setResizeState(null);
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp, { once: true });
    return () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
    };
  }, [resizeState, hourPx, dateIso, onMoveBlock]);
  const hours = useMemo(
    () => Array.from({ length: GRID_END_HOUR - GRID_START_HOUR + 1 }, (_, i) => GRID_START_HOUR + i),
    [],
  );

  const { timed, untimed } = useMemo(() => {
    const t = [];
    const u = [];
    items.forEach((it) => {
      if (getEventRange(it)) t.push(it);
      else u.push(it);
    });
    return { timed: t, untimed: u };
  }, [items]);

  const placed = useMemo(() => layoutDayBlocks(timed), [timed]);

  const gridStartMin = GRID_START_HOUR * 60;
  const gridEndMin = (GRID_END_HOUR + 1) * 60;
  const showNow = isToday && nowMin >= gridStartMin && nowMin <= gridEndMin;
  const nowTop = ((nowMin - gridStartMin) / 60) * hourPx;

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const targetHour = isToday ? Math.max(GRID_START_HOUR, Math.floor(nowMin / 60) - 2) : 8;
    el.scrollTop = Math.max(0, (targetHour - GRID_START_HOUR) * hourPx);
    // Scroll once per date switch
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dateIso, expanded]);

  const handleDropOnHour = (h) => {
    setDropHour(null);
    if (!dragBlock) return;
    const moving = dragBlock;
    setDragBlock(null);
    if (!moving.draggable) return;
    const r = getEventRange(moving);
    const dur = r ? r.durMin : 60;
    const nextStart = h * 60;
    const nextEnd = Math.min(23 * 60 + 55, nextStart + dur);
    onMoveBlock({
      id: moving.id,
      event_date: dateIso,
      start_time: formatMinutesHHMM(nextStart),
      end_time: formatMinutesHHMM(nextEnd),
    });
  };

  return (
    <div className="sr-tgrid-wrap">
      {untimed.length > 0 && (
        <div className="sr-tgrid-allday">
          <span className="sr-tgrid-allday-lbl">Unscheduled</span>
          <div className="sr-tgrid-allday-chips">
            {untimed.map((it) => (
              <div key={it.uid} className={`sr-ev-row sr-ev-row--inline${it.status === 'completed' ? ' is-done' : ''}`}>
                <button
                  type="button"
                  className={`sr-ev-pill sr-ev-pill--inline is-${it.category}${it.status === 'completed' ? ' is-done' : ''}`}
                  onClick={() => onSelectBlock(it)}
                  title={it.title}
                >
                  <span className={`sr-ev-dot is-${it.category}`} aria-hidden="true" />
                  <span className="sr-ev-pill-txt">{it.title}</span>
                </button>
                {it.kind === 'event' && (
                  <div className="sr-ev-actions sr-ev-actions--inline">
                    <button
                      type="button"
                      className="sr-ev-act-btn is-done"
                      aria-label={it.status === 'completed' ? `Reopen ${it.title}` : `Complete ${it.title}`}
                      title={it.status === 'completed' ? 'Mark scheduled' : 'Mark complete'}
                      onClick={(e) => { e.stopPropagation(); onToggleDone(it); }}
                    >
                      <IconCheck style={{ width: 11, height: 11 }} />
                    </button>
                    <button
                      type="button"
                      className="sr-ev-act-btn"
                      aria-label={`Edit ${it.title}`}
                      title="Edit event"
                      onClick={(e) => { e.stopPropagation(); onSelectBlock(it); }}
                    >
                      <IconEdit style={{ width: 11, height: 11 }} />
                    </button>
                    <button
                      type="button"
                      className="sr-ev-act-btn is-del"
                      aria-label={`Delete ${it.title}`}
                      title="Delete event"
                      onClick={(e) => { e.stopPropagation(); onDeleteBlock(it.id); }}
                    >
                      <IconTrash style={{ width: 11, height: 11 }} />
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="sr-tgrid-scroll" ref={scrollRef}>
        <div className="sr-tgrid" style={{ height: `${hours.length * hourPx}px` }}>
          {hours.map((h) => (
            <button
              key={h}
              type="button"
              className={`sr-tgrid-slot${dropHour === h ? ' is-drop' : ''}`}
              style={{ top: `${(h - GRID_START_HOUR) * hourPx}px`, height: `${hourPx}px` }}
              onClick={() => onCreateAtHour(dateIso, h)}
              onDragOver={(e) => { e.preventDefault(); setDropHour((prev) => (prev === h ? prev : h)); }}
              onDragLeave={() => setDropHour((prev) => (prev === h ? null : prev))}
              onDrop={(e) => { e.preventDefault(); handleDropOnHour(h); }}
              title={`Add block at ${fmtHourLabel(h, clockFormat)}`}
            >
              <span className="sr-tgrid-hr">{fmtHourLabel(h, clockFormat)}</span>
              <span className="sr-tgrid-line" aria-hidden="true" />
            </button>
          ))}

          <div className="sr-tgrid-layer">
            {placed.map(({ item, range, col, cols }) => {
              const isResizing = resizeState?.item?.uid === item.uid;
              const effEnd = isResizing ? resizeState.endMin : range.endMin;
              const clampedStart = Math.max(gridStartMin, range.startMin);
              const clampedEnd = Math.min(gridEndMin, effEnd);
              if (clampedEnd <= clampedStart) return null;
              const top = ((clampedStart - gridStartMin) / 60) * hourPx;
              const height = Math.max(22, ((clampedEnd - clampedStart) / 60) * hourPx - 2);
              const widthPct = 100 / cols;
              const leftPct = col * widthPct;
              const execState = getExecutionState(item, isToday, nowMin);
              return (
                <div
                  key={item.uid}
                  role="button"
                  tabIndex={0}
                  draggable={item.draggable && !isResizing}
                  onDragStart={(e) => {
                    if (!item.draggable || isResizing) return;
                    e.stopPropagation();
                    setDragBlock(item);
                  }}
                  onDragEnd={() => { setDragBlock(null); setDropHour(null); }}
                  onClick={(e) => { e.stopPropagation(); if (!resizeState) onSelectBlock(item); }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      e.stopPropagation();
                      onSelectBlock(item);
                    }
                  }}
                  className={`sr-tgrid-blk is-${item.category} is-exec-${execState}${isResizing ? ' is-resizing' : ''}`}
                  style={{
                    top: `${top}px`,
                    height: `${height}px`,
                    left: `calc(${leftPct}% + 2px)`,
                    width: `calc(${widthPct}% - 4px)`,
                  }}
                  title={`${item.title} · ${fmtTimePref(item.start_time, clockFormat)}–${fmtTimePref(formatMinutesHHMM(effEnd), clockFormat)}${item.draggable ? ' (drag to move, edge to resize)' : ''}`}
                >
                  <span className="sr-tgrid-blk-title">{item.title}</span>
                  {height >= 34 && (
                    <span className="sr-tgrid-blk-time">
                      {fmtTimePref(item.start_time, clockFormat)}
                      {isResizing ? `–${fmtTimePref(formatMinutesHHMM(effEnd), clockFormat)}` : (execState === 'active' ? ' · NOW' : execState === 'done' ? ' · Done' : '')}
                    </span>
                  )}
                  {item.kind === 'event' && (
                    <div className="sr-tgrid-blk-actions" onClick={(e) => e.stopPropagation()}>
                      <button
                        type="button"
                        className="sr-ev-act-btn is-done"
                        aria-label={item.status === 'completed' ? `Reopen ${item.title}` : `Complete ${item.title}`}
                        title={item.status === 'completed' ? 'Mark scheduled' : 'Mark complete'}
                        onClick={(e) => { e.stopPropagation(); onToggleDone(item); }}
                      >
                        <IconCheck style={{ width: 11, height: 11 }} />
                      </button>
                      <button
                        type="button"
                        className="sr-ev-act-btn"
                        aria-label={`Edit ${item.title}`}
                        title="Edit event"
                        onClick={(e) => { e.stopPropagation(); onSelectBlock(item); }}
                      >
                        <IconEdit style={{ width: 11, height: 11 }} />
                      </button>
                      <button
                        type="button"
                        className="sr-ev-act-btn is-del"
                        aria-label={`Delete ${item.title}`}
                        title="Delete event"
                        onClick={(e) => { e.stopPropagation(); onDeleteBlock(item.id); }}
                      >
                        <IconTrash style={{ width: 11, height: 11 }} />
                      </button>
                    </div>
                  )}
                  {item.draggable && (
                    <div
                      className="sr-tgrid-resize"
                      title="Drag to resize duration (Shift = 5m snap)"
                      onPointerDown={(e) => {
                        e.stopPropagation();
                        setResizeState({
                          item,
                          startMin: range.startMin,
                          origEnd: range.endMin,
                          endMin: range.endMin,
                          originY: e.clientY,
                        });
                      }}
                    />
                  )}
                </div>
              );
            })}

            {showNow && (
              <div className="sr-tgrid-now" style={{ top: `${nowTop}px` }} aria-hidden="true">
                <span className="sr-tgrid-now-dot" />
                <span className="sr-tgrid-now-line" />
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
});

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
  const tzInfo = useMemo(() => {
    try {
      const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || '';
      const offMin = -nowTick.getTimezoneOffset();
      const sign = offMin >= 0 ? '+' : '-';
      const hh = pad2(Math.floor(Math.abs(offMin) / 60));
      const mm = pad2(Math.abs(offMin) % 60);
      return `${tz} (UTC${sign}${hh}:${mm})`;
    } catch (e) {
      return '';
    }
  }, []);
  return (
    <div className="sr-live-clock" title={tzInfo}>
      <div>
        <strong className="sr-live-time">{fmtClock(nowTick, clockFormat)}</strong>
        <div className="sr-live-date">{fmtDateWithDayOrdinal(nowTick)}</div>
      </div>
      <button
        type="button"
        className="sr-micro-btn sr-micro-btn--outline"
        onClick={onToggleFormat}
        title={`Toggle 12h / 24h clock · ${tzInfo}`}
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
  calendarApiRef = null,
  onSaveSettings,
  onUpsertEvent,
  onToggleEventStatus,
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
  // Smart quick-add & compact filter / bulk-select (hidden until toggled)
  const [quickAddOpen, setQuickAddOpen] = useState(false);
  const [quickText, setQuickText] = useState('');
  const [filterOpen, setFilterOpen] = useState(false);
  const [filterCat, setFilterCat] = useState('all');
  const [filterStatus, setFilterStatus] = useState('all');
  const [filterQuery, setFilterQuery] = useState('');
  const [bulkMode, setBulkMode] = useState(false);
  const [selectedIds, setSelectedIds] = useState(() => new Set());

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

  const openCreate = useCallback((dateIso = selectedDate, startHour = 9) => {
    const h = Math.max(0, Math.min(22, Number.isFinite(startHour) ? startHour : 9));
    setEvForm({
      id: null,
      title: '',
      category: 'study',
      subject_code: activeSubjects[0]?.code || 'FR',
      chapter_code: '',
      event_date: dateIso || todayStr,
      start_time: `${pad2(h)}:00`,
      end_time: `${pad2(h + 1)}:00`,
      duration_minutes: 60,
      notes: '',
      status: 'scheduled',
      expected_updated_at: '',
    });
    setEvModal(true);
  }, [selectedDate, activeSubjects, todayStr]);

  const openItem = useCallback((item) => {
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
  }, [activeSubjects, onToggleTarget]);

  const handleOpenDayView = useCallback(() => {
    setCursorIso(selectedDate);
    setView('day');
  }, [selectedDate]); // eslint-disable-line react-hooks/exhaustive-deps

  const handleSaveEvent = async (e) => {
    e.preventDefault();
    if (!evForm?.title?.trim()) return;
    const sMin = parseTimeMinutes(evForm.start_time);
    const eMin = parseTimeMinutes(evForm.end_time);
    const computedDur = (sMin !== null && eMin !== null && eMin > sMin)
      ? Math.max(15, Math.min(720, eMin - sMin))
      : (evForm.duration_minutes || 60);
    setSaving(true);
    try {
      await onUpsertEvent({ ...evForm, duration_minutes: computedDur });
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

  const rawSelectedItems = itemsByDate[selectedDate] || [];
  const selectedItems = useMemo(() => {
    const q = filterQuery.trim().toLowerCase();
    return rawSelectedItems.filter((it) => {
      if (filterCat !== 'all' && it.category !== filterCat) return false;
      if (filterStatus === 'done' && it.status !== 'completed') return false;
      if (filterStatus === 'pending' && it.status === 'completed') return false;
      if (q && !String(it.title || '').toLowerCase().includes(q)) return false;
      return true;
    });
  }, [rawSelectedItems, filterCat, filterStatus, filterQuery]);

  // Expose imperative handle for Milestone jump-to-date, Command Palette, and Arrow keys
  useEffect(() => {
    if (!calendarApiRef) return;
    calendarApiRef.current = {
      jumpToDate: (iso) => {
        if (!iso) return;
        setCursorIso(iso);
        setSelectedDate(iso);
      },
      setView: (v) => setView(v),
      navigate: (delta) => navigate(delta),
      openQuickAdd: () => setQuickAddOpen(true),
      openCreateModal: (iso) => openCreate(iso || selectedDate),
    };
  });

  const handleQuickAddSubmit = async (e) => {
    e.preventDefault();
    const parsed = parseQuickEvent(quickText, activeSubjects[0]?.code || 'FR', selectedDate);
    if (!parsed) return;
    await onUpsertEvent(parsed);
    setQuickText('');
    setQuickAddOpen(false);
  };

  const handleDuplicateEvent = async (it) => {
    await onUpsertEvent({
      title: `${it.title} (copy)`,
      category: it.category || 'study',
      subject_code: it.subject_code || 'GENERAL',
      chapter_code: it.chapter_code || '',
      event_date: it.date,
      start_time: it.start_time || '',
      end_time: it.end_time || '',
      duration_minutes: it.duration_minutes || 60,
      notes: it.notes || '',
      status: 'scheduled',
    });
  };

  const handleDeferTomorrow = async (it) => {
    const dt = parseIso(it.date);
    dt.setDate(dt.getDate() + 1);
    await onMoveEvent({ id: it.id, event_date: toIso(dt) });
  };

  const toggleSelectId = (id) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const handleBulkComplete = async () => {
    const list = selectedItems.filter((it) => it.kind === 'event' && selectedIds.has(it.id));
    await Promise.all(list.map((it) => (onToggleEventStatus ? onToggleEventStatus({ ...it, status: 'scheduled' }) : onUpsertEvent({ ...it, event_date: it.date, status: 'completed' }))));
    setSelectedIds(new Set());
    setBulkMode(false);
  };

  const handleBulkDelete = async () => {
    const ids = Array.from(selectedIds);
    await Promise.all(ids.map((id) => onDeleteEvent(id)));
    setSelectedIds(new Set());
    setBulkMode(false);
  };

  const handleToggleItemDone = useCallback((item) => {
    if (item.kind === 'event') {
      if (onToggleEventStatus) {
        onToggleEventStatus(item);
      } else {
        onUpsertEvent({
          id: item.id,
          title: item.title,
          category: item.category || 'study',
          subject_code: item.subject_code || 'GENERAL',
          chapter_code: item.chapter_code || '',
          event_date: item.date,
          start_time: item.start_time || '',
          end_time: item.end_time || '',
          duration_minutes: item.duration_minutes || 60,
          notes: item.notes || '',
          status: item.status === 'completed' ? 'scheduled' : 'completed',
          expected_updated_at: item.updated_at || '',
        });
      }
    } else if (item.kind === 'target') {
      onToggleTarget(item.id);
    }
  }, [onToggleEventStatus, onUpsertEvent, onToggleTarget]);

  const evChapters = useMemo(
    () => getChaptersForSubject(evForm?.subject_code, dbChapters),
    [evForm?.subject_code, dbChapters],
  );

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

  const renderPill = (it) => {
    const canModify = it.kind === 'event';
    const canToggle = it.kind === 'event' || it.kind === 'target';
    return (
      <div
        key={it.uid}
        draggable={it.draggable}
        onDragStart={() => it.draggable && setDragEvent(it)}
        onDragEnd={() => { setDragEvent(null); setDropDate(null); }}
        className={`sr-ev-row is-${it.category}${it.status === 'completed' ? ' is-done' : ''}${canModify ? ' is-editable' : ''}`}
      >
        {bulkMode && canModify && (
          <input
            type="checkbox"
            className="sr-ev-bulk-cb"
            checked={selectedIds.has(it.id)}
            onChange={() => toggleSelectId(it.id)}
            aria-label={`Select ${it.title}`}
          />
        )}
        <button
          type="button"
          className={`sr-ev-pill is-${it.category}${it.status === 'completed' ? ' is-done' : ''}`}
          onClick={() => openItem(it)}
          title={it.draggable ? `${it.title} (click to edit or drag to reschedule)` : it.title}
        >
          <span className={`sr-ev-dot is-${it.category}`} aria-hidden="true" />
          <span className="sr-ev-pill-txt">
            {it.start_time ? `${fmtTimePref(it.start_time, clockFormat)} ` : ''}
            {it.title}
          </span>
        </button>
        {canToggle && (
          <div className="sr-ev-actions">
            <button
              type="button"
              className="sr-ev-act-btn is-done"
              aria-label={it.status === 'completed' ? `Reopen ${it.title}` : `Complete ${it.title}`}
              title={it.status === 'completed' ? 'Mark pending' : 'Mark complete'}
              onClick={(e) => { e.stopPropagation(); handleToggleItemDone(it); }}
            >
              <IconCheck style={{ width: 12, height: 12 }} />
            </button>
            {canModify && (
              <>
                <button
                  type="button"
                  className="sr-ev-act-btn"
                  aria-label={`Edit ${it.title}`}
                  title="Edit event"
                  onClick={(e) => { e.stopPropagation(); openItem(it); }}
                >
                  <IconEdit style={{ width: 12, height: 12 }} />
                </button>
                <button
                  type="button"
                  className="sr-ev-act-btn"
                  aria-label={`Duplicate ${it.title}`}
                  title="Duplicate"
                  onClick={(e) => { e.stopPropagation(); handleDuplicateEvent(it); }}
                >
                  <IconCopy style={{ width: 11, height: 11 }} />
                </button>
                <button
                  type="button"
                  className="sr-ev-act-btn"
                  aria-label={`Defer ${it.title} to tomorrow`}
                  title="Defer to tomorrow"
                  onClick={(e) => { e.stopPropagation(); handleDeferTomorrow(it); }}
                >
                  <IconArrowRight style={{ width: 11, height: 11 }} />
                </button>
                <button
                  type="button"
                  className="sr-ev-act-btn is-del"
                  aria-label={`Delete ${it.title}`}
                  title="Delete event"
                  onClick={(e) => { e.stopPropagation(); onDeleteEvent(it.id); }}
                >
                  <IconTrash style={{ width: 12, height: 12 }} />
                </button>
              </>
            )}
          </div>
        )}
      </div>
    );
  };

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

      {view !== 'day' && <div className="sr-cal-heading">{headerTitle}</div>}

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

          <DayTimeStrip
            dateIso={selectedDate}
            isToday={selectedDate === todayStr}
            items={rawSelectedItems}
            clockFormat={clockFormat}
            onSelectBlock={openItem}
            onMoveBlock={onMoveEvent}
            onCreateAtHour={openCreate}
            onOpenDayView={handleOpenDayView}
          />

          <div className="sr-cal-day-feed">
            <div className="sr-day-feed-head">
              <strong>{fmtDateOrdinal(selectedDate)}</strong>
              <div className="sr-feed-tools">
                <button
                  type="button"
                  className={`sr-micro-btn sr-micro-btn--icon${(filterCat !== 'all' || filterStatus !== 'all' || filterQuery || filterOpen) ? ' is-pinned' : ''}`}
                  aria-label="Filter events"
                  title="Filter & bulk select"
                  onClick={() => setFilterOpen((v) => !v)}
                >
                  <IconFilter style={{ width: 11, height: 11 }} />
                </button>
                <button
                  type="button"
                  className="sr-link-btn"
                  onClick={() => setQuickAddOpen((v) => !v)}
                >
                  + Event
                </button>
              </div>
            </div>

            {quickAddOpen && (
              <form className="sr-quick-add" onSubmit={handleQuickAddSubmit}>
                <input
                  type="text"
                  className="input sr-quick-add-in"
                  placeholder="e.g. P1 FR 45m 8pm"
                  value={quickText}
                  onChange={(e) => setQuickText(e.target.value)}
                  autoFocus
                />
                <button type="submit" className="btn btn-primary btn-sm">Add</button>
                <button
                  type="button"
                  className="sr-micro-btn sr-micro-btn--icon"
                  title="Full editor"
                  aria-label="Full editor"
                  onClick={() => { setQuickAddOpen(false); openCreate(selectedDate); }}
                >
                  <IconEdit style={{ width: 12, height: 12 }} />
                </button>
              </form>
            )}

            {filterOpen && (
              <div className="sr-feed-filter-bar">
                <input
                  type="search"
                  className="input sr-quick-add-in"
                  placeholder="Search..."
                  value={filterQuery}
                  onChange={(e) => setFilterQuery(e.target.value)}
                />
                <select className="select sr-compact-sel" aria-label="Category filter" value={filterCat} onChange={(e) => setFilterCat(e.target.value)}>
                  <option value="all">All</option>
                  <option value="study">Study</option>
                  <option value="revision">Revision</option>
                  <option value="focus">Focus</option>
                  <option value="exam">Exam</option>
                </select>
                <select className="select sr-compact-sel" aria-label="Status filter" value={filterStatus} onChange={(e) => setFilterStatus(e.target.value)}>
                  <option value="all">Any</option>
                  <option value="pending">Open</option>
                  <option value="done">Done</option>
                </select>
                <button
                  type="button"
                  className={`sr-micro-btn sr-micro-btn--outline${bulkMode ? ' is-pinned' : ''}`}
                  onClick={() => { setBulkMode((v) => !v); setSelectedIds(new Set()); }}
                >
                  Select
                </button>
              </div>
            )}

            {bulkMode && selectedIds.size > 0 && (
              <div className="sr-bulk-bar">
                <span>{selectedIds.size} selected</span>
                <button type="button" className="sr-micro-btn sr-micro-btn--outline" onClick={handleBulkComplete}>Done</button>
                <button type="button" className="sr-micro-btn sr-micro-btn--outline" onClick={handleBulkDelete}>Delete</button>
              </div>
            )}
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

      {/* DAY VIEW: Interactive Hourly Time-Block Grid */}
      {view === 'day' && (
        <div key="day" className="sr-day-view sr-view-enter">
          <div className="sr-day-feed-head">
            <strong>{fmtDateOrdinal(selectedDate)}</strong>
            <button type="button" className="sr-link-btn" onClick={() => openCreate(selectedDate, 9)}>+ Block</button>
          </div>
          <DayTimeGrid
            dateIso={selectedDate}
            isToday={selectedDate === todayStr}
            items={selectedItems}
            clockFormat={clockFormat}
            expanded={expanded}
            onSelectBlock={openItem}
            onToggleDone={handleToggleItemDone}
            onDeleteBlock={onDeleteEvent}
            onCreateAtHour={openCreate}
            onMoveBlock={onMoveEvent}
          />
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

      {/* Event Editor Modal (portaled to body to escape zone layout containment) */}
      {evModal && evForm && createPortal(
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
                    {evForm.id && evForm.subject_code && evForm.subject_code !== 'GENERAL' && !activeSubjects.some((s) => s.code === evForm.subject_code) && (
                      <option value={evForm.subject_code}>{SUBJECT_LABEL_MAP[evForm.subject_code] || evForm.subject_code} (inactive)</option>
                    )}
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
                <label className="sr-field sr-field--wide">
                  <span>Date ({fmtDateOrdinal(evForm.event_date)})</span>
                  <input type="date" className="input" value={evForm.event_date} onChange={(e) => setEvForm((f) => ({ ...f, event_date: e.target.value }))} required />
                </label>
                <label className="sr-field">
                  <span>Start Time</span>
                  <input type="time" className="input" style={{ width: '100%', minWidth: 0 }} value={evForm.start_time} onChange={(e) => setEvForm((f) => ({ ...f, start_time: e.target.value }))} />
                </label>
                <label className="sr-field">
                  <span>End Time</span>
                  <input type="time" className="input" style={{ width: '100%', minWidth: 0 }} value={evForm.end_time} onChange={(e) => setEvForm((f) => ({ ...f, end_time: e.target.value }))} />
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
        </div>,
        document.body,
      )}
    </aside>
  );
}

export default memo(AdvancedCalendar);
