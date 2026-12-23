/** Focus timer policy helpers: silent hours, audio profile, exam-strict guard, micro-reflections. */
export const INTERRUPTION_REASONS = [
  'Phone / Notification',
  'Fatigue',
  'Concept Doubt',
  'External Disturbance',
  'Schedule Shift',
];

export function isSilentHour(now = new Date(), { enabled = false, start = '23:00', end = '06:00' } = {}) {
  if (!enabled) return false;
  const toMin = (hhmm) => {
    const [h, m] = String(hhmm || '00:00').split(':').map(Number);
    return (h || 0) * 60 + (m || 0);
  };
  const cur = now.getHours() * 60 + now.getMinutes();
  const s = toMin(start);
  const e = toMin(end);
  return s <= e ? (cur >= s && cur < e) : (cur >= s || cur < e);
}

export function normalizeAudioPrefs(raw = {}) {
  return {
    volume: Math.max(0, Math.min(1, raw.volume === undefined ? 0.85 : Number(raw.volume))),
    pitchScale: Math.max(0.7, Math.min(1.4, raw.pitchScale === undefined ? 1.0 : Number(raw.pitchScale))),
    startBeep: raw.startBeep !== false,
    endChime: raw.endChime !== false,
    halfwayCue: Boolean(raw.halfwayCue),
    tick: Boolean(raw.tick),
    silentHoursEnabled: Boolean(raw.silentHoursEnabled),
    silentStart: raw.silentStart || '23:00',
    silentEnd: raw.silentEnd || '06:00',
  };
}

export function createMicroReflection({ subjectCode, chapter = '', durationMin = 25, note = '', interruption = '' } = {}) {
  return {
    id: `ref_${Date.now()}`,
    at: new Date().toISOString(),
    subject_code: subjectCode || 'GENERAL',
    chapter,
    duration_minutes: Math.max(1, Number(durationMin) || 25),
    note: String(note || '').trim().slice(0, 240),
    interruption: String(interruption || '').trim(),
  };
}
