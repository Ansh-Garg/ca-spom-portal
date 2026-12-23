import React, { useState, useMemo, useEffect } from 'react';
import { SUBJECT_LABEL_MAP, getActiveSubjectOptions, todayISO } from '../utils.js';
import { getNotificationPermission, requestNotificationPermission, playChime } from '../audio.js';
import { IconBell, IconPlus, IconTrash, IconEdit, IconVolume } from '../icons.jsx';

export default function RemindersPanel({
  reminders = [],
  personalization,
  onSaveReminder,
  onToggleReminder,
  onDeleteReminder,
}) {
  const activeSubjects = useMemo(() => getActiveSubjectOptions(personalization), [personalization]);
  const defaultCode = activeSubjects[0]?.code || 'GENERAL';
  const makeEmpty = () => ({
    id: null,
    label: '',
    subject_code: defaultCode,
    remind_time: '07:00',
    repeat_mode: 'daily',
    specific_date: todayISO(),
    is_enabled: true,
  });

  const [formOpen, setFormOpen] = useState(false);
  const [form, setForm] = useState(() => makeEmpty());
  const [perm, setPerm] = useState(() => getNotificationPermission());
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!form.id && form.subject_code !== 'GENERAL' && !activeSubjects.some((s) => s.code === form.subject_code)) {
      setForm((f) => ({ ...f, subject_code: defaultCode }));
    }
  }, [activeSubjects, defaultCode, form.id, form.subject_code]);

  const handleEnableNotifications = async () => {
    const res = await requestNotificationPermission();
    setPerm(res);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!form.label.trim()) return;
    setSaving(true);
    try {
      await onSaveReminder(form);
      setFormOpen(false);
      setForm(makeEmpty());
    } finally {
      setSaving(false);
    }
  };

  const openEdit = (r) => {
    setForm({
      id: r.id,
      label: r.label || '',
      subject_code: r.subject_code || defaultCode,
      remind_time: r.remind_time || '07:00',
      repeat_mode: r.repeat_mode || 'daily',
      specific_date: r.specific_date || todayISO(),
      is_enabled: Boolean(r.is_enabled),
    });
    setFormOpen(true);
  };

  return (
    <div className="card sr-panel">
      <div className="sr-panel-head">
        <div>
          <h3 className="sr-panel-title">Study Alarms &amp; Reminders</h3>
          <p className="sr-muted">In-app chime and optional browser notification while PrepLedger is open.</p>
        </div>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => playChime('alarm')}>
            <IconVolume style={{ width: 14, height: 14 }} />
            Test Chime
          </button>
          <button type="button" className="btn btn-primary btn-sm" onClick={() => { setForm(makeEmpty()); setFormOpen(true); }}>
            <IconPlus style={{ width: 14, height: 14 }} />
            Add Alarm
          </button>
        </div>
      </div>

      {perm === 'default' && (
        <div className="sr-notice-bar">
          <span>Enable browser notifications so reminders appear even if another tab is active.</span>
          <button type="button" className="btn btn-secondary btn-sm" onClick={handleEnableNotifications}>
            Enable Alerts
          </button>
        </div>
      )}

      {formOpen && (
        <form className="sr-editor-card" onSubmit={handleSubmit}>
          <div className="sr-editor-grid">
            <label className="sr-field sr-field--wide">
              <span>Reminder Label</span>
              <input
                type="text"
                className="input"
                placeholder="e.g. Morning Ind AS revision block"
                value={form.label}
                onChange={(e) => setForm((f) => ({ ...f, label: e.target.value }))}
                required
                minLength={2}
              />
            </label>
            <label className="sr-field">
              <span>Time</span>
              <input type="time" className="input" value={form.remind_time} onChange={(e) => setForm((f) => ({ ...f, remind_time: e.target.value }))} required />
            </label>
            <label className="sr-field">
              <span>Repeat</span>
              <select className="select" value={form.repeat_mode} onChange={(e) => setForm((f) => ({ ...f, repeat_mode: e.target.value }))}>
                <option value="daily">Daily</option>
                <option value="weekdays">Weekdays (Mon–Fri)</option>
                <option value="once">Once</option>
              </select>
            </label>
            {form.repeat_mode === 'once' && (
              <label className="sr-field">
                <span>Date</span>
                <input type="date" className="input" value={form.specific_date} onChange={(e) => setForm((f) => ({ ...f, specific_date: e.target.value }))} />
              </label>
            )}
            <label className="sr-field">
              <span>Subject</span>
              <select className="select" value={form.subject_code} onChange={(e) => setForm((f) => ({ ...f, subject_code: e.target.value }))}>
                {activeSubjects.map((s) => (
                  <option key={s.code} value={s.code}>{s.label}</option>
                ))}
                {form.id && form.subject_code && form.subject_code !== 'GENERAL' && !activeSubjects.some((s) => s.code === form.subject_code) && (
                  <option value={form.subject_code}>{SUBJECT_LABEL_MAP[form.subject_code] || form.subject_code} (inactive)</option>
                )}
                <option value="GENERAL">General</option>
              </select>
            </label>
          </div>
          <div className="sr-form-btns">
            <button type="submit" className="btn btn-primary btn-sm" disabled={saving}>
              {saving ? 'Saving...' : form.id ? 'Update Alarm' : 'Save Alarm'}
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setFormOpen(false)}>Cancel</button>
          </div>
        </form>
      )}

      {reminders.length === 0 ? (
        <div className="empty-state sr-empty">
          <IconBell style={{ width: 20, height: 20, opacity: 0.6 }} />
          <p>No study alarms configured yet.</p>
        </div>
      ) : (
        <div className="sr-list">
          {reminders.map((r) => (
            <div key={r.id} className={`sr-item ${!r.is_enabled ? 'is-muted' : ''}`}>
              <div className="sr-alarm-time">{r.remind_time}</div>
              <div className="sr-item-body">
                <div className="sr-item-title">{r.label}</div>
                <div className="sr-item-meta">
                  <span className="badge badge-neutral">{r.repeat_mode}</span>
                  <span className="badge badge-info">{SUBJECT_LABEL_MAP[r.subject_code] || r.subject_code}</span>
                  {r.repeat_mode === 'once' && r.specific_date && <span>{r.specific_date}</span>}
                </div>
              </div>
              <div className="sr-item-actions">
                <button
                  type="button"
                  className={`btn btn-sm ${r.is_enabled ? 'btn-secondary' : 'btn-ghost'}`}
                  onClick={() => onToggleReminder(r.id)}
                >
                  {r.is_enabled ? 'On' : 'Off'}
                </button>
                <button type="button" className="btn btn-ghost btn-sm sr-icon-btn" aria-label="Edit alarm" onClick={() => openEdit(r)}>
                  <IconEdit style={{ width: 15, height: 15 }} />
                </button>
                <button type="button" className="btn btn-ghost btn-sm sr-icon-btn" aria-label="Delete alarm" onClick={() => onDeleteReminder(r.id)}>
                  <IconTrash style={{ width: 15, height: 15 }} />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
