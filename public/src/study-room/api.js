const CACHE_KEY = 'pl_study_room_cache_v1';

export function loadCachedSnapshot() {
  try {
    const raw = localStorage.getItem(CACHE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch (e) {
    return null;
  }
}

export function saveCachedSnapshot(data) {
  try {
    if (data) localStorage.setItem(CACHE_KEY, JSON.stringify(data));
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
  return data;
}

export const studyRoomApi = {
  async fetchSnapshot() {
    const res = await req('/api/v1/study-room');
    if (res.data) saveCachedSnapshot(res.data);
    return res.data;
  },
  saveExamDate(exam_date, target_attempt = '') {
    return req('/api/v1/study-room/exam-date', { method: 'POST', body: { exam_date, target_attempt } });
  },
  saveCaFinalSchedule(ca_final_attempt, ca_final_group = 'both') {
    return req('/api/v1/study-room/exam-date', {
      method: 'POST',
      body: { mode: 'ca_final', ca_final_attempt, ca_final_group },
    });
  },
  saveSpomDate(spom_set, booked_date) {
    return req('/api/v1/study-room/exam-date', {
      method: 'POST',
      body: { mode: 'spom', spom_set, booked_date: booked_date || '' },
    });
  },
  updateMission(payload) {
    return req('/api/v1/study-room/mission', { method: 'POST', body: payload });
  },
  toggleMilestone(id) {
    return req('/api/v1/study-room/mission', { method: 'POST', body: { action: 'toggle', id } });
  },
  resetMilestones() {
    return req('/api/v1/study-room/mission', { method: 'POST', body: { action: 'reset_defaults' } });
  },
  upsertEvent(payload) {
    return req('/api/v1/study-room/events', { method: 'POST', body: payload });
  },
  moveEvent(payload) {
    return req('/api/v1/study-room/events/move', { method: 'POST', body: payload });
  },
  deleteEvent(id) {
    return req('/api/v1/study-room/events/delete', { method: 'POST', body: { id } });
  },
  saveSettings(payload) {
    return req('/api/v1/study-room/settings', { method: 'POST', body: payload });
  },
  upsertTarget(payload) {
    return req('/api/v1/study-room/targets', { method: 'POST', body: payload });
  },
  toggleTarget(id) {
    return req('/api/v1/study-room/targets/toggle', { method: 'POST', body: { id } });
  },
  deleteTarget(id) {
    return req('/api/v1/study-room/targets/delete', { method: 'POST', body: { id } });
  },
  upsertChecklist(payload) {
    return req('/api/v1/study-room/checklist', { method: 'POST', body: payload });
  },
  importChapters(subject_code) {
    return req('/api/v1/study-room/checklist', { method: 'POST', body: { action: 'import_chapters', subject_code } });
  },
  bulkAddChecklist(subject_code, lines) {
    return req('/api/v1/study-room/checklist', { method: 'POST', body: { action: 'bulk_add', subject_code, lines } });
  },
  deleteChecklist(id) {
    return req('/api/v1/study-room/checklist/delete', { method: 'POST', body: { id } });
  },
  upsertReminder(payload) {
    return req('/api/v1/study-room/reminders', { method: 'POST', body: payload });
  },
  toggleReminder(id) {
    return req('/api/v1/study-room/reminders', { method: 'POST', body: { action: 'toggle', id } });
  },
  markReminderFired(id) {
    return req('/api/v1/study-room/reminders', { method: 'POST', body: { action: 'fired', id } });
  },
  deleteReminder(id) {
    return req('/api/v1/study-room/reminders/delete', { method: 'POST', body: { id } });
  },
  logSession(payload) {
    return req('/api/v1/study-room/sessions', { method: 'POST', body: payload });
  },
  upsertRevision(payload) {
    return req('/api/v1/study-room/revisions', { method: 'POST', body: payload });
  },
  advanceRevision(id) {
    return req('/api/v1/study-room/revisions', { method: 'POST', body: { action: 'advance', id } });
  },
  deleteRevision(id) {
    return req('/api/v1/study-room/revisions/delete', { method: 'POST', body: { id } });
  },
};
