import React, { useState, useMemo, useEffect } from 'react';
import { CHECKLIST_STATUS_META, fmtMinutes, fmtNumIN } from '../utils.js';
import { IconPlus, IconTrash, IconLayers } from '../icons.jsx';

export default function SubjectsChecklist({
  subjects = [],
  personalization,
  checklist = [],
  onUpsertChecklist,
  onImportChapters,
  onBulkAdd,
  onDeleteChecklist,
}) {
  const activeSubjects = useMemo(
    () => subjects.filter((s) => s.is_active !== false),
    [subjects]
  );
  const completedSpom = Array.isArray(personalization?.completed_spom) ? personalization.completed_spom : [];

  const [selectedCode, setSelectedCode] = useState(activeSubjects[0]?.code || 'FR');
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [newTitle, setNewTitle] = useState('');
  const [bulkOpen, setBulkOpen] = useState(false);
  const [bulkText, setBulkText] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (activeSubjects.length && !activeSubjects.some((s) => s.code === selectedCode)) {
      setSelectedCode(activeSubjects[0].code);
    }
  }, [activeSubjects, selectedCode]);

  const activeSubject = activeSubjects.find((s) => s.code === selectedCode) || activeSubjects[0];

  const items = useMemo(() => {
    const ql = query.trim().toLowerCase();
    return checklist.filter((c) => {
      if (c.subject_code !== selectedCode) return false;
      if (statusFilter !== 'all' && c.status !== statusFilter) return false;
      if (ql && !String(c.title || '').toLowerCase().includes(ql)) return false;
      return true;
    });
  }, [checklist, selectedCode, statusFilter, query]);

  const handleAdd = async (e) => {
    e.preventDefault();
    if (newTitle.trim().length < 2) return;
    setBusy(true);
    try {
      await onUpsertChecklist({ subject_code: selectedCode, title: newTitle.trim(), status: 'not_started' });
      setNewTitle('');
    } finally {
      setBusy(false);
    }
  };

  const handleBulk = async (e) => {
    e.preventDefault();
    const lines = bulkText.split('\n').map((l) => l.trim()).filter(Boolean);
    if (!lines.length) return;
    setBusy(true);
    try {
      await onBulkAdd(selectedCode, lines);
      setBulkText('');
      setBulkOpen(false);
    } finally {
      setBusy(false);
    }
  };

  const handleCycleStatus = (item) => {
    const meta = CHECKLIST_STATUS_META[item.status] || CHECKLIST_STATUS_META.not_started;
    onUpsertChecklist({
      id: item.id,
      subject_code: item.subject_code,
      title: item.title,
      status: meta.next,
      target_date: item.target_date,
      notes: item.notes,
      chapter_code: item.chapter_code,
    });
  };

  return (
    <div className="sr-stack">
      {/* Active Subject Progress (filtered to user's CA Final group + pending SPOM) */}
      <div className="card sr-panel">
        <div className="sr-panel-head">
          <h3 className="sr-panel-title">Active Subjects</h3>
        </div>
        <div className="sr-subj-grid">
          {activeSubjects.map((s) => {
            const active = s.code === selectedCode;
            return (
              <button
                key={s.code}
                type="button"
                className={`sr-subj-card ${active ? 'is-selected' : ''}`}
                onClick={() => setSelectedCode(s.code)}
              >
                <div className="sr-subj-top">
                  <strong>{s.code === 'LAW_SPOM' ? 'SPOM Set A' : s.code === 'SCPM_SPOM' ? 'SPOM Set B' : `P${s.paper_number} · ${s.code}`}</strong>
                  <span className="sr-subj-pct">{s.overall_pct}%</span>
                </div>
                <div className="sr-subj-name">{s.name}</div>
                <div className="ui-progress" style={{ marginTop: 8 }}>
                  <div className="ui-progress__fill" style={{ width: `${s.overall_pct}%` }} />
                </div>
                <div className="sr-subj-stats">
                  <span>{s.checklist_completed}/{s.checklist_total} topics</span>
                  <span>{fmtMinutes(s.focus_minutes)}</span>
                  {s.mcq_total > 0 && <span>MCQ {fmtNumIN(s.mcq_mastered)}/{fmtNumIN(s.mcq_total)}</span>}
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Checklist */}
      <div className="card sr-panel">
        <div className="sr-panel-head">
          <h3 className="sr-panel-title">{activeSubject?.name || selectedCode}</h3>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => onImportChapters(selectedCode)}>
              <IconLayers style={{ width: 14, height: 14 }} />
              Import Chapters
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setBulkOpen((v) => !v)}>
              Bulk Add
            </button>
          </div>
        </div>

        <form className="sr-add-row" onSubmit={handleAdd}>
          <input
            type="text"
            className="input"
            placeholder="Add chapter or topic..."
            value={newTitle}
            onChange={(e) => setNewTitle(e.target.value)}
            required
            minLength={2}
          />
          <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
            <IconPlus style={{ width: 14, height: 14 }} />
            Add
          </button>
        </form>

        {bulkOpen && (
          <form className="sr-editor-card" onSubmit={handleBulk}>
            <label className="sr-field">
              <span>One topic per line</span>
              <textarea
                className="textarea"
                rows={4}
                value={bulkText}
                onChange={(e) => setBulkText(e.target.value)}
              />
            </label>
            <div className="sr-form-btns">
              <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>Add Lines</button>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setBulkOpen(false)}>Cancel</button>
            </div>
          </form>
        )}

        <div className="sr-filter-row">
          <input
            type="search"
            className="input"
            placeholder="Filter..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            style={{ flex: '1 1 180px' }}
          />
          <select className="select sr-compact-sel" aria-label="Filter status" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="all">All</option>
            <option value="not_started">Not started</option>
            <option value="in_progress">In progress</option>
            <option value="completed">Completed</option>
            <option value="revised">Revised</option>
          </select>
        </div>

        {items.length === 0 ? (
          <div className="empty-state sr-empty">
            <p>No topics</p>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => onImportChapters(selectedCode)}>
              Import chapters
            </button>
          </div>
        ) : (
          <div className="sr-list">
            {items.map((item) => {
              const meta = CHECKLIST_STATUS_META[item.status] || CHECKLIST_STATUS_META.not_started;
              return (
                <div key={item.id} className="sr-item sr-item--compact">
                  <div className="sr-item-body">
                    <div className="sr-item-title">{item.title}</div>
                  </div>
                  <div className="sr-item-actions">
                    <button
                      type="button"
                      className={`badge ${meta.badge} sr-status-pill`}
                      onClick={() => handleCycleStatus(item)}
                    >
                      {meta.label}
                    </button>
                    <button type="button" className="btn btn-ghost btn-sm sr-icon-btn" aria-label="Delete topic" onClick={() => onDeleteChecklist(item.id)}>
                      <IconTrash style={{ width: 14, height: 14 }} />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Completed / Exempt SPOM History */}
      {completedSpom.length > 0 && (
        <div className="card sr-panel">
          <h4 className="sr-panel-title">SPOM History</h4>
          <div className="sr-list">
            {completedSpom.map((s) => (
              <div key={s.code} className="sr-item sr-item--compact is-done">
                <div className="sr-item-body">
                  <div className="sr-item-title">{s.short_label} · {s.name}</div>
                </div>
                <span className="badge badge-success">{s.status === 'exempt' ? 'Exempt' : 'Cleared'}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
