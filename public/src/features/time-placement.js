/** Time placement: overlap detector, idle-gap finder, and smart catch-up rebalancer. */
import { addDaysISO } from './calendar-views.js';

function toMin(hhmm) {
  if (!hhmm || !/^\d{2}:\d{2}$/.test(hhmm)) return null;
  const [h, m] = hhmm.split(':').map(Number);
  return h * 60 + m;
}

function fromMin(mins) {
  const c = Math.max(0, Math.min(1435, Math.round(mins)));
  return `${String(Math.floor(c / 60)).padStart(2, '0')}:${String(c % 60).padStart(2, '0')}`;
}

export function findOverlaps(events = []) {
  const timed = events
    .map((e) => {
      const s = toMin(e.start_time);
      if (s === null) return null;
      const en = toMin(e.end_time) ?? Math.min(1440, s + (Number(e.duration_minutes) || 60));
      return { id: e.id, title: e.title, start: s, end: Math.max(s + 15, en) };
    })
    .filter(Boolean)
    .sort((a, b) => a.start - b.start);

  const pairs = [];
  for (let i = 0; i < timed.length; i += 1) {
    for (let j = i + 1; j < timed.length && timed[j].start < timed[i].end; j += 1) {
      pairs.push({ a: timed[i], b: timed[j] });
    }
  }
  return pairs;
}

export function findIdleGaps(events = [], { dayStart = '06:00', dayEnd = '22:00', minGapMin = 30 } = {}) {
  const ds = toMin(dayStart) ?? 360;
  const de = toMin(dayEnd) ?? 1320;
  const timed = events
    .map((e) => {
      const s = toMin(e.start_time);
      if (s === null) return null;
      const en = toMin(e.end_time) ?? Math.min(1440, s + (Number(e.duration_minutes) || 60));
      return { start: Math.max(ds, s), end: Math.min(de, en) };
    })
    .filter((b) => b && b.end > b.start)
    .sort((a, b) => a.start - b.start);

  const gaps = [];
  let cursor = ds;
  timed.forEach((b) => {
    if (b.start - cursor >= minGapMin) {
      gaps.push({ start_time: fromMin(cursor), end_time: fromMin(b.start), minutes: b.start - cursor });
    }
    if (b.end > cursor) cursor = b.end;
  });
  if (de - cursor >= minGapMin) {
    gaps.push({ start_time: fromMin(cursor), end_time: fromMin(de), minutes: de - cursor });
  }
  return gaps;
}

/** Redistribute missed non-exam blocks across open upcoming slots before examDateIso. */
export function rebalanceMissedBlocks(missed = [], existingByDate = {}, startIso, examDateIso) {
  const plan = [];
  let day = startIso;
  for (const blk of missed) {
    if (blk.category === 'exam' || blk.locked) continue;
    const dur = Math.max(15, Number(blk.duration_minutes) || 60);
    let placed = false;
    for (let i = 0; i < 30 && (!examDateIso || day < examDateIso); i += 1) {
      const targetDay = addDaysISO(day, i);
      const gaps = findIdleGaps(existingByDate[targetDay] || [], { minGapMin: dur });
      if (gaps.length) {
        const s = toMin(gaps[0].start_time);
        plan.push({
          id: blk.id,
          event_date: targetDay,
          start_time: fromMin(s),
          end_time: fromMin(s + dur),
        });
        existingByDate[targetDay] = [
          ...(existingByDate[targetDay] || []),
          { start_time: fromMin(s), end_time: fromMin(s + dur), duration_minutes: dur },
        ];
        placed = true;
        break;
      }
    }
    if (!placed) day = addDaysISO(day, 1);
  }
  return plan;
}
