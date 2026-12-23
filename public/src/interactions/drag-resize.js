/** Snap-to-grid math, keyboard reorder (Alt+Up/Down), and cross-pane DnD codecs. */
export function snapMinutes(rawMinutes, { step = 15, shiftKey = false, min = 0, max = 1435 } = {}) {
  const s = shiftKey ? 5 : Math.max(1, Number(step) || 15);
  const snapped = Math.round(Number(rawMinutes || 0) / s) * s;
  return Math.max(min, Math.min(max, snapped));
}

export function reorderList(items = [], fromIndex, toIndex) {
  if (!Array.isArray(items) || fromIndex < 0 || toIndex < 0 || fromIndex >= items.length || toIndex >= items.length || fromIndex === toIndex) {
    return items;
  }
  const next = [...items];
  const [moved] = next.splice(fromIndex, 1);
  next.splice(toIndex, 0, moved);
  return next;
}

export function keyboardReorderIndex(currentIndex, length, key, altKey = true) {
  if (!altKey || currentIndex < 0 || currentIndex >= length) return null;
  if (key === 'ArrowUp' && currentIndex > 0) return currentIndex - 1;
  if (key === 'ArrowDown' && currentIndex < length - 1) return currentIndex + 1;
  return null;
}

export function encodeDragPayload(kind, data) {
  return JSON.stringify({ _pl_dnd: 1, kind, data });
}

export function decodeDragPayload(raw) {
  try {
    const parsed = JSON.parse(String(raw || ''));
    if (parsed && parsed._pl_dnd === 1) return parsed;
  } catch (e) {}
  return null;
}
