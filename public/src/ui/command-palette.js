/** Fuzzy matching + recent-command persistence for Ctrl/Cmd+K Command Palette. */
const RECENT_KEY = 'pl_sr_recent_cmds_v1';

export function fuzzyMatchScore(query, target) {
  const q = String(query || '').trim().toLowerCase();
  const t = String(target || '').toLowerCase();
  if (!q) return 1;
  if (t.includes(q)) return 100 - t.indexOf(q);
  let qi = 0;
  let score = 0;
  for (let i = 0; i < t.length && qi < q.length; i += 1) {
    if (t[i] === q[qi]) {
      score += 5;
      qi += 1;
    }
  }
  return qi === q.length ? score : 0;
}

export function rankCommands(commands = [], query = '', recentIds = []) {
  const recentRank = new Map((recentIds || []).map((id, i) => [id, i]));
  const scored = commands
    .map((c) => {
      const base = fuzzyMatchScore(query, `${c.label} ${c.group || ''} ${c.keywords || ''}`);
      const boost = recentRank.has(c.id) ? Math.max(0, 20 - recentRank.get(c.id) * 3) : 0;
      return { cmd: c, score: base > 0 ? base + boost : 0 };
    })
    .filter((x) => x.score > 0);
  return scored.sort((a, b) => b.score - a.score).map((x) => x.cmd);
}

export function loadRecentCommandIds() {
  try {
    const raw = localStorage.getItem(RECENT_KEY);
    const arr = raw ? JSON.parse(raw) : [];
    return Array.isArray(arr) ? arr : [];
  } catch (e) {
    return [];
  }
}

export function recordRecentCommandId(id) {
  if (!id) return;
  try {
    const prev = loadRecentCommandIds().filter((x) => x !== id);
    localStorage.setItem(RECENT_KEY, JSON.stringify([id, ...prev].slice(0, 8)));
  } catch (e) {}
}
