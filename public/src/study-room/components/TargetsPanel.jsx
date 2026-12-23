import React, { useState, useMemo, useEffect } from 'react';
import { SUBJECT_LABEL_MAP, fmtDateOrdinal, fmtMinutes, getActiveSubjectOptions, todayISO } from '../utils.js';
import { IconPlus, IconCheck, IconEdit, IconTrash } from '../icons.jsx';

export default function TargetsPanel({
  targets = [],
  personalization,
  defaultDate,
  onSaveTarget,
  onToggleTarget,
  onDeleteTarget,
}) {
  const activeSubjects = useMemo(() => getActiveSubjectOptions(personalization), [personalization]);
  const defaultCode = activeSubjects[0]?.code || 'FR';

  const makeEmpty = (period = 'daily') => ({
    id: null,
    title: '',
    period,
    subject_code: defaultCode,
    target_date: defaultDate || todayISO(),
    target_minutes: 60,
    notes: '',
  });

  const [periodFilter, setPeriodFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const [subjectFilter, setSubjectFilter] = useState('all');
  const [formOpen, setFormOpen] = useState(false);
  const [form, setForm] = useState(() => makeEmpty('daily'));
  const [saving, setSaving] = useState(false);
  const [confirmDeleteId, setConfirmDeleteId] = useState(null);

  useEffect(() => {
    if (subjectFilter !== 'all' && !activeSubjects.some((s) => s.code === subjectFilter)) {
      setSubjectFilter('all');
    }
  }, [activeSubjects, subjectFilter]);

  const filtered = useMemo(() => {
    return targets.filter((t) => {
      if (periodFilter !== 'all' && t.period !== periodFilter) return false;
      if (statusFilter !== 'all' && t.status !== statusFilter) return false;
      if (subjectFilter !== 'all' && t.subject_code !== subjectFilter) return false;
      return true;
    });
  }, [targets, periodFilter, statusFilter, subjectFilter]);

  const counts = useMemo(() => {
    const out = { daily: 0, weekly: 0, monthly: 0 };
    targets.forEach((t) => {
      if (out[t.period] !== undefined) out[t.period] += 1;
    });
    return out;
  }, [targets]);

  const openCreate = (period = 'daily') => {
    setForm(makeEmpty(period));
    setFormOpen(true);
  };

  const openEdit = (t) => {
    setForm({
      id: t.id,
      title: t.title || '',
      period: t.period || 'daily',
      subject_code: t.subject_code || defaultCode,
      target_date: t.target_date || todayISO(),
      target_minutes: t.target_minutes || 60,
      notes: t.notes || '',
      status: t.status || 'pending',
    });
    setFormOpen(true);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!form.title.trim()) return;
    setSaving(true);
    try {
      await onSaveTarget(form);
      setFormOpen(false);
      setForm(makeEmpty('daily'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="card sr-panel">
      <div className="sr-panel-head">
        <h3 className="sr-panel-title">Study Targets</h3>
        <button type="button" className="btn btn-primary btn-sm" onClick={() => openCreate(periodFilter === 'all' ? 'daily' : periodFilter)}>
          <IconPlus style={{ width: 14, height: 14 }} />
          Add
        </button>
      </div>

      <div className="sr-filter-row">
        <div className="sr-seg" role="tablist" aria-label="Target period">
          {[
            { id: 'all', label: `All (${targets.length})` },
            { id: 'daily', label: `Daily (${counts.daily})` },
            { id: 'weekly', label: `Weekly (${counts.weekly})` },
            { id: 'monthly', label: `Monthly (${counts.monthly})` },
          ].map((p) => (
            <button
              key={p.id}
              type="button"
              role="tab"
              aria-selected={periodFilter === p.id}
              className={`sr-seg-btn ${periodFilter === p.id ? 'is-active' : ''}`}
              onClick={() => setPeriodFilter(p.id)}
            >
              {p.label}
            </button>
          ))}
        </div>

        <div className="sr-filter-selects">
          <select className="select sr-compact-sel" aria-label="Filter by subject" value={subjectFilter} onChange={(e) => setSubjectFilter(e.target.value)}>
            <option value="all">All subjects</option>
            {activeSubjects.map((s) => (
              <option key={s.code} value={s.code}>{s.label}</option>
            ))}
          </select>
          <select className="select sr-compact-sel" aria-label="Filter by status" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="all">All</option>
            <option value="pending">Pending</option>
            <option value="completed">Done</option>
          </select>
        </div>
      </div>

      {formOpen && (
        <form className="sr-editor-card" onSubmit={handleSubmit}>
          <div className="sr-editor-grid">
            <label className="sr-field sr-field--wide">
              <span>Title</span>
              <input
                type="text"
                className="input"
                value={form.title}
                onChange={(e) => setForm((f) => ({ ...f, title: e.target.value }))}
                required
                minLength={2}
              />
            </label>
            <label className="sr-field">
              <span>Period</span>
              <select className="select" value={form.period} onChange={(e) => setForm((f) => ({ ...f, period: e.target.value }))}>
                <option value="daily">Daily</option>
                <option value="weekly">Weekly</option>
                <option value="monthly">Monthly</option>
              </select>
            </label>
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
            <label className="sr-field">
              <span>Date ({fmtDateOrdinal(form.target_date)})</span>
              <input type="date" className="input" value={form.target_date} onChange={(e) => setForm((f) => ({ ...f, target_date: e.target.value }))} required />
            </label>
            <label className="sr-field">
              <span>Minutes</span>
              <input
                type="number"
                className="input"
                min={5}
                max={1440}
                step={5}
                value={form.target_minutes}
                onChange={(e) => setForm((f) => ({ ...f, target_minutes: Number(e.target.value) || 60 }))}
              />
            </label>
            <label className="sr-field sr-field--wide">
              <span>Notes</span>
              <input
                type="text"
                className="input"
                value={form.notes}
                onChange={(e) => setForm((f) => ({ ...f, notes: e.target.value }))}
              />
            </label>
          </div>
          <div className="sr-form-btns">
            <button type="submit" className="btn btn-primary btn-sm" disabled={saving}>
              {saving ? 'Saving...' : form.id ? 'Update' : 'Save'}
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setFormOpen(false)}>Cancel</button>
          </div>
        </form>
      )}

      {filtered.length === 0 ? (
        <div className="empty-state sr-empty">
          <p>No targets</p>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => openCreate(periodFilter === 'all' ? 'daily' : periodFilter)}>
            Add target
          </button>
        </div>
      ) : (
        <div className="sr-list">
          {filtered.map((t) => {
            const done = t.status === 'completed';
            return (
              <div key={t.id} className={`sr-item ${done ? 'is-done' : ''}`}>
                <button
                  type="button"
                  className={`sr-check-btn ${done ? 'is-checked' : ''}`}
                  aria-label={done ? 'Mark pending' : 'Mark complete'}
                  onClick={() => onToggleTarget(t.id)}
                >
                  {done && <IconCheck style={{ width: 14, height: 14 }} />}
                </button>
                <div className="sr-item-body">
                  <div className="sr-item-title">{t.title}</div>
                  <div className="sr-item-meta">
                    <span className="badge badge-neutral">{t.period}</span>
                    <span className="badge badge-info">{SUBJECT_LABEL_MAP[t.subject_code] || t.subject_code}</span>
                    <span>{fmtDateOrdinal(t.target_date)}</span>
                    <span>{fmtMinutes(t.target_minutes)}</span>
                  </div>
                  {t.notes && <div className="sr-item-note">{t.notes}</div>}
                </div>
                <div className="sr-item-actions">
                  <button type="button" className="btn btn-ghost btn-sm sr-icon-btn" aria-label="Edit target" onClick={() => openEdit(t)}>
                    <IconEdit style={{ width: 14, height: 14 }} />
                  </button>
                  {confirmDeleteId === t.id ? (
                    <button
                      type="button"
                      className="btn btn-danger btn-sm"
                      onClick={() => { setConfirmDeleteId(null); onDeleteTarget(t.id); }}
                    >
                      Confirm
                    </button>
                  ) : (
                    <button type="button" className="btn btn-ghost btn-sm sr-icon-btn" aria-label="Delete target" onClick={() => setConfirmDeleteId(t.id)}>
                      <IconTrash style={{ width: 14, height: 14 }} />
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
