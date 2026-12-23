/** Quotes curation (pin/filter/custom CRUD/calm mode) and scratchpad note search helpers. */
export function filterQuotes(quotes = [], { tag = 'All', pinned = [] } = {}) {
  const pinnedSet = new Set(pinned || []);
  if (!tag || tag === 'All') return quotes;
  if (tag === 'Pinned') return quotes.filter((q) => pinnedSet.has(q.text));
  return quotes.filter((q) => (q.tag || 'Custom') === tag);
}

export function togglePinnedQuote(pinned = [], quoteText = '') {
  const set = new Set(pinned || []);
  if (set.has(quoteText)) set.delete(quoteText);
  else if (quoteText) set.add(quoteText);
  return Array.from(set);
}

export function filterScratchpadNotes(notes = [], { query = '', subjectCode = 'all' } = {}) {
  const ql = String(query || '').trim().toLowerCase();
  return (notes || []).filter((n) => {
    if (subjectCode !== 'all' && n.subject_code !== subjectCode) return false;
    if (ql && !String(n.text || '').toLowerCase().includes(ql) && !String(n.chapter || '').toLowerCase().includes(ql)) return false;
    return true;
  });
}
