import React, { useState } from 'react';
import { SUBJECT_LABEL_MAP, fmtDateOrdinal } from '../utils.js';
import { IconPlus, IconTrash } from '../icons.jsx';

export default function ScratchpadDrawer({
  notes = [],
  activeSubject = 'FR',
  activeChapter = '',
  onAddNote,
  onDeleteNote,
}) {
  const [text, setText] = useState('');

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!text.trim()) return;
    onAddNote({
      text: text.trim(),
      subject_code: activeSubject,
      chapter: activeChapter,
    });
    setText('');
  };

  return (
    <div className="sr-stack">
      <form className="card sr-panel" onSubmit={handleSubmit}>
        <div className="sr-panel-head">
          <h4 className="sr-panel-title">Quick Scratchpad</h4>
          <span className="badge badge-neutral">
            {SUBJECT_LABEL_MAP[activeSubject] || activeSubject}
            {activeChapter ? ` · ${activeChapter}` : ''}
          </span>
        </div>
        <textarea
          className="textarea"
          rows={3}
          placeholder="Park a distraction, doubt, or section reference..."
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <div className="sr-form-btns">
          <button type="submit" className="btn btn-primary btn-sm">
            <IconPlus style={{ width: 13, height: 13 }} />
            Save Note
          </button>
        </div>
      </form>

      <div className="card sr-panel">
        <h4 className="sr-panel-title">Captured Notes ({notes.length})</h4>
        {notes.length === 0 ? (
          <p className="sr-muted" style={{ margin: 0, fontSize: 12.5 }}>No notes parked yet.</p>
        ) : (
          <div className="sr-list">
            {notes.map((n) => (
              <div key={n.id} className="sr-item sr-item--compact">
                <div className="sr-item-body">
                  <div className="sr-item-title" style={{ whiteSpace: 'pre-wrap' }}>{n.text}</div>
                  <div className="sr-item-meta">
                    <span className="badge badge-info">{SUBJECT_LABEL_MAP[n.subject_code] || n.subject_code}</span>
                    {n.chapter && <span>{n.chapter}</span>}
                    {n.created_at && <span>{fmtDateOrdinal(String(n.created_at).slice(0, 10))}</span>}
                  </div>
                </div>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm sr-icon-btn"
                  aria-label="Delete note"
                  onClick={() => onDeleteNote(n.id)}
                >
                  <IconTrash style={{ width: 13, height: 13 }} />
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
