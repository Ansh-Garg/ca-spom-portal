import React, { useState, useMemo } from 'react';
import { SUBJECT_OPTIONS, SUBJECT_LABEL_MAP, REVISION_STAGE_LABELS, fmtDateIN, todayISO } from '../utils.js';
import { IconPlus, IconCheck, IconTrash, IconRefresh } from '../icons.jsx';

export default function RevisionPlanner({ revisions = [], onSaveRevision, onAdvanceRevision, onDeleteRevision }) {
  const todayStr = todayISO();
  const [formOpen, setFormOpen] = useState(false);
  const [topic, setTopic] = useState('');
  const [subjectCode, setSubjectCode] = useState('FR');
  const [dueDate, setDueDate] = useState(todayStr);
  const [notes, setNotes] = useState('');
  const [saving, setSaving] = useState(false);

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

  const renderGroup = (title, list, emptyText, isDone = false) => (
    <div className="sr-rev-group">
      <div className="pl-kicker" style={{ marginBottom: 8 }}>{title} ({list.length})</div>
      {list.length === 0 ? (
        <p className="sr-muted" style={{ margin: 0 }}>{emptyText}</p>
      ) : (
        <div className="sr-list">
          {list.map((r) => (
            <div key={r.id} className={`sr-item ${isDone ? 'is-done' : ''}`}>
              <div className="sr-item-body">
                <div className="sr-item-title">{r.topic_title}</div>
                <div className="sr-item-meta">
                  <span className="badge badge-info">{SUBJECT_LABEL_MAP[r.subject_code] || r.subject_code}</span>
                  <span className="badge badge-neutral">{REVISION_STAGE_LABELS[r.stage] || `R${r.stage}`}</span>
                  <span>{isDone ? `Completed ${fmtDateIN(r.last_completed_at || r.due_date)}` : `Due ${fmtDateIN(r.due_date)}`}</span>
                </div>
                {r.notes && <div className="sr-item-note">{r.notes}</div>}
              </div>
              <div className="sr-item-actions">
                {!isDone && (
                  <button type="button" className="btn btn-secondary btn-sm" onClick={() => onAdvanceRevision(r.id)}>
                    {r.stage >= 4 ? <IconCheck style={{ width: 14, height: 14 }} /> : <IconRefresh style={{ width: 14, height: 14 }} />}
                    {r.stage >= 4 ? 'Finish' : 'Done → Next'}
                  </button>
                )}
                <button type="button" className="btn btn-ghost btn-sm sr-icon-btn" aria-label="Delete revision" onClick={() => onDeleteRevision(r.id)}>
                  <IconTrash style={{ width: 15, height: 15 }} />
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
        <div>
          <h3 className="sr-panel-title">Spaced Revision Planner</h3>
          <p className="sr-muted">Each completed stage automatically schedules the next recall (+3d, +7d, +15d).</p>
        </div>
        <button type="button" className="btn btn-primary btn-sm" onClick={() => setFormOpen((v) => !v)}>
          <IconPlus style={{ width: 14, height: 14 }} />
          Schedule Revision
        </button>
      </div>

      {formOpen && (
        <form className="sr-editor-card" onSubmit={handleSubmit}>
          <div className="sr-editor-grid">
            <label className="sr-field sr-field--wide">
              <span>Topic / Standard</span>
              <input
                type="text"
                className="input"
                placeholder="e.g. Ind AS 103 Consolidation & NCI adjustments"
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
                required
                minLength={2}
              />
            </label>
            <label className="sr-field">
              <span>Subject</span>
              <select className="select" value={subjectCode} onChange={(e) => setSubjectCode(e.target.value)}>
                {SUBJECT_OPTIONS.map((s) => (
                  <option key={s.code} value={s.code}>{s.label}</option>
                ))}
              </select>
            </label>
            <label className="sr-field">
              <span>First Revision Due</span>
              <input type="date" className="input" value={dueDate} onChange={(e) => setDueDate(e.target.value)} required />
            </label>
            <label className="sr-field sr-field--wide">
              <span>Notes (optional)</span>
              <input type="text" className="input" placeholder="Key adjustments or summary page ref..." value={notes} onChange={(e) => setNotes(e.target.value)} />
            </label>
          </div>
          <div className="sr-form-btns">
            <button type="submit" className="btn btn-primary btn-sm" disabled={saving}>{saving ? 'Saving...' : 'Add to Planner'}</button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setFormOpen(false)}>Cancel</button>
          </div>
        </form>
      )}

      <div className="sr-rev-stack">
        {renderGroup('Due Today / Overdue', buckets.due, 'Nothing overdue. Great consistency.')}
        {renderGroup('Upcoming Schedule', buckets.upcoming, 'No upcoming revisions scheduled.')}
        {renderGroup('Completed Cycles', buckets.done, 'Completed 4-stage revisions appear here.', true)}
      </div>
    </div>
  );
}
