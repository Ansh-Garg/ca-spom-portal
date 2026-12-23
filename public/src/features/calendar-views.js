/** Calendar grid math: week-start toggle (Mon/Sun), DST-safe day stepping, recurrence expansion. */
export function getWeekStartDate(dateObj, weekStart = 'mon') {
  const dt = new Date(dateObj.getFullYear(), dateObj.getMonth(), dateObj.getDate());
  const day = dt.getDay(); // 0=Sun..6=Sat
  const offset = weekStart === 'sun' ? day : (day + 6) % 7;
  dt.setDate(dt.getDate() - offset);
  return dt;
}

export function addDaysISO(iso, delta) {
  const [y, m, d] = String(iso || '').slice(0, 10).split('-').map(Number);
  const dt = new Date(y, (m || 1) - 1, (d || 1) + Number(delta || 0));
  return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}-${String(dt.getDate()).padStart(2, '0')}`;
}

export function expandRecurringDates(baseIso, rule = 'none', count = 7) {
  if (!baseIso || rule === 'none') return baseIso ? [baseIso] : [];
  const out = [];
  let offset = 0;
  while (out.length < Math.min(30, Math.max(1, count)) && offset < 90) {
    const iso = addDaysISO(baseIso, offset);
    const [y, m, d] = iso.split('-').map(Number);
    const dow = new Date(y, m - 1, d).getDay();
    if (rule === 'daily') out.push(iso);
    else if (rule === 'weekdays' && dow >= 1 && dow <= 5) out.push(iso);
    else if (rule === 'weekly' && offset % 7 === 0) out.push(iso);
    offset += 1;
  }
  return out;
}
