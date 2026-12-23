/** Countdown formatting, milestone day-span math, overdue tints, and syllabus auto-sync. */
export function computeCountdownUnits(targetIso, now = new Date(), unit = 'days', startTimeIst = '14:00') {
  if (!targetIso) return null;
  const parts = String(targetIso).slice(0, 10).split('-').map(Number);
  if (parts.length !== 3 || parts.some((n) => Number.isNaN(n))) return null;
  const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const startTarget = new Date(parts[0], parts[1] - 1, parts[2]).getTime();
  const days = Math.round((startTarget - startToday) / 86400000);
  const hhmm = /^\d{2}:\d{2}$/.test(startTimeIst) ? startTimeIst : '14:00';
  const exactTarget = new Date(`${String(targetIso).slice(0, 10)}T${hhmm}:00+05:30`);
  const hours = Number.isNaN(exactTarget.getTime()) ? days * 24 : Math.round((exactTarget.getTime() - now.getTime()) / 3600000);
  if (unit === 'weeks') {
    const abs = Math.abs(days);
    return { days, hours, value: `${Math.floor(abs / 7)}w ${abs % 7}d`, label: days < 0 ? 'PAST' : 'LEFT', isPast: days < 0 };
  }
  if (unit === 'hours') {
    return { days, hours, value: String(Math.abs(hours)), label: hours < 0 ? 'HOURS PAST' : 'HOURS LEFT', isPast: hours < 0 };
  }
  return { days, hours, value: String(Math.abs(days)), label: days < 0 ? 'DAYS PAST' : 'DAYS LEFT', isPast: days < 0 };
}

export function classifyMilestoneState(m, daysLeft) {
  if (m?.completed) return 'completed';
  if (daysLeft === null || daysLeft === undefined) return 'upcoming';
  if (daysLeft < 0) return 'overdue';
  if (daysLeft <= 3) return 'due_soon';
  return m?.is_current ? 'current' : 'upcoming';
}

export function computeElapsedRatio(prepStartIso, examDateIso, now = new Date()) {
  if (!prepStartIso || !examDateIso) return 0;
  const p = String(prepStartIso).slice(0, 10).split('-').map(Number);
  const e = String(examDateIso).slice(0, 10).split('-').map(Number);
  const startMs = new Date(p[0], p[1] - 1, p[2]).getTime();
  const endMs = new Date(e[0], e[1] - 1, e[2]).getTime();
  const todayMs = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  if (endMs <= startMs) return 100;
  return Math.max(0, Math.min(100, Math.round(((todayMs - startMs) / (endMs - startMs)) * 100)));
}
