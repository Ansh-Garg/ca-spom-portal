/** Syllabus engine: R1-R5 badges, TYK/PYQ/RTP/MTP flags, prerequisites, lecture splitter, spaced-recall queue. */
export const REVISION_BADGES = ['R1', 'R2', 'R3', 'R4', 'R5'];
export const EXAM_FLAGS = ['TYK', 'PYQ', 'RTP', 'MTP'];

export function splitLectureIntoBlocks(remainingMinutes, blockMinutes = 45, { subjectCode = 'FR', chapter = '' } = {}) {
  const rem = Math.max(0, Math.round(Number(remainingMinutes) || 0));
  const size = Math.max(15, Math.min(180, Math.round(Number(blockMinutes) || 45)));
  if (rem === 0) return [];
  const blocks = [];
  let left = rem;
  let part = 1;
  while (left > 0) {
    const dur = left <= size + 10 ? left : size;
    blocks.push({
      id: `lec_${subjectCode}_${part}_${Date.now()}`,
      subject_code: subjectCode,
      chapter,
      part,
      duration_min: dur,
      label: `${chapter || subjectCode} · Part ${part} (${dur}m)`,
    });
    left -= dur;
    part += 1;
  }
  return blocks;
}

export function checkPrerequisites(chapterName, prereqMap = {}, completedSet = new Set()) {
  const reqs = Array.isArray(prereqMap[chapterName]) ? prereqMap[chapterName] : [];
  const missing = reqs.filter((r) => !completedSet.has(r));
  return { ready: missing.length === 0, required: reqs, missing };
}

export function buildSpacedRecallQueue(chapterMeta = {}, todayIso = '') {
  const today = todayIso || new Date().toISOString().slice(0, 10);
  const items = [];
  Object.entries(chapterMeta || {}).forEach(([key, cm]) => {
    if (!cm || typeof cm !== 'object') return;
    const rev = Number(cm.revision_count || 0);
    const due = cm.next_revision_date ? String(cm.next_revision_date).slice(0, 10) : '';
    const needsFlag = (due && due <= today) || (!cm.pyq_done && cm.status && cm.status !== 'Not Started');
    if (needsFlag) {
      const [subject_code, chapter] = key.split('::');
      items.push({
        key,
        subject_code,
        chapter,
        badge: REVISION_BADGES[Math.min(rev, 4)],
        due_date: due || today,
        reason: due && due <= today ? 'Revision due' : 'PYQ/TYK pending',
        priority: cm.priority || 'B',
      });
    }
  });
  const rank = { A: 0, B: 1, C: 2 };
  return items.sort((a, b) => (rank[a.priority] ?? 1) - (rank[b.priority] ?? 1) || a.due_date.localeCompare(b.due_date));
}
