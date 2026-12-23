/** Right-rail drawer registry, roving tabindex helper, and ARIA live announcer. */
export const DRAWER_IDS = Object.freeze({
  overview: 'overview',
  calendar: 'calendar',
  targets: 'targets',
  syllabus: 'syllabus',
  revisions: 'revisions',
  analytics: 'analytics',
  notes: 'notes',
  settings: 'settings',
});

export function nextRovingIndex(current, total, key) {
  if (total <= 0) return 0;
  if (key === 'ArrowDown' || key === 'ArrowRight') return (current + 1) % total;
  if (key === 'ArrowUp' || key === 'ArrowLeft') return (current - 1 + total) % total;
  if (key === 'Home') return 0;
  if (key === 'End') return total - 1;
  return current;
}

export function announceAriaLive(message, politeness = 'polite') {
  try {
    let el = document.getElementById('pl-sr-aria-live');
    if (!el) {
      el = document.createElement('div');
      el.id = 'pl-sr-aria-live';
      el.setAttribute('aria-live', politeness);
      el.setAttribute('role', 'status');
      el.style.cssText = 'position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;';
      document.body.appendChild(el);
    }
    el.textContent = '';
    setTimeout(() => { el.textContent = String(message || ''); }, 10);
  } catch (e) {}
}
