import React, { useState, useMemo, useEffect, useRef } from 'react';
import { CHECKLIST_STATUS_META, fmtMinutes, fmtNumIN } from '../utils.js';
import { chapterMetaKey, exportSyllabusCSV, parseSyllabusCSV } from '../storage.js';
import { IconDownload, IconLayers, IconPlus, IconTrash, IconUpload } from '../icons.jsx';

const LEDGER_STATUSES = [
  'Not Started',
  'In Progress',
  'Revision 1',
  'Revision 2',
  'TYK/PYQ Done',
  'Completed',
];

export default function SubjectsChecklist({
  subjects = [],
  personalization,
  checklist = [],
  meta,
  onUpdateMeta,
  onUpsertChecklist,
  onImportChapters,
  onBulkAdd,
  onDeleteChecklist,
  onNotify,
}) {
  const activeSubjects = useMemo(() => subjects.filter((s) => s.is_active !== false), [subjects]);
  const completedSpom = Array.isArray(personalization?.completed_spom) ? personalization.completed_spom : [];

  const [selectedCode, setSelectedCode] = useState(activeSubjects[0]?.code || 'FR');
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [sortBy, setSortBy] = useState('order'); // order | priority | logged | target
  const [newTitle, setNewTitle] = useState('');
  const [bulkOpen, setBulkOpen] = useState(false);
  const [bulkText, setBulkText] = useState('');
  const [busy, setBusy] = useState(false);
  const fileRef = useRef(null);

  useEffect(() => {
    if (activeSubjects.length && !activeSubjects.some((s) => s.code === selectedCode)) {
      setSelectedCode(activeSubjects[0].code);
    }
  }, [activeSubjects, selectedCode]);

  const activeSubject = activeSubjects.find((s) => s.code === selectedCode) || activeSubjects[0];
  const chMeta = meta?.chapter_meta || {};

  const updateChapterField = (subjectCode, title, patch) => {
    onUpdateMeta?.((cur) => {
      const k = chapterMetaKey(subjectCode, title);
      const prev = cur.chapter_meta?.[k] || {};
      return {
        ...cur,
        chapter_meta: {
          ...cur.chapter_meta,
          [k]: { ...prev, ...patch },
        },
      };
    });
  };

  const items = useMemo(() => {
    const ql = query.trim().toLowerCase();
    const list = checklist.filter((c) => {
      if (c.subject_code !== selectedCode) return false;
      const cm = chMeta[chapterMetaKey(c.subject_code, c.title)] || {};
      const effStatus = cm.status || 'Not Started';
      if (statusFilter !== 'all' && c.status !== statusFilter && effStatus !== statusFilter) return false;
      if (ql && !String(c.title || '').toLowerCase().includes(ql)) return false;
      return true;
    });
    if (sortBy === 'priority') {
      const rank = { A: 0, B: 1, C: 2 };
      return [...list].sort((a, b) => (rank[chMeta[chapterMetaKey(a.subject_code, a.title)]?.priority || 'B'] ?? 1) - (rank[chMeta[chapterMetaKey(b.subject_code, b.title)]?.priority || 'B'] ?? 1));
    }
    if (sortBy === 'logged') {
      return [...list].sort((a, b) => Number(chMeta[chapterMetaKey(b.subject_code, b.title)]?.logged_hours || 0) - Number(chMeta[chapterMetaKey(a.subject_code, a.title)]?.logged_hours || 0));
    }
    if (sortBy === 'target') {
      return [...list].sort((a, b) => Number(chMeta[chapterMetaKey(b.subject_code, b.title)]?.target_hours || 0) - Number(chMeta[chapterMetaKey(a.subject_code, a.title)]?.target_hours || 0));
    }
    return list;
  }, [checklist, selectedCode, statusFilter, query, sortBy, chMeta]);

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

  const handleExportCSV = () => {
    const rows = checklist.map((c) => {
      const cm = chMeta[chapterMetaKey(c.subject_code, c.title)] || {};
      return {
        subject_code: c.subject_code,
        name: c.title,
        target_hours: cm.target_hours || 0,
        logged_hours: cm.logged_hours || 0,
        status: cm.status || CHECKLIST_STATUS_META[c.status]?.label || 'Not Started',
        priority: cm.priority || 'B',
        pyq_done: Boolean(cm.pyq_done),
      };
    });
    exportSyllabusCSV(rows);
    onNotify?.('Exported syllabus CSV', 'success');
  };

  const handleImportCSV = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      const rows = parseSyllabusCSV(text);
      if (!rows.length) {
        onNotify?.('No valid rows found in CSV', 'warning');
        return;
      }
      onUpdateMeta?.((cur) => {
        const nextMeta = { ...cur.chapter_meta };
        rows.forEach((r) => {
          const k = chapterMetaKey(r.subject_code, r.name);
          nextMeta[k] = {
            target_hours: r.target_hours,
            logged_hours: r.logged_hours,
            status: r.status,
            priority: r.priority,
            pyq_done: r.pyq_done,
          };
        });
        return { ...cur, chapter_meta: nextMeta };
      });
      onNotify?.(`Imported ${rows.length} ledger rows`, 'success');
    } catch (err) {
      onNotify?.('Failed to parse CSV', 'error');
    } finally {
      e.target.value = '';
    }
  };

  return (
    <div className="sr-stack">
      {/* Active Subject Progress */}
      <div className="card sr-panel">
        <div className="sr-panel-head">
          <h3 className="sr-panel-title">Active Subjects</h3>
          <div style={{ display: 'flex', gap: 6 }}>
            <button type="button" className="btn btn-ghost btn-sm" onClick={handleExportCSV} title="Export Syllabus CSV">
              <IconDownload style={{ width: 13, height: 13 }} />
              CSV
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => fileRef.current?.click()} title="Import Syllabus CSV">
              <IconUpload style={{ width: 13, height: 13 }} />
              Import
            </button>
            <input ref={fileRef} type="file" accept=".csv,text/csv" style={{ display: 'none' }} onChange={handleImportCSV} />
          </div>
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

      {/* Inline-Editable Study Ledger */}
      <div className="card sr-panel">
        <div className="sr-panel-head">
          <h3 className="sr-panel-title">{activeSubject?.name || selectedCode}</h3>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => onImportChapters(selectedCode)}>
              <IconLayers style={{ width: 14, height: 14 }} />
              Import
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
              <textarea className="textarea" rows={4} value={bulkText} onChange={(e) => setBulkText(e.target.value)} />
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
            placeholder="Filter chapters..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            style={{ flex: '1 1 150px' }}
          />
          <select className="select sr-compact-sel" aria-label="Filter status" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="all">All</option>
            {LEDGER_STATUSES.map((st) => <option key={st} value={st}>{st}</option>)}
          </select>
          <select className="select sr-compact-sel" aria-label="Sort ledger" value={sortBy} onChange={(e) => setSortBy(e.target.value)}>
            <option value="order">Default</option>
            <option value="priority">Priority (A–C)</option>
            <option value="logged">Logged hrs</option>
            <option value="target">Target hrs</option>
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
          <div className="sr-ledger-list">
            {items.map((item) => {
              const cm = chMeta[chapterMetaKey(item.subject_code, item.title)] || {};
              const effStatus = cm.status || (item.status === 'completed' ? 'Completed' : item.status === 'revised' ? 'Revision 2' : item.status === 'in_progress' ? 'In Progress' : 'Not Started');
              return (
                <div key={item.id} className="sr-ledger-row">
                  <div className="sr-ledger-top">
                    <span className="sr-item-title">{item.title}</span>
                    <button type="button" className="btn btn-ghost btn-sm sr-icon-btn" aria-label="Delete topic" onClick={() => onDeleteChecklist(item.id)}>
                      <IconTrash style={{ width: 13, height: 13 }} />
                    </button>
                  </div>
                  <div className="sr-ledger-controls">
                    <select
                      className="select sr-ledger-sel"
                      aria-label="Priority"
                      value={cm.priority || 'B'}
                      onChange={(e) => updateChapterField(item.subject_code, item.title, { priority: e.target.value })}
                    >
                      <option value="A">A</option>
                      <option value="B">B</option>
                      <option value="C">C</option>
                    </select>
                    <select
                      className="select sr-ledger-sel"
                      aria-label="Chapter status"
                      value={effStatus}
                      onChange={(e) => {
                        const val = e.target.value;
                        updateChapterField(item.subject_code, item.title, { status: val });
                        const mapBack = { 'Not Started': 'not_started', 'In Progress': 'in_progress', 'Revision 1': 'in_progress', 'Revision 2': 'revised', 'TYK/PYQ Done': 'completed', Completed: 'completed' };
                        onUpsertChecklist({ ...item, status: mapBack[val] || 'in_progress' });
                      }}
                    >
                      {LEDGER_STATUSES.map((st) => <option key={st} value={st}>{st}</option>)}
                    </select>
                    <label className="sr-ledger-num" title="Target hours">
                      <span>T</span>
                      <input
                        type="number"
                        min={0}
                        max={200}
                        step={0.5}
                        value={cm.target_hours ?? ''}
                        placeholder="0"
                        onChange={(e) => updateChapterField(item.subject_code, item.title, { target_hours: Number(e.target.value) || 0 })}
                      />
                    </label>
                    <label className="sr-ledger-num" title="Logged hours">
                      <span>L</span>
                      <input
                        type="number"
                        min={0}
                        max={500}
                        step={0.25}
                        value={cm.logged_hours ?? ''}
                        placeholder="0"
                        onChange={(e) => updateChapterField(item.subject_code, item.title, { logged_hours: Number(e.target.value) || 0 })}
                      />
                    </label>
                    <label className="sr-ledger-pyq" title="PYQ / TYK done">
                      <input
                        type="checkbox"
                        checked={Boolean(cm.pyq_done)}
                        onChange={(e) => updateChapterField(item.subject_code, item.title, { pyq_done: e.target.checked })}
                      />
                      <span>PYQ</span>
                    </label>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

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
