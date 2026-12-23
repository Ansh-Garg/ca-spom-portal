import React, { memo } from 'react';
import { fmtDateOrdinal, fmtNumIN } from '../utils.js';
import { IconCheck, IconEdit, IconAlert } from '../icons.jsx';

const GROUP_SHORT = {
  both: 'BOTH GROUPS',
  group_1: 'GROUP I',
  group_2: 'GROUP II',
};

function computeDaysLeft(examDateIso, startTimeIst = '14:00') {
  if (!examDateIso) return null;
  const hhmm = /^\d{2}:\d{2}$/.test(startTimeIst || '') ? startTimeIst : '14:00';
  const target = new Date(`${examDateIso}T${hhmm}:00+05:30`);
  if (Number.isNaN(target.getTime())) return null;
  const now = new Date();
  // Pure calendar-day delta in local timezone for consistent day boundaries
  const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const parts = String(examDateIso).slice(0, 10).split('-').map(Number);
  const startTarget = new Date(parts[0], parts[1] - 1, parts[2]).getTime();
  const days = Math.round((startTarget - startToday) / 86400000);
  return { days, isPast: days < 0 };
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
  onToggleMilestone,
  onEditMilestone,
  onOpenSettings,
}) {
  const ca = icaiSchedule?.ca_final || {};
  const effectiveAttempt = ca.attempt || targetAttempt || '';
  const effectiveGroup = ca.group || personalization?.group || 'both';
  const effectiveDate = ca.exam_date || (ca.status === 'tentative' ? null : examDate);
  const dl = computeDaysLeft(effectiveDate, ca.start_time_ist || '14:00');
  const milestones = Array.isArray(mission?.milestones) ? mission.milestones : [];
  const pendingSpomList = Array.isArray(personalization?.pending_spom) ? personalization.pending_spom : [];
  const spomDates = icaiSchedule?.spom_dates || {};
  const profileConfigured = Boolean(settings?.profile_configured);

  const heading = effectiveAttempt
    ? `CA FINAL | ${effectiveAttempt.toUpperCase()}`
    : 'CA FINAL';

  return (
    <aside className="sr-zone sr-zone-left" aria-label="Exam Countdown and Milestones">
      {!profileConfigured && (
        <button
          type="button"
          className="sr-setup-nudge"
          onClick={() => onOpenSettings('profile')}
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
            onClick={() => onOpenSettings('profile')}
            aria-label="Edit examination date"
            title="Edit examination date"
          >
            <IconEdit style={{ width: 11, height: 11 }} />
            <span>Edit</span>
          </button>
        </div>

        <div className="sr-big-num-row">
          {dl ? (
            <>
              <strong className="sr-big-num">{fmtNumIN(Math.abs(dl.days))}</strong>
              <span className="sr-big-unit">{dl.isPast ? 'DAYS PAST' : 'DAYS LEFT'}</span>
            </>
          ) : (
            <>
              <strong className="sr-big-num sr-big-num--muted">—</strong>
              <span className="sr-big-unit">{ca.status === 'tentative' ? 'AWAITING DATES' : 'SET ATTEMPT'}</span>
            </>
          )}
        </div>

        <div className="sr-exam-date-block">
          <span className="sr-meta-caps">Examination Date</span>
          <strong className="sr-exam-date-val">
            {effectiveDate ? fmtDateOrdinal(effectiveDate) : (effectiveAttempt ? `${effectiveAttempt} (Tentative)` : 'Not configured')}
          </strong>
          <span className="sr-exam-group-tag">{GROUP_SHORT[effectiveGroup] || 'BOTH GROUPS'}</span>
        </div>

        {/* Hairline elapsed preparation time bar (time-based only, zero explanatory clutter) */}
        {effectiveDate && mission?.prep_start_date && mission?.elapsed?.configured && (() => {
          const pct = Math.max(0, Math.min(100, Math.round(Number(mission.elapsed.elapsed_pct || 0))));
          return (
            <div
              className="sr-elapsed-rail"
              role="progressbar"
              aria-label="Elapsed preparation time"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={pct}
              title={`${pct}% elapsed (${fmtDateOrdinal(mission.prep_start_date)} → ${fmtDateOrdinal(effectiveDate)})`}
            >
              <div className="sr-elapsed-fill" style={{ width: `${pct}%` }} />
            </div>
          );
        })()}

        {/* Active Pending SPOM quick dates (hidden completely when all SPOM cleared/exempt) */}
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

      {/* B. Connected Vertical Milestone Timeline */}
      <div className="sr-left-ms">
        <div className="sr-left-ms-head">
          <span className="sr-label-caps">Milestones</span>
          <span className="sr-ms-ratio-head">{mission?.completed_count || 0}/{milestones.length || 4}</span>
        </div>

        <div className="sr-vtl" role="list" aria-label="Preparation milestone timeline">
          {milestones.map((m) => {
            const stateCls = m.completed ? 'is-completed' : (m.state === 'overdue' ? 'is-overdue' : (m.is_current ? 'is-current' : 'is-upcoming'));
            const isOverdue = !m.completed && m.days_left !== null && m.days_left !== undefined && m.days_left < 0;
            return (
              <div key={m.id} className={`sr-vtl-item ${stateCls}`} role="listitem">
                <div className="sr-vtl-rail">
                  <button
                    type="button"
                    className={`sr-ms-node ${stateCls}`}
                    aria-label={m.completed ? `Reopen ${m.title}` : `Complete ${m.title}`}
                    title={m.completed ? 'Mark incomplete' : 'Mark complete'}
                    onClick={() => onToggleMilestone(m.id)}
                  >
                    {m.completed ? (
                      <IconCheck style={{ width: 10, height: 10, strokeWidth: 3 }} />
                    ) : (
                      <span className="sr-ms-dot" aria-hidden="true" />
                    )}
                  </button>
                </div>

                <button
                  type="button"
                  className="sr-vtl-body sr-vtl-body--split"
                  onClick={() => onEditMilestone(m)}
                  title={`Edit ${m.title}`}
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
              </div>
            );
          })}
        </div>

        <div className="sr-left-prep-start">
          <span>Prep start</span>
          <button type="button" className="sr-link-btn" onClick={() => onOpenSettings('prep')}>
            {mission?.prep_start_date ? fmtDateOrdinal(mission.prep_start_date) : 'Set date'}
          </button>
        </div>
      </div>
    </aside>
  );
}

export default memo(LeftZone);
