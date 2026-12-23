import React, { useState, useRef } from 'react';
import { fmtDateOrdinal } from '../utils.js';
import { playChime, playStartBeep, unlockAudio } from '../audio.js';
import {
  DEFAULT_META,
  exportSessionsCSV,
  exportSessionsMarkdown,
  exportWorkspaceJSON,
  loadProfiles,
  parseImportedJSON,
  saveProfiles,
} from '../storage.js';
import RemindersPanel from './RemindersPanel.jsx';
import { IconDownload, IconLogOut, IconMoon, IconPlus, IconReset, IconSun, IconUpload, IconVolume } from '../icons.jsx';

const FALLBACK_ATTEMPTS = [
  { label: 'May 2027', status: 'official' },
  { label: 'Nov 2027', status: 'tentative' },
  { label: 'May 2028', status: 'tentative' },
  { label: 'Nov 2028', status: 'tentative' },
];

export default function SettingsDrawer({
  icaiSchedule,
  mission,
  personalization,
  settings,
  snapshot,
  meta,
  reminders = [],
  onUpdateMeta,
  onSaveSettings,
  onResetMilestones,
  onSaveReminder,
  onToggleReminder,
  onDeleteReminder,
  onNotify,
}) {
  const ca = icaiSchedule?.ca_final || {};
  const attempts = Array.isArray(icaiSchedule?.attempts) && icaiSchedule.attempts.length ? icaiSchedule.attempts : FALLBACK_ATTEMPTS;
  const spomDatesInit = icaiSchedule?.spom_dates || {};
  const st = settings || {};
  const durs = st.pomo_durations || { focus: 25, short_break: 5, long_break: 15 };
  const spomStatusInit = st.spom_status || { LAW_SPOM: 'pending', SCPM_SPOM: 'pending' };

  const [attempt, setAttempt] = useState(ca.attempt || 'May 2027');
  const [group, setGroup] = useState(ca.group || 'both');
  const [prepStart, setPrepStart] = useState(mission?.prep_start_date || '');
  const [spomStatus, setSpomStatus] = useState({ ...spomStatusInit });
  const [spomDates, setSpomDates] = useState({
    LAW_SPOM: spomDatesInit.LAW_SPOM || '',
    SCPM_SPOM: spomDatesInit.SCPM_SPOM || '',
  });
  const [focusMin, setFocusMin] = useState(durs.focus || 25);
  const [shortMin, setShortMin] = useState(durs.short_break || 5);
  const [longMin, setLongMin] = useState(durs.long_break || 15);
  const [startBeep, setStartBeep] = useState(st.start_beep_enabled !== false);
  const [completeChime, setCompleteChime] = useState(st.complete_chime_enabled !== false);
  const [clockFormat, setClockFormat] = useState(st.clock_format || '12h');
  const [calView, setCalView] = useState(st.calendar_view || 'month');
  const [defaultLanding, setDefaultLanding] = useState(st.default_landing || 'home');
  const [saving, setSaving] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  const [confirmMetaReset, setConfirmMetaReset] = useState(false);
  const [profiles, setProfiles] = useState(() => loadProfiles());
  const [newProfileName, setNewProfileName] = useState('');
  const [themeVal, setThemeVal] = useState(() => document.documentElement.getAttribute('data-theme') || 'light');
  const importRef = useRef(null);

  const toggleTheme = (next) => {
    setThemeVal(next);
    document.documentElement.setAttribute('data-theme', next);
    try { localStorage.setItem('spom_theme', next); } catch (e) {}
    if (window.app?.showToast) window.app.showToast(`Theme: ${next === 'dark' ? 'Warm Charcoal' : 'Warm Editorial'}`, 'info');
  };

  const handleImportJson = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const txt = await file.text();
      const imported = parseImportedJSON(txt);
      onUpdateMeta?.(() => imported.meta);
      onNotify?.('Backup imported cleanly', 'success');
    } catch (err) {
      onNotify?.(err.message || 'Invalid backup JSON', 'error');
    } finally {
      e.target.value = '';
    }
  };

  const addProfile = (e) => {
    e.preventDefault();
    const name = newProfileName.trim();
    if (!name) return;
    const item = { id: `prof_${Date.now()}`, name, attempt, group };
    const next = [...profiles, item];
    setProfiles(next);
    saveProfiles(next);
    onUpdateMeta?.((cur) => ({ ...cur, active_profile_id: item.id, exam_config: { ...cur.exam_config, title: name.toUpperCase() } }));
    setNewProfileName('');
    onNotify?.(`Switched profile: ${name}`, 'success');
  };

  const switchProfile = (p) => {
    onUpdateMeta?.((cur) => ({ ...cur, active_profile_id: p.id, exam_config: { ...cur.exam_config, title: p.name.toUpperCase() } }));
    setAttempt(p.attempt || 'May 2027');
    setGroup(p.group || 'both');
    onSaveSettings({ ca_final_attempt: p.attempt || 'May 2027', ca_final_group: p.group || 'both' });
  };

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      await onSaveSettings({
        profile_configured: true,
        ca_final_attempt: attempt,
        ca_final_group: group,
        prep_start_date: prepStart,
        spom_status: spomStatus,
        spom_dates: spomDates,
        pomo_durations: {
          focus: Number(focusMin) || 25,
          short_break: Number(shortMin) || 5,
          long_break: Number(longMin) || 15,
        },
        start_beep_enabled: startBeep,
        complete_chime_enabled: completeChime,
        clock_format: clockFormat,
        calendar_view: calView,
        default_landing: defaultLanding,
      });
    } finally {
      setSaving(false);
    }
  };

  const isAdmin = ['owner', 'admin'].includes((window.app?.userProfile?.role || '').toLowerCase());

  return (
    <div className="sr-stack">
      <form className="sr-stack" onSubmit={handleSave}>
        {/* Examination Profile */}
        <div className="card sr-panel">
          <h4 className="sr-panel-title">Examination Profile</h4>
          <div className="sr-editor-grid">
            <label className="sr-field">
              <span>CA Final Attempt</span>
              <select className="select" value={attempt} onChange={(e) => setAttempt(e.target.value)}>
                {attempts.map((a) => (
                  <option key={a.label} value={a.label}>
                    {a.label}{a.status === 'official' ? ' (Official)' : ' (Tentative)'}
                  </option>
                ))}
              </select>
            </label>
            <label className="sr-field">
              <span>CA Final Group</span>
              <select className="select" value={group} onChange={(e) => setGroup(e.target.value)}>
                <option value="group_1">Group I (Papers 1–3)</option>
                <option value="group_2">Group II (Papers 4–6)</option>
                <option value="both">Both Groups (I &amp; II)</option>
              </select>
            </label>
            <label className="sr-field sr-field--wide">
              <span>Preparation Start Date ({prepStart ? fmtDateOrdinal(prepStart) : 'Not set'})</span>
              <input type="date" className="input" value={prepStart} onChange={(e) => setPrepStart(e.target.value)} />
            </label>
          </div>
          <div className="sr-reset-row">
            <span className="sr-muted" style={{ fontSize: 12 }}>
              {ca.exam_date ? `Exam: ${fmtDateOrdinal(ca.exam_date)}` : 'Official dates awaited'}
            </span>
            {confirmReset ? (
              <span className="sr-form-btns">
                <button type="button" className="btn btn-danger btn-sm" onClick={async () => { await onResetMilestones(); setConfirmReset(false); }}>
                  Confirm Reset
                </button>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => setConfirmReset(false)}>Cancel</button>
              </span>
            ) : (
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setConfirmReset(true)}>
                <IconReset style={{ width: 13, height: 13 }} />
                Reset Milestones
              </button>
            )}
          </div>
        </div>

        {/* SPOM Status */}
        <div className="card sr-panel">
          <h4 className="sr-panel-title">SPOM Status</h4>
          <div className="sr-stack" style={{ gap: 10 }}>
            {[
              { code: 'LAW_SPOM', label: 'SPOM Set A · Corporate & Economic Laws' },
              { code: 'SCPM_SPOM', label: 'SPOM Set B · SCPM' },
            ].map((m) => (
              <div key={m.code} className="sr-spom-set-row">
                <label className="sr-field">
                  <span>{m.label}</span>
                  <select
                    className="select"
                    value={spomStatus[m.code] || 'pending'}
                    onChange={(e) => setSpomStatus((prev) => ({ ...prev, [m.code]: e.target.value }))}
                  >
                    <option value="pending">Pending</option>
                    <option value="cleared">Cleared</option>
                    <option value="exempt">Exempt</option>
                  </select>
                </label>
                {spomStatus[m.code] === 'pending' && (
                  <label className="sr-field">
                    <span>Booked Date ({spomDates[m.code] ? fmtDateOrdinal(spomDates[m.code]) : 'Unbooked'})</span>
                    <input
                      type="date"
                      className="input"
                      value={spomDates[m.code] || ''}
                      onChange={(e) => setSpomDates((prev) => ({ ...prev, [m.code]: e.target.value }))}
                    />
                  </label>
                )}
              </div>
            ))}
          </div>
        </div>

        {/* Pomodoro & Sound */}
        <div className="card sr-panel">
          <h4 className="sr-panel-title">Pomodoro &amp; Audio</h4>
          <div className="sr-editor-grid" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
            <label className="sr-field">
              <span>Focus (m)</span>
              <input type="number" className="input" min={1} max={180} value={focusMin} onChange={(e) => setFocusMin(e.target.value)} />
            </label>
            <label className="sr-field">
              <span>Short (m)</span>
              <input type="number" className="input" min={1} max={60} value={shortMin} onChange={(e) => setShortMin(e.target.value)} />
            </label>
            <label className="sr-field">
              <span>Long (m)</span>
              <input type="number" className="input" min={1} max={60} value={longMin} onChange={(e) => setLongMin(e.target.value)} />
            </label>
          </div>
          <div className="sr-sound-row">
            <label className="sr-check-row">
              <input type="checkbox" checked={startBeep} onChange={(e) => setStartBeep(e.target.checked)} />
              <span>Start-session beep</span>
            </label>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => { unlockAudio(); playStartBeep(); }}>
              <IconVolume style={{ width: 13, height: 13 }} />
              Test
            </button>
          </div>
          <div className="sr-sound-row">
            <label className="sr-check-row">
              <input type="checkbox" checked={completeChime} onChange={(e) => setCompleteChime(e.target.checked)} />
              <span>Session-complete chime</span>
            </label>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => { unlockAudio(); playChime('timer'); }}>
              <IconVolume style={{ width: 13, height: 13 }} />
              Test
            </button>
          </div>
        </div>

        {/* Display & Calendar */}
        <div className="card sr-panel">
          <h4 className="sr-panel-title">Clock &amp; Calendar</h4>
          <div className="sr-editor-grid">
            <label className="sr-field">
              <span>Clock Format</span>
              <select className="select" value={clockFormat} onChange={(e) => setClockFormat(e.target.value)}>
                <option value="12h">12-hour (AM / PM)</option>
                <option value="24h">24-hour</option>
              </select>
            </label>
            <label className="sr-field">
              <span>Default Calendar View</span>
              <select className="select" value={calView} onChange={(e) => setCalView(e.target.value)}>
                <option value="month">Month</option>
                <option value="week">Week</option>
                <option value="day">Day</option>
                <option value="agenda">Agenda</option>
              </select>
            </label>
            <label className="sr-field sr-field--wide">
              <span>Default Landing Page</span>
              <select className="select" value={defaultLanding} onChange={(e) => setDefaultLanding(e.target.value)}>
                <option value="home">Dashboard (Default)</option>
                <option value="study-room">Study Room</option>
              </select>
            </label>
          </div>
          <button type="submit" className="btn btn-primary btn-sm" disabled={saving} style={{ alignSelf: 'flex-start' }}>
            {saving ? 'Saving...' : 'Save Settings'}
          </button>
        </div>
      </form>

      {/* Appearance & Backup / Sync */}
      <div className="card sr-panel">
        <div className="sr-panel-head">
          <h4 className="sr-panel-title">Appearance &amp; Backup</h4>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => toggleTheme(themeVal === 'dark' ? 'light' : 'dark')}
          >
            {themeVal === 'dark' ? <IconSun style={{ width: 13, height: 13 }} /> : <IconMoon style={{ width: 13, height: 13 }} />}
            {themeVal === 'dark' ? 'Warm Light' : 'Warm Dark'}
          </button>
        </div>

        <div className="sr-form-btns">
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => { exportWorkspaceJSON(snapshot, meta); onNotify?.('JSON backup exported', 'success'); }}>
            <IconDownload style={{ width: 13, height: 13 }} />
            Export JSON
          </button>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => importRef.current?.click()}>
            <IconUpload style={{ width: 13, height: 13 }} />
            Import JSON
          </button>
          <input ref={importRef} type="file" accept="application/json,.json" style={{ display: 'none' }} onChange={handleImportJson} />
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => exportSessionsCSV(snapshot?.sessions || [])}>CSV Sessions</button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => exportSessionsMarkdown(snapshot?.sessions || [], snapshot?.targets || [])}>Markdown</button>
          {confirmMetaReset ? (
            <button type="button" className="btn btn-danger btn-sm" onClick={() => { onUpdateMeta?.(() => DEFAULT_META()); setConfirmMetaReset(false); onNotify?.('Local metadata reset', 'info'); }}>
              Confirm Reset
            </button>
          ) : (
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setConfirmMetaReset(true)}>Reset Local Data</button>
          )}
        </div>
      </div>

      {/* Multi-Profile / Exam-Cycle Switcher */}
      <div className="card sr-panel">
        <h4 className="sr-panel-title">Exam Profiles</h4>
        <div className="sr-list">
          {profiles.map((p) => {
            const active = (meta?.active_profile_id || 'ca_final_may_2027') === p.id;
            return (
              <div key={p.id} className={`sr-item sr-item--compact${active ? ' is-done' : ''}`}>
                <div className="sr-item-body">
                  <div className="sr-item-title">{p.name}</div>
                  <div className="sr-item-meta"><span>{p.attempt}</span><span>{p.group}</span></div>
                </div>
                <button type="button" className={`btn btn-sm ${active ? 'btn-secondary' : 'btn-ghost'}`} onClick={() => switchProfile(p)}>
                  {active ? 'Active' : 'Switch'}
                </button>
              </div>
            );
          })}
        </div>
        <form className="sr-add-row" onSubmit={addProfile} style={{ marginTop: 8 }}>
          <input type="text" className="input" placeholder="New exam cycle label..." value={newProfileName} onChange={(e) => setNewProfileName(e.target.value)} />
          <button type="submit" className="btn btn-secondary btn-sm">
            <IconPlus style={{ width: 13, height: 13 }} />
            Add
          </button>
        </form>
      </div>

      {/* Study Alarms */}
      <RemindersPanel
        reminders={reminders}
        personalization={personalization}
        onSaveReminder={onSaveReminder}
        onToggleReminder={onToggleReminder}
        onDeleteReminder={onDeleteReminder}
      />

      {/* Portal Navigation & Account */}
      <div className="card sr-panel">
        <h4 className="sr-panel-title">Portal &amp; Account</h4>
        <div className="sr-form-btns">
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => window.app?.showTab?.('home')}>Dashboard</button>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => window.app?.showTab?.('practice')}>Practice</button>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => window.app?.showTab?.('mocks')}>Mocks</button>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => window.app?.showTab?.('mistakes')}>Mistakes</button>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => window.app?.showTab?.('progress')}>Progress</button>
          {isAdmin && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => { window.location.href = '/admin'; }}>Admin</button>
          )}
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => window.app?.logout?.()}>
            <IconLogOut style={{ width: 13, height: 13 }} />
            Sign Out
          </button>
        </div>
      </div>
    </div>
  );
}
