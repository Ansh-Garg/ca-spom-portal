import React, { useState, useMemo, useEffect } from 'react';
import { SUBJECT_LABEL_MAP, REVISION_STAGE_LABELS, fmtDateOrdinal, getActiveSubjectOptions, todayISO } from '../utils.js';
import { IconPlus, IconCheck, IconTrash, IconRefresh } from '../icons.jsx';

export default function RevisionPlanner({
  revisions = [],
  personalization,
  dbChapters = [],
  onSaveRevision,
  onAdvanceRevision,
  onDeleteRevision,
}) {
  const todayStr = todayISO();
  const activeSubjects = useMemo(() => getActiveSubjectOptions(personalization), [personalization]);
  const [formOpen, setFormOpen] = useState(false);
  const [topic, setTopic] = useState('');
  const [subjectCode, setSubjectCode] = useState(activeSubjects[0]?.code || 'FR');
  const [dueDate, setDueDate] = useState(todayStr);
  const [notes, setNotes] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!activeSubjects.some((s) => s.code === subjectCode)) {
      setSubjectCode(activeSubjects[0]?.code || 'FR');
    }
  }, [activeSubjects, subjectCode]);

  const chapterSuggestions = useMemo(() => {
    const sc = subjectCode.toUpperCase();
    return dbChapters.filter((ch) => {
      const sn = String(ch.set_name || '').toUpperCase();
      return (sc === 'LAW_SPOM' && sn === 'A') || (sc === 'SCPM_SPOM' && sn === 'B') || sn === sc || String(ch.code || '').toUpperCase().startsWith(`${sc}_`);
    });
  }, [dbChapters, subjectCode]);

  const buckets = useMemo(() => {
    const due = [];
    const upcoming = [];
    const done = [];
    revisions.forEach((r) => {
      if (r.status === 'completed') done.push(r);
      else if (String(r.due_date || '') <= todayStr) due.push(r);
      else upcoming.push(r);
    });
    return { due, upcoming, done };
  }, [revisions, todayStr]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (topic.trim().length < 2) return;
    setSaving(true);
    try {
      await onSaveRevision({ subject_code: subjectCode, topic_title: topic.trim(), stage: 1, due_date: dueDate, notes: notes.trim() });
      setTopic('');
      setNotes('');
      setFormOpen(false);
    } finally {
      setSaving(false);
    }
  };

  const renderGroup = (title, list, isDone = false) => (
    <div className="sr-rev-group">
      <div className="sr-label-caps" style={{ marginBottom: 8 }}>{title} ({list.length})</div>
      {list.length === 0 ? (
        <p className="sr-muted" style={{ margin: 0, fontSize: 12 }}>—</p>
      ) : (
        <div className="sr-list">
          {list.map((r) => (
            <div key={r.id} className={`sr-item ${isDone ? 'is-done' : ''}`}>
              <div className="sr-item-body">
                <div className="sr-item-title">{r.topic_title}</div>
                <div className="sr-item-meta">
                  <span className="badge badge-info">{SUBJECT_LABEL_MAP[r.subject_code] || r.subject_code}</span>
                  <span className="badge badge-neutral">{REVISION_STAGE_LABELS[r.stage] || `R${r.stage}`}</span>
                  <span>{isDone ? fmtDateOrdinal(r.last_completed_at || r.due_date) : `Due ${fmtDateOrdinal(r.due_date)}`}</span>
                </div>
                {r.notes && <div className="sr-item-note">{r.notes}</div>}
              </div>
              <div className="sr-item-actions">
                {!isDone && (
                  <button type="button" className="btn btn-secondary btn-sm" onClick={() => onAdvanceRevision(r.id)}>
                    {r.stage >= 4 ? <IconCheck style={{ width: 13, height: 13 }} /> : <IconRefresh style={{ width: 13, height: 13 }} />}
                    {r.stage >= 4 ? 'Done' : 'Next'}
                  </button>
                )}
                <button type="button" className="btn btn-ghost btn-sm sr-icon-btn" aria-label="Delete revision" onClick={() => onDeleteRevision(r.id)}>
                  <IconTrash style={{ width: 14, height: 14 }} />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );

  return (
    <div className="card sr-panel">
      <div className="sr-panel-head">
        <h3 className="sr-panel-title">Revision Planner</h3>
        <button type="button" className="btn btn-primary btn-sm" onClick={() => setFormOpen((v) => !v)}>
          <IconPlus style={{ width: 14, height: 14 }} />
          Add
        </button>
      </div>

      {formOpen && (
        <form className="sr-editor-card" onSubmit={handleSubmit}>
          <div className="sr-editor-grid">
            <label className="sr-field">
              <span>Subject</span>
              <select className="select" value={subjectCode} onChange={(e) => setSubjectCode(e.target.value)}>
                {activeSubjects.map((s) => (
                  <option key={s.code} value={s.code}>{s.label}</option>
                ))}
              </select>
            </label>
            <label className="sr-field">
              <span>Due ({fmtDateOrdinal(dueDate)})</span>
              <input type="date" className="input" value={dueDate} onChange={(e) => setDueDate(e.target.value)} required />
            </label>
            {chapterSuggestions.length > 0 && (
              <label className="sr-field sr-field--wide">
                <span>Chapter (optional)</span>
                <select className="select" value="" onChange={(e) => e.target.value && setTopic(e.target.value)}>
                  <option value="">Select chapter...</option>
                  {chapterSuggestions.map((ch) => (
                    <option key={ch.code || ch.name} value={ch.name}>{ch.name}</option>
                  ))}
                </select>
              </label>
            )}
            <label className="sr-field sr-field--wide">
              <span>Topic</span>
              <input
                type="text"
                className="input"
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
                required
                minLength={2}
              />
            </label>
            <label className="sr-field sr-field--wide">
              <span>Notes</span>
              <input type="text" className="input" value={notes} onChange={(e) => setNotes(e.target.value)} />
            </label>
          </div>
          <div className="sr-form-btns">
            <button type="submit" className="btn btn-primary btn-sm" disabled={saving}>{saving ? 'Saving...' : 'Schedule'}</button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setFormOpen(false)}>Cancel</button>
          </div>
        </form>
      )}

      <div className="sr-rev-stack">
        {renderGroup('Due', buckets.due)}
        {renderGroup('Upcoming', buckets.upcoming)}
        {renderGroup('Completed', buckets.done, true)}
      </div>
    </div>
  );
}
