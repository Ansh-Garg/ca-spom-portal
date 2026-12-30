import React, { useState, useMemo, memo } from 'react';
import { createPortal } from 'react-dom';
import { fmtDateOrdinal, fmtNumIN } from '../utils.js';
import { IconAlert, IconCalendarJump, IconCheck, IconClose, IconEdit, IconPlus } from '../icons.jsx';

const GROUP_SHORT = {
  both: 'BOTH GROUPS',
  group_1: 'GROUP I',
  group_2: 'GROUP II',
};

const COLOR_DOTS = {
  default: 'var(--ds-bronze)',
  study: 'var(--ds-text)',
  revision: 'var(--ds-bronze)',
  focus: 'var(--ds-success)',
  exam: 'var(--ds-warning)',
  info: 'var(--ds-info)',
};

function computeCountdown(examDateIso, startTimeIst = '14:00', unit = 'days') {
  if (!examDateIso) return null;
  const hhmm = /^\d{2}:\d{2}$/.test(startTimeIst || '') ? startTimeIst : '14:00';
  const target = new Date(`${examDateIso}T${hhmm}:00+05:30`);
  if (Number.isNaN(target.getTime())) return null;
  const now = new Date();
  const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const parts = String(examDateIso).slice(0, 10).split('-').map(Number);
  const startTarget = new Date(parts[0], parts[1] - 1, parts[2]).getTime();
  const days = Math.round((startTarget - startToday) / 86400000);
  const hours = Math.round((target.getTime() - now.getTime()) / 3600000);
  const isPast = days < 0;
  if (unit === 'weeks') {
    const w = Math.floor(Math.abs(days) / 7);
    const rem = Math.abs(days) % 7;
    return { primary: `${w}w ${rem}d`, label: isPast ? 'PAST' : 'LEFT', isPast, days };
  }
  if (unit === 'hours') {
    return { primary: fmtNumIN(Math.abs(hours)), label: hours < 0 ? 'HOURS PAST' : 'HOURS LEFT', isPast: hours < 0, days };
  }
  return { primary: fmtNumIN(Math.abs(days)), label: isPast ? 'DAYS PAST' : 'DAYS LEFT', isPast, days };
}

function renderMilestoneBadge(m, stateCls) {
  if (m.completed) {
    return (
      <span className={`sr-vtl-badge ${stateCls}`}>
        <strong className="sr-vtl-badge-num">Done</strong>
        {m.allotted_days !== null && m.allotted_days !== undefined && (
          <span className="sr-vtl-badge-sub">{m.allotted_days}d</span>
        )}
      </span>
    );
  }
  if (m.days_left === null || m.days_left === undefined) {
    return (
      <span className={`sr-vtl-badge ${stateCls}`}>
        <strong className="sr-vtl-badge-num">—</strong>
        <span className="sr-vtl-badge-sub">unset</span>
      </span>
    );
  }
  if (m.days_left < 0) {
    const ov = Math.abs(m.days_left);
    return (
      <span
        className={`sr-vtl-badge ${stateCls}`}
        title={`Overdue by ${ov} ${ov === 1 ? 'day' : 'days'}${m.allotted_days !== null ? ` (${m.allotted_days}d allotted)` : ''}`}
      >
        <strong className="sr-vtl-badge-num">{fmtNumIN(ov)}d</strong>
        <span className="sr-vtl-badge-sub">OVER</span>
      </span>
    );
  }
  return (
    <span
      className={`sr-vtl-badge ${stateCls}`}
      title={`${m.days_left} ${m.days_left === 1 ? 'day' : 'days'} left${m.allotted_days !== null && m.allotted_days !== undefined ? ` of ${m.allotted_days} allotted` : ''}`}
    >
      <strong className="sr-vtl-badge-num">{fmtNumIN(m.days_left)}</strong>
      <span className="sr-vtl-badge-sub">
        {m.allotted_days !== null && m.allotted_days !== undefined
          ? `/ ${m.allotted_days}d`
          : (m.days_left === 1 ? 'day' : 'days')}
      </span>
    </span>
  );
}

function LeftZone({
  examDate,
  targetAttempt,
  icaiSchedule,
  mission,
  personalization,
  settings,
  meta,
  syllabusPct = 0,
  onUpdateMeta,
  onSaveExamConfig,
  onToggleMilestone,
  onEditMilestone,
  onAddMilestone,
  onJumpToDate,
  onOpenSettings,
}) {
  const ca = icaiSchedule?.ca_final || {};
  const examCfg = meta?.exam_config || {};
  const unit = examCfg.unit || 'days';
  const effectiveAttempt = ca.attempt || targetAttempt || '';
  const effectiveGroup = ca.group || personalization?.group || 'both';
  const effectiveDate = ca.exam_date || (ca.status === 'tentative' ? null : examDate);
  const cd = computeCountdown(effectiveDate, ca.start_time_ist || '14:00', unit);
  const rawMilestones = Array.isArray(mission?.milestones) ? mission.milestones : [];
  const pendingSpomList = Array.isArray(personalization?.pending_spom) ? personalization.pending_spom : [];
  const spomDates = icaiSchedule?.spom_dates || {};
  const profileConfigured = Boolean(settings?.profile_configured);

  const [cfgOpen, setCfgOpen] = useState(false);
  const [cfgTitle, setCfgTitle] = useState('');
  const [cfgAttempt, setCfgAttempt] = useState(effectiveAttempt || 'May 2027');
  const [cfgGroup, setCfgGroup] = useState(effectiveGroup);
  const [cfgPrepStart, setCfgPrepStart] = useState(mission?.prep_start_date || '');
  const [cfgUnit, setCfgUnit] = useState(unit);
  const [cfgAutoSync, setCfgAutoSync] = useState(Boolean(examCfg.auto_sync_milestones));
  const [dragId, setDragId] = useState(null);
  const [overId, setOverId] = useState(null);

  const milestones = useMemo(() => {
    const order = Array.isArray(meta?.milestone_order) ? meta.milestone_order : [];
    if (!order.length) return rawMilestones;
    const rank = new Map(order.map((id, i) => [String(id), i]));
    return [...rawMilestones].sort((a, b) => (rank.get(String(a.id)) ?? 999) - (rank.get(String(b.id)) ?? 999));
  }, [rawMilestones, meta?.milestone_order]);

  const heading = examCfg.title || (effectiveAttempt ? `CA FINAL | ${effectiveAttempt.toUpperCase()}` : 'CA FINAL');

  const openCfg = () => {
    setCfgTitle(examCfg.title || (effectiveAttempt ? `CA FINAL | ${effectiveAttempt.toUpperCase()}` : 'CA FINAL | MAY 2027'));
    setCfgAttempt(effectiveAttempt || 'May 2027');
    setCfgGroup(effectiveGroup);
    setCfgPrepStart(mission?.prep_start_date || '');
    setCfgUnit(unit);
    setCfgAutoSync(Boolean(examCfg.auto_sync_milestones));
    setCfgOpen(true);
  };

  const saveCfg = async (e) => {
    e.preventDefault();
    onUpdateMeta?.((cur) => ({
      ...cur,
      exam_config: {
        ...cur.exam_config,
        title: cfgTitle.trim() || `CA FINAL | ${cfgAttempt.toUpperCase()}`,
        unit: cfgUnit,
        auto_sync_milestones: cfgAutoSync,
      },
    }));
    await onSaveExamConfig?.({
      profile_configured: true,
      ca_final_attempt: cfgAttempt,
      ca_final_group: cfgGroup,
      prep_start_date: cfgPrepStart,
    });
    setCfgOpen(false);
  };

  const handleReorderDrop = (targetId) => {
    setOverId(null);
    if (!dragId || dragId === targetId) {
      setDragId(null);
      return;
    }
    const ids = milestones.map((m) => String(m.id));
    const fromIdx = ids.indexOf(String(dragId));
    const toIdx = ids.indexOf(String(targetId));
    if (fromIdx < 0 || toIdx < 0) {
      setDragId(null);
      return;
    }
    const next = [...ids];
    const [moved] = next.splice(fromIdx, 1);
    next.splice(toIdx, 0, moved);
    setDragId(null);
    onUpdateMeta?.((cur) => ({ ...cur, milestone_order: next }));
  };

  const elapsedPct = effectiveDate && mission?.prep_start_date && mission?.elapsed?.configured
    ? Math.max(0, Math.min(100, Math.round(Number(mission.elapsed.elapsed_pct || 0))))
    : null;
  const barPct = examCfg.auto_sync_milestones ? Math.round(syllabusPct || 0) : elapsedPct;

  return (
    <aside className="sr-zone sr-zone-left" aria-label="Exam Countdown and Milestones">
      {!profileConfigured && (
        <button
          type="button"
          className="sr-setup-nudge"
          onClick={openCfg}
        >
          <IconAlert style={{ width: 13, height: 13, flexShrink: 0 }} />
          <span>Configure group &amp; SPOM status</span>
        </button>
      )}

      {/* A. Main Examination Countdown */}
      <div className="sr-left-cd">
        <div className="sr-left-cd-top">
          <span className="sr-label-caps">{heading}</span>
          <button
            type="button"
            className="sr-micro-btn sr-micro-btn--outline"
            onClick={openCfg}
            aria-label="Edit examination config"
            title="Edit examination config"
          >
            <IconEdit style={{ width: 11, height: 11 }} />
            <span>Edit</span>
          </button>
        </div>

        <div className="sr-big-num-row">
          {cd ? (
            <>
              <strong className={`sr-big-num${unit === 'weeks' ? ' sr-big-num--sm' : ''}`}>{cd.primary}</strong>
              <span className="sr-big-unit">{cd.label}</span>
            </>
          ) : (
            <button type="button" className="btn btn-secondary btn-sm" onClick={openCfg} style={{ minHeight: '36px' }}>
              {ca.status === 'tentative' ? 'Awaiting Dates' : 'Set Exam Date'}
            </button>
          )}
        </div>

        <div className="sr-exam-date-block">
          <span className="sr-meta-caps">Examination Date</span>
          <strong className="sr-exam-date-val">
            {effectiveDate ? fmtDateOrdinal(effectiveDate) : (effectiveAttempt ? `${effectiveAttempt} (Tentative)` : 'Not configured')}
          </strong>
          <span className="sr-exam-group-tag">{GROUP_SHORT[effectiveGroup] || 'BOTH GROUPS'}</span>
        </div>

        {/* Hairline elapsed-time or syllabus-synced progress rail */}
        {barPct !== null && (
          <div
            className="sr-elapsed-rail"
            role="progressbar"
            aria-label={examCfg.auto_sync_milestones ? 'Syllabus progress' : 'Elapsed preparation time'}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={barPct}
            title={examCfg.auto_sync_milestones
              ? `Syllabus synced: ${barPct}%`
              : `${barPct}% time elapsed (${fmtDateOrdinal(mission?.prep_start_date)} → ${fmtDateOrdinal(effectiveDate)})`}
          >
            <div className="sr-elapsed-fill" style={{ width: `${barPct}%` }} />
          </div>
        )}

        {/* Active Pending SPOM quick dates */}
        {pendingSpomList.length > 0 && pendingSpomList.some((s) => spomDates[s.code]) && (
          <div className="sr-spom-pills">
            {pendingSpomList.filter((s) => spomDates[s.code]).map((s) => (
              <button
                key={s.code}
                type="button"
                className="sr-spom-chip"
                onClick={() => onOpenSettings('spom')}
              >
                <span>{s.code === 'LAW_SPOM' ? 'SPOM A' : 'SPOM B'}</span>
                <strong>{fmtDateOrdinal(spomDates[s.code])}</strong>
              </button>
            ))}
          </div>
        )}
      </div>

      {/* B. Connected Vertical Milestone Timeline (drag-and-drop reorder + hover jump-to-date) */}
      <div className="sr-left-ms">
        <div className="sr-left-ms-head">
          <span className="sr-label-caps">Milestones</span>
          <div className="sr-ms-head-right">
            <span className="sr-ms-ratio-head">{mission?.completed_count || 0}/{milestones.length || 0}</span>
            {onAddMilestone && (
              <button
                type="button"
                className="sr-micro-btn sr-micro-btn--icon sr-hover-reveal"
                aria-label="Add milestone"
                title="Add milestone"
                onClick={onAddMilestone}
              >
                <IconPlus style={{ width: 12, height: 12 }} />
              </button>
            )}
          </div>
        </div>

        <div className="sr-vtl" role="list" aria-label="Preparation milestone timeline">
          {milestones.map((m) => {
            const stateCls = m.completed ? 'is-completed' : (m.state === 'overdue' ? 'is-overdue' : (m.is_current ? 'is-current' : 'is-upcoming'));
            const isOverdue = !m.completed && m.days_left !== null && m.days_left !== undefined && m.days_left < 0;
            const customColor = COLOR_DOTS[meta?.milestone_colors?.[m.id]] || null;
            return (
              <div
                key={m.id}
                role="listitem"
                draggable
                onDragStart={() => setDragId(m.id)}
                onDragEnd={() => { setDragId(null); setOverId(null); }}
                onDragOver={(e) => { e.preventDefault(); if (overId !== m.id) setOverId(m.id); }}
                onDrop={(e) => { e.preventDefault(); handleReorderDrop(m.id); }}
                className={`sr-vtl-item ${stateCls}${dragId === m.id ? ' is-dragging' : ''}${overId === m.id && dragId !== m.id ? ' is-drop-target' : ''}`}
              >
                <div className="sr-vtl-rail">
                  <button
                    type="button"
                    className={`sr-ms-node ${stateCls}`}
                    style={customColor && !m.completed ? { borderColor: customColor } : undefined}
                    aria-label={m.completed ? `Reopen ${m.title}` : `Complete ${m.title}`}
                    title={m.completed ? 'Mark incomplete' : 'Mark complete'}
                    onClick={() => onToggleMilestone(m.id)}
                  >
                    {m.completed ? (
                      <IconCheck style={{ width: 10, height: 10, strokeWidth: 3 }} />
                    ) : (
                      <span
                        className="sr-ms-dot"
                        style={customColor ? { background: customColor } : undefined}
                        aria-hidden="true"
                      />
                    )}
                  </button>
                </div>

                <div className="sr-vtl-body-wrap">
                  <button
                    type="button"
                    className="sr-vtl-body sr-vtl-body--split"
                    onClick={() => onEditMilestone(m)}
                    title={`Edit ${m.title} (drag to reorder)`}
                  >
                    <span className="sr-vtl-meta-col">
                      <span className="sr-vtl-title">{m.title}</span>
                      <span className="sr-vtl-date">
                        {m.target_date ? fmtDateOrdinal(m.target_date) : 'No target date'}
                        {isOverdue && m.allotted_days !== null && m.allotted_days !== undefined ? ` · ${m.allotted_days}d plan` : ''}
                      </span>
                    </span>
                    {renderMilestoneBadge(m, stateCls)}
                  </button>
                  {m.target_date && onJumpToDate && (
                    <button
                      type="button"
                      className="sr-vtl-jump"
                      aria-label={`Jump to ${fmtDateOrdinal(m.target_date)}`}
                      title="Jump to date on calendar"
                      onClick={(e) => { e.stopPropagation(); onJumpToDate(m.target_date); }}
                    >
                      <IconCalendarJump style={{ width: 12, height: 12 }} />
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>

        <div className="sr-left-prep-start">
          <span>Prep start</span>
          <button type="button" className="sr-link-btn" onClick={openCfg}>
            {mission?.prep_start_date ? fmtDateOrdinal(mission.prep_start_date) : 'Set date'}
          </button>
        </div>
      </div>

      {/* Exam Config Modal (portaled cleanly to document.body) */}
      {cfgOpen && createPortal(
        <div className="sr-modal-backdrop" role="dialog" aria-modal="true" aria-label="Exam configuration" onClick={() => setCfgOpen(false)}>
          <div className="sr-modal card" onClick={(e) => e.stopPropagation()}>
            <div className="sr-modal-head">
              <h4 className="sr-modal-title">Exam Configuration</h4>
              <button type="button" className="sr-micro-btn sr-micro-btn--icon" aria-label="Close" onClick={() => setCfgOpen(false)}>
                <IconClose style={{ width: 16, height: 16 }} />
              </button>
            </div>
            <form className="sr-modal-form" onSubmit={saveCfg}>
              <label className="sr-field">
                <span>Display Title</span>
                <input type="text" className="input" value={cfgTitle} onChange={(e) => setCfgTitle(e.target.value)} maxLength={60} />
              </label>
              <div className="sr-editor-grid">
                <label className="sr-field">
                  <span>Attempt</span>
                  <select className="select" value={cfgAttempt} onChange={(e) => setCfgAttempt(e.target.value)}>
                    {(Array.isArray(icaiSchedule?.attempts) && icaiSchedule.attempts.length
                      ? icaiSchedule.attempts
                      : [{ label: 'May 2027', status: 'official' }, { label: 'Nov 2027', status: 'tentative' }, { label: 'May 2028', status: 'tentative' }, { label: 'Nov 2028', status: 'tentative' }]
                    ).map((a) => (
                      <option key={a.label} value={a.label}>{a.label}{a.status === 'official' ? ' (Official)' : ' (Tentative)'}</option>
                    ))}
                  </select>
                </label>
                <label className="sr-field">
                  <span>Group Mode</span>
                  <select className="select" value={cfgGroup} onChange={(e) => setCfgGroup(e.target.value)}>
                    <option value="group_1">Group I (Papers 1–3)</option>
                    <option value="group_2">Group II (Papers 4–6)</option>
                    <option value="both">Both Groups (I &amp; II)</option>
                  </select>
                </label>
                <label className="sr-field">
                  <span>Prep Start Date</span>
                  <input type="date" className="input" value={cfgPrepStart} onChange={(e) => setCfgPrepStart(e.target.value)} />
                </label>
                <label className="sr-field">
                  <span>Countdown Unit</span>
                  <select className="select" value={cfgUnit} onChange={(e) => setCfgUnit(e.target.value)}>
                    <option value="days">Days</option>
                    <option value="weeks">Weeks + Days</option>
                    <option value="hours">Hours</option>
                  </select>
                </label>
              </div>
              <label className="sr-check-row">
                <input type="checkbox" checked={cfgAutoSync} onChange={(e) => setCfgAutoSync(e.target.checked)} />
                <span>Sync progress bar with syllabus completion %</span>
              </label>
              <div className="sr-modal-foot">
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => setCfgOpen(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary btn-sm">Save</button>
              </div>
            </form>
          </div>
        </div>,
        document.body,
      )}
    </aside>
  );
}

export default memo(LeftZone);
