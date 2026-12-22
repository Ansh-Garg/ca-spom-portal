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

function formatMilestoneDays(m) {
  if (m.completed) {
    return m.allotted_days !== null && m.allotted_days !== undefined
      ? `Completed · ${m.allotted_days}d`
      : 'Completed';
  }
  if (m.days_left === null || m.days_left === undefined) return 'Date unset';
  if (m.days_left < 0) {
    const ov = Math.abs(m.days_left);
    return `Overdue by ${ov} ${ov === 1 ? 'day' : 'days'}`;
  }
  if (m.allotted_days !== null && m.allotted_days !== undefined) {
    return `${m.days_left} / ${m.allotted_days} days`;
  }
  return `${m.days_left} ${m.days_left === 1 ? 'day' : 'days'} left`;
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
            const ratioText = formatMilestoneDays(m);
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
                  className="sr-vtl-body"
                  onClick={() => onEditMilestone(m)}
                  title={`Edit ${m.title}`}
                >
                  <div className="sr-vtl-title-row">
                    <span className="sr-vtl-title">{m.title}</span>
                  </div>
                  <div className="sr-vtl-date">
                    {m.target_date ? fmtDateOrdinal(m.target_date) : 'No target date'}
                  </div>
                  <div className={`sr-vtl-days ${stateCls}`}>
                    <span>{ratioText}</span>
                    {m.days_left < 0 && !m.completed && m.allotted_days !== null && (
                      <span className="sr-vtl-allot"> ({m.allotted_days}d allotted)</span>
                    )}
                  </div>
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
