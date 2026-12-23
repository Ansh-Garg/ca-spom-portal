/** Tasks/events helpers: energy tags, planned-vs-actual variance, and bulk transforms. */
export { parseQuickEvent } from '../study-room/storage.js';

export const ENERGY_MODES = [
  { id: 'deep_solve', label: 'Deep Solve' },
  { id: 'reading', label: 'Reading' },
  { id: 'mcq_sprint', label: 'MCQ Sprint' },
  { id: 'mock_paper', label: 'Mock Paper' },
];

export function computeVariance(plannedMin, actualMin) {
  const p = Math.max(0, Number(plannedMin) || 0);
  const a = Math.max(0, Number(actualMin) || 0);
  const delta = a - p;
  return {
    planned: p,
    actual: a,
    delta,
    pct: p > 0 ? Math.round((a / p) * 100) : 0,
    label: delta === 0 ? 'On plan' : (delta > 0 ? `+${delta}m over` : `${delta}m under`),
  };
}
