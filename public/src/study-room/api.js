const CACHE_KEY = 'pl_study_room_cache_v1';

function activeUserId() {
  try {
    return window.app?.userProfile?.user_id || window.app?.getUserId?.() || '';
  } catch (e) {
    return '';
  }
}

export function loadCachedSnapshot() {
  try {
    const raw = localStorage.getItem(CACHE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    const curUid = activeUserId();
    // Strictly require matching authenticated user id to prevent cross-account cache leaks
    if (!parsed || !parsed._uid || !curUid || parsed._uid !== curUid) return null;
    return parsed.data || null;
  } catch (e) {
    return null;
  }
}

export function saveCachedSnapshot(data) {
  try {
    const curUid = activeUserId();
    if (!data || !curUid) return;
    localStorage.setItem(CACHE_KEY, JSON.stringify({ _uid: curUid, data }));
  } catch (e) {}
}

export function clearCachedSnapshot() {
  try {
    localStorage.removeItem(CACHE_KEY);
  } catch (e) {}
}

async function req(path, opts = {}) {
  const fn = window.app?.apiFetch;
  if (!fn) {
    throw new Error('App API client not ready.');
  }
  const res = await fn.call(window.app, path, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok || data.success === false) {
    throw new Error(data.error || `Request failed (${res.status})`);
  }
  if (data.snapshot) saveCachedSnapshot(data.snapshot);
  return data;
}

const postSnap = (path, body) => req(path, {
  method: 'POST',
  headers: { 'X-Return-Snapshot': '1' },
  body,
});

export const studyRoomApi = {
  async fetchSnapshot() {
    const res = await req('/api/v1/study-room');
    if (res.data) saveCachedSnapshot(res.data);
    return res.data;
  },
  saveExamDate(exam_date, target_attempt = '') {
    return postSnap('/api/v1/study-room/exam-date', { exam_date, target_attempt });
  },
  saveCaFinalSchedule(ca_final_attempt, ca_final_group = 'both') {
    return postSnap('/api/v1/study-room/exam-date', {
      mode: 'ca_final',
      ca_final_attempt,
      ca_final_group,
    });
  },
  saveSpomDate(spom_set, booked_date) {
    return postSnap('/api/v1/study-room/exam-date', {
      mode: 'spom',
      spom_set,
      booked_date: booked_date || '',
    });
  },
  updateMission(payload) {
    return postSnap('/api/v1/study-room/mission', payload);
  },
  toggleMilestone(id) {
    return postSnap('/api/v1/study-room/mission', { action: 'toggle', id });
  },
  resetMilestones() {
    return postSnap('/api/v1/study-room/mission', { action: 'reset_defaults' });
  },
  upsertEvent(payload) {
    return postSnap('/api/v1/study-room/events', payload);
  },
  moveEvent(payload) {
    return postSnap('/api/v1/study-room/events/move', payload);
  },
  deleteEvent(id) {
    return postSnap('/api/v1/study-room/events/delete', { id });
  },
  saveSettings(payload) {
    return postSnap('/api/v1/study-room/settings', payload);
  },
  upsertTarget(payload) {
    return postSnap('/api/v1/study-room/targets', payload);
  },
  toggleTarget(id) {
    return postSnap('/api/v1/study-room/targets/toggle', { id });
  },
  deleteTarget(id) {
    return postSnap('/api/v1/study-room/targets/delete', { id });
  },
  upsertChecklist(payload) {
    return postSnap('/api/v1/study-room/checklist', payload);
  },
  importChapters(subject_code) {
    return postSnap('/api/v1/study-room/checklist', { action: 'import_chapters', subject_code });
  },
  bulkAddChecklist(subject_code, lines) {
    return postSnap('/api/v1/study-room/checklist', { action: 'bulk_add', subject_code, lines });
  },
  deleteChecklist(id) {
    return postSnap('/api/v1/study-room/checklist/delete', { id });
  },
  upsertReminder(payload) {
    return postSnap('/api/v1/study-room/reminders', payload);
  },
  toggleReminder(id) {
    return postSnap('/api/v1/study-room/reminders', { action: 'toggle', id });
  },
  markReminderFired(id) {
    return req('/api/v1/study-room/reminders', { method: 'POST', body: { action: 'fired', id } });
  },
  deleteReminder(id) {
    return postSnap('/api/v1/study-room/reminders/delete', { id });
  },
  logSession(payload) {
    return postSnap('/api/v1/study-room/sessions', payload);
  },
  upsertRevision(payload) {
    return postSnap('/api/v1/study-room/revisions', payload);
  },
  advanceRevision(id) {
    return postSnap('/api/v1/study-room/revisions', { action: 'advance', id });
  },
  deleteRevision(id) {
    return postSnap('/api/v1/study-room/revisions/delete', { id });
  },
};
