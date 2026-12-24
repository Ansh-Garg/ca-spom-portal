/* PrepLedger Modular Enhancements (Sections B - K) */
(function () {
  const fmtIN = (n) => {
    try { return Number(n).toLocaleString('en-IN'); } catch (e) { return String(n); }
  };

  // Global overlay stack & Back-button / Esc / Focus-trap manager (Section K3)
  const OverlayMgr = {
    stack: [],
    lastFocused: null,
    open(el, onClose) {
      if (!el) return;
      this.lastFocused = document.activeElement;
      if (!this.stack.includes(el)) this.stack.push(el);
      el._onCloseCb = onClose;
      el.classList.add('active', 'open');
      document.body.classList.add('modal-open');
      try { history.pushState({ plOverlay: true }, ''); } catch (e) {}
      const focusable = el.querySelector('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])');
      if (focusable) setTimeout(() => { try { focusable.focus({ preventScroll: true }); } catch (e) { focusable.focus(); } }, 30);
    },
    closeTop() {
      const el = this.stack.pop();
      if (!el) return false;
      el.classList.remove('active', 'open');
      if (typeof el._onCloseCb === 'function') el._onCloseCb();
      if (this.stack.length === 0) {
        document.body.classList.remove('modal-open');
        if (this.lastFocused && typeof this.lastFocused.focus === 'function') {
          try { this.lastFocused.focus(); } catch (e) {}
        }
      }
      return true;
    }
  };
  window.plOverlayMgr = OverlayMgr;

  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && OverlayMgr.stack.length > 0) {
      e.preventDefault();
      OverlayMgr.closeTop();
    } else if (e.key === '?' && !['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName)) {
      if (window.app && window.app.isAuthenticated) {
        window.plFeatures.openShortcutsModal();
      }
    }
  });

  window.addEventListener('popstate', () => {
    if (OverlayMgr.stack.length > 0) {
      OverlayMgr.closeTop();
    }
  });

  // VisualViewport handler for mobile on-screen keyboard (Section K4)
  if (window.visualViewport) {
    window.visualViewport.addEventListener('resize', () => {
      const vv = window.visualViewport;
      const kbHeight = Math.max(0, window.innerHeight - vv.height);
      document.documentElement.style.setProperty('--kb-offset', `${kbHeight}px`);
    });
  }

  // Register PWA Service Worker (static assets only)
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
      navigator.serviceWorker.register('/sw.js').catch(() => {});
    });
  }

  // Touch-friendly tooltip popovers (@media (hover: none))
  document.addEventListener('click', (e) => {
    const trigger = e.target.closest('[data-pl-tooltip]');
    document.querySelectorAll('.ui-tooltip-pop.open').forEach((p) => p.remove());
    if (!trigger) return;
    e.stopPropagation();
    const pop = document.createElement('div');
    pop.className = 'ui-tooltip-pop open';
    pop.textContent = trigger.getAttribute('data-pl-tooltip');
    document.body.appendChild(pop);
    const rect = trigger.getBoundingClientRect();
    const top = Math.min(window.innerHeight - pop.offsetHeight - 12, rect.bottom + 8);
    const left = Math.max(12, Math.min(window.innerWidth - pop.offsetWidth - 12, rect.left));
    pop.style.top = `${Math.max(12, top)}px`;
    pop.style.left = `${left}px`;
  });

  const plFeatures = {
    prefs: { theme: 'system', density: 'comfortable', font_size: 'md', daily_goal: 20, preferred_set: 'A', exam_date: '', prefs: {} },
    _lastUndoMistakes: null,

    async initAfterAuth() {
      if (!window.app || !window.app.isAuthenticated) return;
      // Efficiency: skip heavy dashboard queries when landing directly on Study Room
      if (!document.body.classList.contains('sr-workspace-active')) {
        await this.loadDashboardSummary();
      } else if (this.prefs) {
        this.applyPreferences(this.prefs);
      }

      // Track guest session count for Google link nudge (7-day dismissal, never during practice/mock)
      const p = window.app.userProfile || {};
      if (p.auth_type === 'guest' && window.app.authConfig?.google_enabled) {
        const cnt = Number(localStorage.getItem('pl_guest_sessions') || '0') + 1;
        localStorage.setItem('pl_guest_sessions', String(cnt));
        const until = Number(localStorage.getItem('pl_google_nudge_dismissed_until') || '0');
        if (cnt >= 3 && Date.now() > until) {
          this.showGoogleNudgeBanner();
        }
      }
      this.renderAdminNavIfAllowed();
      this.setupMockTabSwitchGuard();
    },

    can(featureKey) {
      const ents = window.app?.entitlements || {};
      if (!ents || Object.keys(ents).length === 0) return true;
      return Boolean(ents[featureKey] && ents[featureKey].enabled);
    },

    applyPreferences(p) {
      const theme = p.theme || 'system';
      try { localStorage.setItem('spom_theme', theme); } catch (e) {}
      const resolved = theme === 'system'
        ? ((window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) ? 'dark' : 'light')
        : theme;
      document.documentElement.setAttribute('data-theme', resolved);
      if (window.app && typeof window.app._syncThemeIcon === 'function') {
        window.app._syncThemeIcon(resolved);
      }
      if (window.app && typeof window.app.renderAuthGoogleButton === 'function') {
        window.app.renderAuthGoogleButton();
        window.app.renderGoogleSignInButton();
      }
      const sub = p.prefs || {};
      document.body.setAttribute('data-density', sub.density || 'comfortable');
      document.body.setAttribute('data-font', sub.font_size || 'md');
    },

    renderAdminNavIfAllowed() {
      const isAdmin = ['owner', 'admin'].includes((window.app?.userProfile?.role || '').toLowerCase());
      const btn = document.getElementById('nav-admin-btn');
      if (btn) btn.style.display = isAdmin ? 'inline-flex' : 'none';
      const studioBtn = document.getElementById('nav-studio');
      if (studioBtn) studioBtn.style.display = isAdmin ? 'inline-flex' : 'none';
    },

    showGoogleNudgeBanner() {
      if (window.app?.practiceState?.active || window.app?.mockExam?.active) return;
      const el = document.getElementById('google-nudge-banner');
      if (el) el.style.display = 'flex';
    },

    handleMobilePracticePrimary() {
      if (!window.app) return;
      const ps = window.app.practiceState || {};
      if (!ps.isAnswerChecked) {
        window.app.checkPracticeAnswer();
      } else {
        window.app.nextPracticeQuestion();
      }
      this.syncMobilePracticeButton();
    },

    syncMobilePracticeButton() {
      const btn = document.getElementById('btn-practice-primary-mobile');
      if (!btn || !window.app) return;
      const ps = window.app.practiceState || {};
      const qs = ps.questions || [];
      const isLast = ps.currentIndex >= qs.length - 1;
      if (!ps.isAnswerChecked) {
        btn.textContent = 'Check Answer';
        btn.disabled = !ps.selectedOption;
      } else {
        btn.textContent = isLast ? 'Finish' : 'Next →';
        btn.disabled = false;
      }
    },

    // D. Dashboard Summary (Single /api/v1/dashboard endpoint)
    async loadDashboardSummary() {
      const host = document.getElementById('pl-dashboard-enhanced');
      if (!host || !window.app?.isAuthenticated) return;
      if (!host.children.length) {
        host.innerHTML = `<div class="pl-dash-grid">${'<div class="ui-card"><div class="ui-skeleton" style="height:90px"></div></div>'.repeat(4)}</div>`;
      }
      try {
        const sid = window.plSubjectCtx ? window.plSubjectCtx.getSubjectId() : (window.app.currentSet === 'B' ? 2 : 1);
        const subjName = window.plSubjectCtx ? window.plSubjectCtx.getSubject().name : `Set ${window.app.currentSet || 'A'}`;
        const set = window.app.currentSet || 'A';
        const res = await window.app.apiFetch(`/api/v1/dashboard?subject_id=${encodeURIComponent(sid)}`);
        const d = await res.json();
        if (!d.success || !d.data) return;
        const s = d.data;
        const tp = s.today_plan || null;
        if (s.preferences) {
          this.prefs = s.preferences;
          this.applyPreferences(s.preferences);
          if (!s.preferences.onboarding_done && !this._onboardingShown && !document.body.classList.contains('sr-workspace-active')) {
            this._onboardingShown = true;
            this.openOnboardingWizard();
          }
        }
        if (s.counts && document.getElementById('stat-total-q')) {
          document.getElementById('stat-total-q').textContent = s.counts.total_mcqs;
        }
        const sp = s.study_plan || {};
        const rd = s.readiness_estimate || {};
        const ch = s.cohorts || {};
        let countdownText = 'Set exam date in Settings';
        if (sp.days_left !== null && sp.days_left !== undefined) {
          countdownText = sp.days_left < 0
            ? 'Exam passed / set next attempt'
            : `${fmtIN(sp.days_left)} days left · ${fmtIN(sp.recommended_daily)} Qs/day`;
        }
        const goalPct = Math.min(100, Math.round(((s.today_count || 0) / Math.max(1, s.daily_goal || 20)) * 100));

        // Build clock-aware heatmap / countdown / onboarding card from server heatmap_view
        const hv = s.heatmap_view || { mode: 'onboarding', window_days: 0, label: 'Set your exam date to track consistency', show_heatmap: false };
        let heatmapCardHtml = '';
        if (hv.mode === 'countdown') {
          heatmapCardHtml = `
            <div class="ui-card" id="pl-heatmap-card" data-heatmap-mode="countdown">
              <div style="font-size:12px;color:var(--ds-text-muted)">Exam Countdown · ${subjName}</div>
              <div style="font-size:24px;font-weight:800;margin:6px 0">${fmtIN(sp.days_left)} days left</div>
              <p style="font-size:13px;color:var(--ds-text-muted);margin:0 0 10px">Final stretch — focus on full mocks and due reviews.</p>
              <button type="button" class="ui-btn ui-btn--primary" onclick="plFeatures.openMockPreTest('${set}', 'full_mock_50')">Start Mock</button>
            </div>`;
        } else if (hv.mode === 'passed') {
          heatmapCardHtml = `
            <div class="ui-card" id="pl-heatmap-card" data-heatmap-mode="passed">
              <div style="font-size:12px;color:var(--ds-text-muted)">Study Consistency</div>
              <div style="font-size:16px;font-weight:700;margin:6px 0">${hv.label}</div>
              <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.openSettingsPage('prefs')">Update Exam Date</button>
            </div>`;
        } else if (!hv.show_heatmap) {
          heatmapCardHtml = `
            <div class="ui-card" id="pl-heatmap-card" data-heatmap-mode="onboarding">
              <div style="font-size:12px;color:var(--ds-text-muted)">Study Consistency</div>
              <div style="font-size:15px;font-weight:600;margin:6px 0">${hv.label}</div>
              <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.openSettingsPage('prefs')">Set Exam Date</button>
            </div>`;
        } else {
          const wDays = Math.max(1, Math.min(90, Number(hv.window_days || 90)));
          const heatCells = [];
          const today = new Date();
          for (let i = wDays - 1; i >= 0; i--) {
            const dt = new Date(today.getTime() - i * 86400000).toISOString().slice(0, 10);
            const cnt = s.heatmap?.[dt] || 0;
            const lvl = cnt === 0 ? 0 : cnt < 5 ? 1 : cnt < 15 ? 2 : 3;
            heatCells.push(`<div class="pl-heat-cell" data-lvl="${lvl}" title="${dt}: ${cnt} Qs"></div>`);
          }
          heatmapCardHtml = `
            <div class="ui-card" id="pl-heatmap-card" data-heatmap-mode="${hv.mode}">
              <div style="font-size:12px;color:var(--ds-text-muted);margin-bottom:6px">Study Consistency · ${hv.label}</div>
              <div class="pl-heatmap">${heatCells.join('')}</div>
            </div>`;
        }

        const weakHtml = (s.weak_chapters || []).length
          ? s.weak_chapters.slice(0, 3).map(w => `
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:6px 0;border-bottom:1px solid var(--ds-border)">
                <span style="font-size:13px">${w.name} (${w.accuracy}%)</span>
                <button type="button" class="ui-btn ui-btn--secondary" style="min-height:44px;padding:0 12px" onclick="app.showTab('practice'); app.startPracticeSession('chapter', 10, '${w.code}')">Drill these 10</button>
              </div>`).join('')
          : '<div class="empty-state" style="padding:12px">No weak chapters yet — keep practicing!</div>';

        const resumeHtml = s.resume_practice
          ? `<button type="button" class="ui-btn ui-btn--primary" onclick="plFeatures.resumePracticeSession()">Resume Practice (Q${(s.resume_practice.current_index||0)+1})</button>`
          : s.resume_mock
            ? `<button type="button" class="ui-btn ui-btn--primary" onclick="plFeatures.resumeMockSession()">Resume Active Mock</button>`
            : `<button type="button" class="ui-btn ui-btn--primary" onclick="app.showTab('practice'); app.startPracticeSession('mixed', 10)">Quick 10Q Drill</button>`;

        const showAch = (s.preferences?.prefs?.achievements !== false);
        const achHtml = showAch ? `
          <div class="ui-card">
            <h4 style="margin:0 0 8px">Achievements</h4>
            <div style="display:flex;gap:8px;flex-wrap:wrap">
              ${(s.achievements || []).map(a => `<span class="ui-badge ${a.unlocked ? 'ui-badge--success' : ''}" title="${a.desc}">${a.unlocked ? '✓' : '○'} ${a.title}</span>`).join('')}
            </div>
          </div>` : '';

        const todayHtml = tp ? `
          <div class="ui-card pl-today-card" style="margin-bottom:16px">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px">
              <div>
                <div class="pl-kicker">Today's Focus &middot; ${subjName} <span data-pl-tooltip="Built from your due spaced-repetition items, Mistakes Book, and highest-weight unseen chapters." style="cursor:help">ⓘ</span></div>
                <div style="font-size:20px;font-weight:800;letter-spacing:-0.01em;margin-top:2px;font-variant-numeric:tabular-nums">${fmtIN(tp.done_today)} / ${fmtIN(tp.daily_target)} questions completed</div>
              </div>
              <button type="button" class="ui-btn ui-btn--primary" onclick="plFeatures.startTodaySession()">Start Today's Session &rarr;</button>
            </div>
            ${(tp.blocks || []).length ? `<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:12px">${tp.blocks.map(b => `<span class="ui-badge">${b.label}: ${fmtIN(b.count)} (~${fmtIN(b.est_minutes)}m)</span>`).join('')}</div>` : ''}
            ${tp.diagnosis && tp.diagnosis.sample_size > 0 ? `<div style="margin-top:10px;font-size:13px;color:var(--ds-text-muted);line-height:1.5"><strong>Diagnosis:</strong> ${tp.diagnosis.label} — ${tp.diagnosis.evidence} <em>${tp.diagnosis.action}</em></div>` : ''}
            ${(tp.needle_movers || []).length ? `<div style="margin-top:10px;font-size:13px;display:flex;gap:6px;flex-wrap:wrap;align-items:center"><strong>High-yield next:</strong> ${tp.needle_movers.map(m => `<span class="ui-badge">${m.chapter} (+~${m.expected_marks_gain}m / ${m.est_hours}h)</span>`).join('')}</div>` : ''}
            ${tp.exam_day_mode && tp.exam_day_plan ? `<div style="margin-top:10px;padding:10px 12px;border-radius:var(--rad-md);background:var(--ds-warning-bg);font-size:13px"><strong>Exam-Day Mode (${fmtIN(tp.exam_day_plan.days_left ?? 0)}d left):</strong> ${tp.exam_day_plan.focus}</div>` : ''}
          </div>` : '';

        const subjObj = window.plSubjectCtx ? window.plSubjectCtx.getSubject() : { id: 1, name: subjName, paper_number: 101 };
        if (window.plReact && window.plReact.renderDashboard) {
          window.plReact.renderDashboard(host, s, subjObj);
          const legacyToday = document.getElementById('study-today-box');
          if (legacyToday && tp) legacyToday.style.display = 'none';
          return;
        }
        const stageTag = Number(subjObj.paper_number || 101) >= 100
          ? 'Stage 1 · SPOM Qualification'
          : (Number(subjObj.paper_number) <= 3 ? 'Stage 2 · CA Final Group I' : 'Stage 3 · CA Final Group II');
        const stageStripHtml = `
          <div class="card syllabus-track-bar" style="margin-bottom:var(--ds-space-4)">
            <div class="card-body" style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px">
              <div>
                <span class="badge badge-info">${stageTag}</span>
                <strong style="margin-left:8px;font-size:15px">${subjName}</strong>
              </div>
              <button type="button" class="btn btn-secondary btn-sm" onclick="window.plSubjectCtx && window.plSubjectCtx.openSyllabusModal()">Browse All 8 Papers</button>
            </div>
          </div>`;

        host.innerHTML = `
          ${stageStripHtml}
          ${todayHtml}
          <div class="pl-quick-bar">
            <div class="pl-quick-group">
              <button type="button" class="ui-btn ui-btn--primary" onclick="app.startMockTest(app.currentSet || 'A', 'full_mock_50')">Full Mock (50M)</button>
              <button type="button" class="ui-btn ui-btn--secondary" onclick="app.showTab('practice'); app.startPracticeSession('mixed', 10)">10Q Drill</button>
              <button type="button" class="ui-btn ui-btn--secondary" onclick="app.showTab('practice'); app.startPracticeSession('mixed', 25)">25Q Drill</button>
              <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.openReviewQueue()">Review Queue</button>
            </div>
            <div class="pl-quick-group">
              <button type="button" class="ui-btn ui-btn--ghost" onclick="plFeatures.openNotesDrawer()">My Notes</button>
              <button type="button" class="ui-btn ui-btn--ghost" onclick="plFeatures.openRevisionSheet()">Revision Sheet</button>
              <button type="button" class="ui-btn ui-btn--ghost" onclick="plFeatures.openCommandPalette()">Search (Ctrl+K)</button>
              <button type="button" class="ui-btn ui-btn--ghost" onclick="plFeatures.openSettingsModal()">Settings</button>
            </div>
          </div>
          <div class="pl-dash-grid">
            <div class="ui-card pl-dash-card">
              <div class="pl-kicker">Study Plan &amp; Readiness <span data-pl-tooltip="${rd.method || 'Estimated from accuracy and coverage.'}" style="cursor:help">ⓘ</span></div>
              <div style="font-size:19px;font-weight:800;margin:6px 0 4px;font-variant-numeric:tabular-nums">${countdownText}</div>
              <div style="font-size:13px;color:var(--ds-text-muted);margin-bottom:10px">Readiness: <strong style="color:var(--ds-text)">${rd.label || 'Not enough data yet'}</strong></div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:auto">
                <span class="ui-badge ui-badge--success">${fmtIN(s.streak_days)}d streak${s.grace_used ? ' (grace)' : ''}</span>
                <span class="ui-badge">Unseen ${fmtIN(ch.unseen || 0)}</span>
                <span class="ui-badge">Mastered ${fmtIN(ch.mastered || 0)}</span>
                <span class="ui-badge">Due ${fmtIN(s.revision_due_count)}</span>
              </div>
            </div>
            <div class="ui-card pl-dash-card">
              <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px">
                <div>
                  <div class="pl-kicker">Daily Goal</div>
                  <div style="font-size:22px;font-weight:800;margin-top:4px;font-variant-numeric:tabular-nums">${fmtIN(s.today_count)} / ${fmtIN(s.daily_goal)} Qs</div>
                </div>
                <span class="ui-badge ${goalPct >= 100 ? 'ui-badge--success' : ''}">${goalPct}%</span>
              </div>
              <div class="ui-progress" style="margin:12px 0"><div class="ui-progress__fill" style="width:${goalPct}%"></div></div>
              <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:auto">${resumeHtml}</div>
            </div>
            ${heatmapCardHtml}
            <div class="ui-card pl-dash-card">
              <div class="pl-kicker" style="margin-bottom:6px">Weak Chapters &middot; One-Click Drill</div>
              ${weakHtml}
            </div>
          </div>
          ${achHtml}
        `;
        const legacyToday = document.getElementById('study-today-box');
        if (legacyToday && tp) legacyToday.style.display = 'none';
      } catch (e) {
        host.innerHTML = '';
      }
    },

    // B. Full-page Settings (Section 5)
    async openSettingsModal(tab = 'profile') {
      return this.openSettingsPage(tab);
    },

    async _openLegacySettingsModal(tab = 'profile') {
      const modal = document.getElementById('pl-settings-modal');
      if (!modal) return;
      OverlayMgr.open(modal);
      this.switchSettingsTab(tab);
      await this.loadSettingsData();
    },

    switchSettingsTab(tab) {
      document.querySelectorAll('#pl-settings-tabs .ui-tab').forEach(b => b.classList.toggle('active', b.dataset.tab === tab));
      document.querySelectorAll('.pl-settings-pane').forEach(p => { p.style.display = p.dataset.pane === tab ? 'block' : 'none'; });
    },

    updateCaFinalDateHint(prefix) {
      const attEl = document.getElementById(`${prefix}-attempt`);
      const grpEl = document.getElementById(`${prefix}-ca-group`);
      const hintEl = document.getElementById(`${prefix}-ca-date-hint`);
      if (!hintEl || !attEl) return;
      const attempt = attEl.value || 'May 2027';
      const group = grpEl?.value || 'both';
      if (attempt === 'May 2027') {
        const dt = group === 'group_2' ? '09/05/2027' : '03/05/2027';
        const paper = group === 'group_2' ? 'Paper 4 DT' : 'Paper 1 FR';
        hintEl.textContent = `Starts ${dt} at 2:00 PM IST (${paper}, fixed by ICAI).`;
      } else {
        hintEl.textContent = `Official ${attempt} dates awaited from icai.org (CA Final: May & November only).`;
      }
    },

    async loadSettingsData() {
      const prof = window.app?.userProfile || {};
      const handleEl = document.getElementById('set-prof-handle');
      if (handleEl) handleEl.textContent = `@${prof.handle || prof.user_id || 'guest'}`;
      const typeEl = document.getElementById('set-prof-type');
      if (typeEl) typeEl.textContent = prof.auth_type === 'google' ? 'Google Account' : 'Guest Account';
      const dnInput = document.getElementById('set-display-name');
      if (dnInput) dnInput.value = prof.display_name || prof.name || '';

      // Preferences
      const p = this.prefs || {};
      const sched = p.icai_schedule || {};
      const ca = sched.ca_final || {};
      const spomDates = sched.spom_dates || {};
      const prefSet = document.getElementById('pref-set');
      if (prefSet) prefSet.value = String(p.preferred_subject_id || (window.plSubjectCtx ? window.plSubjectCtx.getSubjectId() : 1));
      const prefAttempt = document.getElementById('pref-attempt');
      if (prefAttempt) prefAttempt.value = ca.attempt || (['May 2027', 'Nov 2027', 'May 2028', 'Nov 2028'].includes(p.target_attempt) ? p.target_attempt : 'May 2027');
      const prefGroup = document.getElementById('pref-ca-group');
      if (prefGroup) prefGroup.value = ca.group || 'both';
      const prefSpomA = document.getElementById('pref-spom-a-date');
      if (prefSpomA) prefSpomA.value = spomDates.LAW_SPOM || '';
      const prefSpomB = document.getElementById('pref-spom-b-date');
      if (prefSpomB) prefSpomB.value = spomDates.SCPM_SPOM || '';
      this.updateCaFinalDateHint('pref');
      const prefTheme = document.getElementById('pref-theme');
      if (prefTheme) prefTheme.value = p.theme || 'system';
      const prefGoal = document.getElementById('pref-goal');
      if (prefGoal) prefGoal.value = p.daily_goal_questions || p.daily_goal || 20;
      const prefGoalMin = document.getElementById('pref-goal-minutes');
      if (prefGoalMin) prefGoalMin.value = p.daily_goal_minutes || 30;
      const prefDensity = document.getElementById('pref-density');
      if (prefDensity) prefDensity.value = p.prefs?.density || 'comfortable';
      const prefFont = document.getElementById('pref-font');
      if (prefFont) prefFont.value = p.prefs?.font_size || 'md';
      const prefLanding = document.getElementById('pref-default-landing');
      if (prefLanding) prefLanding.value = p.prefs?.study_room_settings?.default_landing || 'home';

      // Active sessions
      try {
        const res = await window.app.apiFetch('/api/user/sessions');
        const d = await res.json();
        const box = document.getElementById('set-sessions-list');
        if (box && d.success) {
          box.innerHTML = (d.sessions || []).map(s => `
            <div style="display:flex;justify-content:space-between;align-items:center;padding:8px 0;border-bottom:1px solid var(--ds-border)">
              <div style="font-size:13px"><strong>${(s.user_agent || 'Browser').slice(0, 40)}</strong><br><span style="color:var(--ds-text-muted)">IP: ${s.ip_address || '-'} · Expires: ${String(s.expires_at).slice(0, 10)}</span></div>
              <button type="button" class="ui-btn ui-btn--danger" style="min-height:36px" onclick="plFeatures.revokeSession(${s.id})">Revoke</button>
            </div>`).join('') || '<div class="ui-empty">No active sessions found.</div>';
        }
      } catch (e) {}
    },

    async savePreferencesForm(e) {
      e.preventDefault();
      const selSubId = Number(document.getElementById('pref-set')?.value || (window.plSubjectCtx ? window.plSubjectCtx.getSubjectId() : 1));
      const dailyQs = Number(document.getElementById('pref-goal')?.value || 20);
      const dailyMins = Number(document.getElementById('pref-goal-minutes')?.value || 30);
      const caAttempt = document.getElementById('pref-attempt')?.value || 'May 2027';
      const caGroup = document.getElementById('pref-ca-group')?.value || 'both';
      const body = {
        preferred_subject_id: selSubId,
        target_attempt: caAttempt,
        ca_final_attempt: caAttempt,
        ca_final_group: caGroup,
        sync_attempt_date: true,
        spom_dates: {
          LAW_SPOM: document.getElementById('pref-spom-a-date')?.value || '',
          SCPM_SPOM: document.getElementById('pref-spom-b-date')?.value || '',
        },
        theme: document.getElementById('pref-theme')?.value || 'system',
        daily_goal: dailyQs,
        daily_goal_questions: dailyQs,
        daily_goal_minutes: dailyMins,
        onboarding_done: 1,
        default_landing: document.getElementById('pref-default-landing')?.value || 'home',
        prefs: {
          density: document.getElementById('pref-density')?.value || 'comfortable',
          font_size: document.getElementById('pref-font')?.value || 'md',
          achievements: document.getElementById('pref-achievements')?.checked !== false
        }
      };
      const res = await window.app.apiFetch('/api/user/preferences', { method: 'POST', body });
      const d = await res.json();
      if (d.success) {
        this.prefs = d.data;
        this.applyPreferences(d.data);
        if (window.app?.switchSubject) {
          await window.app.switchSubject(selSubId, { showToastMessage: false, persist: false });
        }
        window.app.showToast('Preferences saved!', 'success');
        this.loadDashboardSummary();
      }
    },

    async revokeSession(id) {
      await window.app.apiFetch('/api/user/sessions/revoke', { method: 'POST', body: { session_id: id } });
      this.loadSettingsData();
    },

    async exportUserJson() {
      const res = await window.app.apiFetch('/api/user/export');
      const d = await res.json();
      const blob = new Blob([JSON.stringify(d.data || d, null, 2)], { type: 'application/json' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = `prepledger-export-${Date.now()}.json`;
      a.click();
    },

    async confirmDeleteAccount() {
      const val = (document.getElementById('set-delete-confirm')?.value || '').trim();
      const res = await window.app.apiFetch('/api/user/delete', { method: 'POST', body: { confirm_handle: val } });
      const d = await res.json();
      if (d.success) {
        location.reload();
      } else {
        window.app.showToast(d.error || 'Handle confirmation mismatch', 'error');
      }
    },

    // C. 3-Step Skippable Onboarding Wizard (Sub-phase 5.3)
    _onbStep: 1,
    openOnboardingWizard() {
      this._onbStep = 1;
      const list = document.getElementById('onb-subjects-list');
      if (list) {
        const subjects = (window.plSubjectCtx && window.plSubjectCtx.getSubjects().length)
          ? window.plSubjectCtx.getSubjects()
          : [
              { id: 1, code: 'LAW_SPOM', name: 'Corporate & Economic Laws (SPOM Set A)', paper_number: 101, is_published: true, is_enrolled: true },
              { id: 2, code: 'SCPM_SPOM', name: 'Strategic Cost & Performance Management (SPOM Set B)', paper_number: 102, is_published: true, is_enrolled: true }
            ];
        list.innerHTML = subjects.map(s => {
          if (s.is_published) {
            return `<label style="display:flex;align-items:center;justify-content:space-between;gap:10px;padding:10px 12px;border:1px solid var(--ds-border);border-radius:var(--rad-md);cursor:pointer">
              <span style="display:flex;align-items:center;gap:8px"><input type="checkbox" class="onb-subj-chk" value="${s.id}" ${s.is_enrolled ? 'checked' : ''}> <strong>${s.name}</strong></span>
              <span class="badge badge-success">Live</span>
            </label>`;
          }
          return `<label style="display:flex;align-items:center;justify-content:space-between;gap:10px;padding:10px 12px;border:1px solid var(--ds-border);border-radius:var(--rad-md);opacity:0.75">
            <span>Paper ${s.paper_number}: ${s.name}</span>
            <span style="display:flex;align-items:center;gap:6px"><input type="checkbox" class="onb-notify-chk" value="${s.id}" ${s.notify_on_launch ? 'checked' : ''}><span class="badge badge-neutral">Coming soon · Notify</span></span>
          </label>`;
        }).join('');
      }
      this._renderOnboardingStep();
      const m = document.getElementById('pl-onboarding-modal');
      if (m) OverlayMgr.open(m);
    },

    _renderOnboardingStep() {
      const step = this._onbStep || 1;
      [1, 2, 3].forEach(n => {
        const el = document.getElementById(`onb-step-${n}`);
        if (el) el.style.display = n === step ? 'block' : 'none';
      });
      const badge = document.getElementById('onb-step-badge');
      if (badge) badge.textContent = `Step ${step} of 3`;
      const backBtn = document.getElementById('onb-back-btn');
      const nextBtn = document.getElementById('onb-next-btn');
      const saveBtn = document.getElementById('onb-save-btn');
      if (backBtn) backBtn.style.display = step > 1 ? 'inline-flex' : 'none';
      if (nextBtn) nextBtn.style.display = step < 3 ? 'inline-flex' : 'none';
      if (saveBtn) saveBtn.style.display = step === 3 ? 'inline-flex' : 'none';
    },

    onboardingStep(delta) {
      this._onbStep = Math.max(1, Math.min(3, (this._onbStep || 1) + delta));
      this._renderOnboardingStep();
    },

    async finishOnboarding(skip = false) {
      let preferredSubjectId = 1;
      const subjects = window.plSubjectCtx ? window.plSubjectCtx.getSubjects() : [];
      if (!skip) {
        const checkedPub = Array.from(document.querySelectorAll('.onb-subj-chk:checked')).map(el => Number(el.value));
        const allPub = Array.from(document.querySelectorAll('.onb-subj-chk')).map(el => Number(el.value));
        const notifyIds = Array.from(document.querySelectorAll('.onb-notify-chk:checked')).map(el => Number(el.value));
        if (checkedPub.length) preferredSubjectId = checkedPub[0];
        else if (subjects.length) preferredSubjectId = Number((subjects.find(s => s.is_published) || subjects[0]).id);

        for (const sid of allPub) {
          const enrolled = checkedPub.length ? checkedPub.includes(sid) : sid === preferredSubjectId;
          await window.app.apiFetch(`/api/v1/subjects/${sid}/${enrolled ? 'enroll' : 'unsubscribe'}`, { method: 'POST', body: {} }).catch(() => {});
        }
        for (const sid of notifyIds) {
          await window.app.apiFetch(`/api/v1/subjects/${sid}/enroll`, { method: 'POST', body: { notify_on_launch: true } }).catch(() => {});
        }
      } else if (subjects.length) {
        preferredSubjectId = Number((subjects.find(s => s.is_published) || subjects[0]).id);
      }

      const dailyQs = skip ? 20 : Number(document.getElementById('onb-goal')?.value || 20);
      const dailyMins = skip ? 30 : Number(document.getElementById('onb-goal-minutes')?.value || 30);
      const onbAttempt = document.getElementById('onb-attempt')?.value || 'May 2027';
      const onbGroup = document.getElementById('onb-ca-group')?.value || 'both';
      const body = skip ? {
        preferred_subject_id: preferredSubjectId,
        daily_goal: 20,
        daily_goal_questions: 20,
        daily_goal_minutes: 30,
        onboarding_done: 1
      } : {
        preferred_subject_id: preferredSubjectId,
        target_attempt: onbAttempt,
        ca_final_attempt: onbAttempt,
        ca_final_group: onbGroup,
        sync_attempt_date: true,
        spom_dates: {
          LAW_SPOM: document.getElementById('onb-spom-a-date')?.value || '',
          SCPM_SPOM: document.getElementById('onb-spom-b-date')?.value || '',
        },
        daily_goal: dailyQs,
        daily_goal_questions: dailyQs,
        daily_goal_minutes: dailyMins,
        theme: document.getElementById('onb-theme')?.value || 'system',
        onboarding_done: 1
      };
      await window.app.apiFetch('/api/user/preferences', { method: 'POST', body }).catch(() => {});
      this.applyPreferences(body);
      if (window.plSubjectCtx) {
        await window.plSubjectCtx.loadSubjects(preferredSubjectId);
      }
      if (window.app?.switchSubject) {
        await window.app.switchSubject(preferredSubjectId, { showToastMessage: false, persist: false });
      }
      OverlayMgr.closeTop();
      this.loadDashboardSummary();
    },

    // E. Report a Problem with MCQ
    openReportModal(mcqId) {
      this._reportMcqId = mcqId;
      const m = document.getElementById('pl-report-modal');
      if (m) OverlayMgr.open(m);
    },

    async submitQuestionReport(e) {
      e.preventDefault();
      if (!this._reportMcqId) return;
      const reason = document.getElementById('rep-reason')?.value || 'wrong_key';
      const details = document.getElementById('rep-details')?.value || '';
      const res = await window.app.apiFetch('/api/practice/report', {
        method: 'POST',
        body: { mcq_id: this._reportMcqId, reason, details }
      });
      const d = await res.json();
      if (d.success) {
        OverlayMgr.closeTop();
        window.app.showToast('Report submitted to admin queue. Thank you!', 'success');
      }
    },

    // E/F. Resume Sessions & Tab Switch Guard
    async resumePracticeSession() {
      const res = await window.app.apiFetch('/api/practice/session');
      const d = await res.json();
      if (d.success && d.data && window.app) {
        window.app.showToast('Resuming saved practice session...', 'info');
        window.app.showTab('practice');
        window.app.startPracticeSession(d.data.mode || 'mixed', (d.data.question_ids || []).length || 10);
      }
    },

    setupMockTabSwitchGuard() {
      document.addEventListener('visibilitychange', () => {
        if (document.hidden && window.app?.mockExam?.active) {
          window.app.mockExam.tabSwitches = (window.app.mockExam.tabSwitches || 0) + 1;
        }
      });
      window.addEventListener('beforeunload', (e) => {
        if (window.app?.mockExam?.active) {
          e.preventDefault();
          e.returnValue = '';
        }
      });
    },

    // F. Basic Calculator & Shortcuts Modal
    openCalculatorModal() {
      const m = document.getElementById('pl-calc-modal');
      if (m) OverlayMgr.open(m);
    },

    openShortcutsModal() {
      const m = document.getElementById('pl-shortcuts-modal');
      if (m) OverlayMgr.open(m);
    },

    toggleMobileMockPalette() {
      const el = document.querySelector('#mock-exam-view .palette-panel, #mock-palette-panel');
      if (el) {
        el.classList.add('mock-palette-drawer');
        el.classList.toggle('open');
      }
    },

    // I. Admin Panel
    async loadAdminOverview() {
      const host = document.getElementById('pl-admin-panel-body');
      if (!host) return;
      host.innerHTML = '<div class="ui-skeleton" style="height:120px"></div>';
      try {
        const res = await window.app.apiFetch('/api/admin/overview');
        const d = await res.json();
        if (!d.success) { host.innerHTML = `<div class="ui-empty">${d.error || 'Admin access required'}</div>`; return; }
        const a = d.data;
        host.innerHTML = `
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:14px">
            <span style="font-size:13px;color:var(--ds-text-muted)">Quick moderation &amp; health overview</span>
            <a class="ui-btn ui-btn--primary" href="/admin">Open Full Admin Console &rarr;</a>
          </div>
          <div class="pl-dash-grid">
            <div class="ui-card"><strong>Total Users</strong><div style="font-size:24px">${fmtIN(a.total_users)}</div></div>
            <div class="ui-card"><strong>Active Today</strong><div style="font-size:24px">${fmtIN(a.active_today)}</div></div>
            <div class="ui-card"><strong>Failed-Login Spikes</strong><div style="font-size:24px">${fmtIN(a.failed_login_spikes)}</div></div>
            <div class="ui-card"><strong>Open Question Reports</strong><div style="font-size:24px">${fmtIN((a.open_reports || []).length)}</div></div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:16px">
            <a class="ui-btn ui-btn--secondary" href="/api/admin/backup" target="_blank">Download DB Backup</a>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.clearServerCache()">Clear Server Cache</button>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.loadSystemHealth()">System Health (24h)</button>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.loadItemAnalysis()">Item Analysis (n&ge;20)</button>
          </div>
          <div id="pl-admin-health-box" style="margin-bottom:14px"></div>
          <h4>Pending User MCQs (${(a.pending_mcqs || []).length})</h4>
          ${(a.pending_mcqs || []).map(m => `
            <div class="ui-card" style="margin-bottom:8px">
              <div><strong>#${m.id} (${m.set_name}/${m.chapter_code})</strong>: ${m.question}</div>
              <div style="display:flex;gap:8px;margin-top:8px">
                <button type="button" class="ui-btn ui-btn--primary" onclick="plFeatures.moderateMcq(${m.id}, true)">Approve</button>
                <button type="button" class="ui-btn ui-btn--danger" onclick="plFeatures.moderateMcq(${m.id}, false)">Reject</button>
              </div>
            </div>`).join('') || '<p>No pending MCQs.</p>'}
          <h4>Question Reports (${(a.open_reports || []).length})</h4>
          ${(a.open_reports || []).map(r => `
            <div class="ui-card" style="margin-bottom:8px">
              <div><strong>MCQ #${r.mcq_id}</strong> (${r.reason}) by @${r.handle || 'user'}: ${r.details || r.mcq_question}</div>
              <button type="button" class="ui-btn ui-btn--secondary" style="margin-top:8px" onclick="plFeatures.resolveReport(${r.id})">Mark Resolved</button>
            </div>`).join('') || '<p>No open reports.</p>'}
          <h4>Potential Duplicate Questions (${(a.duplicate_mcqs || []).length})</h4>
          <div class="table-scroll-wrap"><table style="width:100%;font-size:13px"><tr><th>Orig ID</th><th>Dup ID</th><th>Set/Chap</th><th>Snippet</th></tr>
            ${(a.duplicate_mcqs || []).slice(0, 15).map(x => `<tr><td>#${x.original_id}</td><td>#${x.duplicate_id}</td><td>${x.set_name}/${x.chapter_code}</td><td>${x.snippet}</td></tr>`).join('')}
          </table></div>
        `;
      } catch (e) {
        host.innerHTML = '<div class="ui-empty">Failed to load admin overview.</div>';
      }
    },

    async moderateMcq(id, approve) {
      const reject_reason = approve ? '' : (prompt('Reason for rejection (optional):') || 'Needs revision');
      await window.app.apiFetch('/api/admin/mcq/approve', { method: 'POST', body: { mcq_id: id, approve, reject_reason } });
      this.loadAdminOverview();
    },

    async resolveReport(id) {
      await window.app.apiFetch('/api/admin/report/resolve', { method: 'POST', body: { report_id: id, status: 'resolved' } });
      this.loadAdminOverview();
    },

    async clearServerCache() {
      const res = await window.app.apiFetch('/api/admin/cache/clear', { method: 'POST', body: {} });
      const d = await res.json();
      window.app.showToast(d.message || 'Cache cleared', 'success');
    },

    async loadSystemHealth() {
      const box = document.getElementById('pl-admin-health-box');
      if (!box) return;
      const res = await window.app.apiFetch('/api/admin/system-health?hours=24');
      const d = await res.json();
      if (!d.success) return;
      const h = d.data;
      box.innerHTML = `<div class="ui-card"><strong>System Health (24h):</strong> ${fmtIN(h.total_requests)} reqs · p50 ${h.p50_ms}ms · p95 ${h.p95_ms}ms · p99 ${h.p99_ms}ms · Errors ${(h.error_rate*100).toFixed(2)}% · Cache hit ${(h.cache_hit_rate*100).toFixed(1)}%</div>`;
    },

    async loadItemAnalysis() {
      const box = document.getElementById('pl-admin-health-box');
      if (!box) return;
      const sid = window.plSubjectCtx ? window.plSubjectCtx.getSubjectId() : 1;
      const set = window.app?.currentSet || 'A';
      const res = await window.app.apiFetch(`/api/v1/admin/item-analysis?subject_id=${encodeURIComponent(sid)}`);
      const d = await res.json();
      if (!d.success) return;
      const items = d.data || [];
      box.innerHTML = `<div class="ui-card"><strong>Item Analysis (Set ${set}, n&ge;20 flagged first):</strong>${items.length ? items.slice(0, 10).map(x => `<div style="padding:6px 0;border-bottom:1px solid var(--ds-border);font-size:13px"><strong>#${x.question_id} (${x.chapter_code})</strong> · n=${x.n} · p=${x.difficulty_index ?? '-'} ${x.flagged ? `<span class="ui-badge ui-badge--danger">${(x.reasons||[]).join('; ')}</span>` : '<span class="ui-badge ui-badge--success">OK</span>'}</div>`).join('') : '<p style="margin:6px 0 0">Not enough attempts yet (requires n&ge;5 to preview, n&ge;20 to flag).</p>'}</div>`;
    },

    _ensureModal(id, title, bodyHtml) {
      let backdrop = document.getElementById(id);
      if (!backdrop) {
        backdrop = document.createElement('div');
        backdrop.id = id;
        backdrop.className = 'ui-modal-backdrop';
        backdrop.setAttribute('role', 'dialog');
        backdrop.setAttribute('aria-modal', 'true');
        backdrop.innerHTML = `
          <div class="ui-modal" style="max-width:720px;width:95vw;max-height:88vh;overflow-y:auto">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">
              <h3 class="pl-dyn-title" style="margin:0"></h3>
              <button type="button" class="ui-btn ui-btn--ghost" onclick="plOverlayMgr.closeTop()" aria-label="Close">✕</button>
            </div>
            <div class="pl-dyn-body"></div>
          </div>`;
        backdrop.addEventListener('click', (e) => {
          if (e.target === backdrop) OverlayMgr.closeTop();
        });
        document.body.appendChild(backdrop);
      }
      backdrop.querySelector('.pl-dyn-title').textContent = title;
      backdrop.querySelector('.pl-dyn-body').innerHTML = bodyHtml;
      OverlayMgr.open(backdrop);
      return backdrop;
    },

    async startTodaySession() {
      const set = window.app?.currentSet || 'A';
      window.app.showTab('practice');
      await window.app.startPracticeSession('mixed', 15);
    },

    async openReviewQueue() {
      const sid = window.plSubjectCtx ? window.plSubjectCtx.getSubjectId() : 1;
      const modal = this._ensureModal('pl-review-queue-modal', 'Unified Review Queue', '<div class="ui-skeleton" style="height:100px"></div>');
      try {
        const res = await window.app.apiFetch(`/api/v1/review/queue?subject_id=${encodeURIComponent(sid)}&limit=25`);
        const d = await res.json();
        const items = d.data || [];
        modal.querySelector('.pl-dyn-body').innerHTML = items.length
          ? `<p style="font-size:13px;color:var(--ds-text-muted)">Prioritises due spaced-repetition questions, unrevised Mistakes Book items, and starred bookmarks.</p>`
            + items.map(q => `
              <div class="ui-card" style="margin-bottom:8px">
                <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:4px">
                  <span class="ui-badge">${q.chapter_code}</span>
                  ${q.is_due ? '<span class="ui-badge ui-badge--danger">Due</span>' : ''}
                  ${q.is_mistake ? '<span class="ui-badge">Mistake</span>' : ''}
                  ${q.is_starred ? '<span class="ui-badge">Starred</span>' : ''}
                  <span class="ui-badge">${q.review_status || 'Reviewed'}</span>
                </div>
                <div style="font-size:14px">${String(q.question_text || '').slice(0, 180)}</div>
              </div>`).join('')
            + `<button type="button" class="ui-btn ui-btn--primary" style="width:100%" onclick="plOverlayMgr.closeTop(); app.showTab('practice'); app.startPracticeSession('mistakes', 15)">Start Review Drill</button>`
          : '<div class="ui-empty">Your review queue is clear. Keep practising to build spaced-repetition items.</div>';
      } catch (e) {
        modal.querySelector('.pl-dyn-body').innerHTML = '<div class="ui-empty">Could not load review queue.</div>';
      }
    },

    async openNotesDrawer(query = '') {
      const modal = this._ensureModal('pl-notes-modal', 'My Private Notes', '<div class="ui-skeleton" style="height:100px"></div>');
      try {
        const res = await window.app.apiFetch(`/api/v1/notes?q=${encodeURIComponent(query)}`);
        const d = await res.json();
        const notes = d.data || [];
        const body = modal.querySelector('.pl-dyn-body');
        body.innerHTML = `
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px">
            <input id="pl-notes-search" type="search" placeholder="Search notes..." value="${query.replace(/"/g, '&quot;')}" style="flex:1;min-height:44px;padding:8px 12px;border:1px solid var(--ds-border);border-radius:var(--rad-md);background:var(--ds-surface);color:var(--ds-text)">
            <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.openNotesDrawer(document.getElementById('pl-notes-search').value)">Search</button>
            <button type="button" class="ui-btn ui-btn--ghost" onclick="plFeatures.exportNotesMd()">Export .md</button>
          </div>
          <form onsubmit="plFeatures.saveNoteFromDrawer(event)" class="ui-card" style="margin-bottom:12px">
            <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:8px">
              <select id="pl-note-type" style="min-height:44px"><option value="handbook">Handbook / Section</option><option value="mcq">MCQ</option></select>
              <input id="pl-note-target" type="text" placeholder="Ref (e.g. Sec 185 or MCQ #12)" required style="flex:1;min-height:44px;padding:8px 12px;border:1px solid var(--ds-border);border-radius:var(--rad-md)">
            </div>
            <input id="pl-note-title" type="text" placeholder="Note title" style="width:100%;min-height:44px;padding:8px 12px;margin-bottom:8px;border:1px solid var(--ds-border);border-radius:var(--rad-md)">
            <textarea id="pl-note-body" rows="3" placeholder="Write your private revision note..." style="width:100%;padding:8px 12px;border:1px solid var(--ds-border);border-radius:var(--rad-md);margin-bottom:8px"></textarea>
            <button type="submit" class="ui-btn ui-btn--primary">Save Note</button>
          </form>
          ${notes.map(n => `
            <div class="ui-card" style="margin-bottom:8px">
              <div style="display:flex;justify-content:space-between;align-items:center">
                <strong>${n.title || n.target_id} <span class="ui-badge">${n.target_type}:${n.target_id}</span></strong>
                <button type="button" class="ui-btn ui-btn--ghost" onclick="plFeatures.deleteNoteById(${n.id})">Delete</button>
              </div>
              <p style="margin:6px 0 0;font-size:14px;white-space:pre-wrap">${n.body}</p>
            </div>`).join('') || '<div class="ui-empty">No saved notes yet.</div>'}
        `;
      } catch (e) {
        modal.querySelector('.pl-dyn-body').innerHTML = '<div class="ui-empty">Sign in to use private notes.</div>';
      }
    },

    async saveNoteFromDrawer(e) {
      e.preventDefault();
      const target_type = document.getElementById('pl-note-type')?.value || 'handbook';
      const target_id = document.getElementById('pl-note-target')?.value || '';
      const title = document.getElementById('pl-note-title')?.value || '';
      const body = document.getElementById('pl-note-body')?.value || '';
      await window.app.apiFetch('/api/v1/notes', { method: 'POST', body: { target_type, target_id, title, body } });
      this.openNotesDrawer();
    },

    async deleteNoteById(id) {
      await window.app.apiFetch(`/api/v1/notes?id=${id}`, { method: 'DELETE' });
      this.openNotesDrawer();
    },

    async exportNotesMd() {
      const res = await window.app.apiFetch('/api/v1/notes');
      const d = await res.json();
      const md = (d.data || []).map(n => `## ${n.title || n.target_id} (${n.target_type}:${n.target_id})\n\n${n.body}\n`).join('\n---\n\n');
      const blob = new Blob([md || '# PrepLedger Notes\n\nNo notes yet.\n'], { type: 'text/markdown' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = `prepledger-notes-${Date.now()}.md`;
      a.click();
    },

    openMethodologyModal() {
      this._ensureModal('pl-methodology-modal', 'Methodology, Sources & Scoring', `
        <div style="font-size:14px;line-height:1.6">
          <p><strong>Independent Study Aid:</strong> PrepLedger is an independent CA Final SPOM practice tool and is not affiliated with ICAI or TCS iON.</p>
          <p><strong>Spaced-Repetition Memory Model:</strong> Each question tracks stability, difficulty, and retrievability using a power-law forgetting curve. Confidence (Sure / Unsure / Guess) and response time adjust intervals; items marked <em>Guess</em> or answered incorrectly reset to a 1-day review.</p>
          <p><strong>Readiness Estimate:</strong> Requires at least 10 answered questions and combines 75% accuracy with 25% syllabus coverage. Always labelled as an estimate.</p>
          <p><strong>Sources &amp; Faculty Attribution:</strong> Questions and statutory notes draw on ICAI BoS modules, TCS iON exam recalls, and publicly referenced faculty materials including CA Harsh Gupta, CA Shubham Singhal, and CA Sankalp Kanstiya.</p>
          <p><strong>Review Statuses:</strong> Questions carry <code>Draft</code>, <code>Reviewed</code>, or <code>Verified</code> status plus amendment notices when statutory thresholds change.</p>
        </div>
      `);
    },

    async openRevisionSheet() {
      const sid = window.plSubjectCtx ? window.plSubjectCtx.getSubjectId() : 1;
      const subjName = window.plSubjectCtx ? window.plSubjectCtx.getSubject().name : 'Active Subject';
      const modal = this._ensureModal('pl-revision-sheet-modal', `One-Page Revision Sheet · ${subjName}`, '<div class="ui-skeleton" style="height:100px"></div>');
      try {
        const res = await window.app.apiFetch(`/api/v1/today?subject_id=${encodeURIComponent(sid)}`);
        const d = await res.json();
        const tp = d.data || {};
        modal.querySelector('.pl-dyn-body').innerHTML = `
          <div class="pl-print-sheet" style="font-size:13px;line-height:1.5">
            <p><strong>${subjName} Focus Summary</strong> · Due reviews: ${fmtIN(tp.due_now || 0)} · Unseen: ${fmtIN(tp.unseen || 0)}</p>
            <h4>Priority Chapters</h4>
            <ul>${(tp.needle_movers || []).map(m => `<li><strong>${m.chapter}</strong>: ${m.explanation}</li>`).join('') || '<li>Complete a 10-question diagnostic first.</li>'}</ul>
            <h4>Primary Diagnosis</h4>
            <p>${tp.diagnosis ? `${tp.diagnosis.label}: ${tp.diagnosis.evidence} ${tp.diagnosis.action}` : 'No diagnostic data yet.'}</p>
            <button type="button" class="ui-btn ui-btn--primary" onclick="window.print()">Print / Save as PDF</button>
          </div>`;
      } catch (e) {
        modal.querySelector('.pl-dyn-body').innerHTML = '<div class="ui-empty">Could not load revision sheet.</div>';
      }
    },

    async openMockAnalytics(attemptId) {
      const modal = this._ensureModal('pl-mock-analytics-modal', 'Mock Deep Analytics', '<div class="ui-skeleton" style="height:120px"></div>');
      try {
        const res = await window.app.apiFetch(`/api/v1/mock/analytics/${attemptId}`);
        const d = await res.json();
        if (!d.success || !d.data) { modal.querySelector('.pl-dyn-body').innerHTML = '<div class="ui-empty">Analytics unavailable.</div>'; return; }
        const a = d.data;
        modal.querySelector('.pl-dyn-body').innerHTML = `
          <div class="pl-dash-grid" style="margin-bottom:12px">
            <div class="ui-card"><strong>Score</strong><div style="font-size:20px">${a.score} / ${a.total_marks}</div></div>
            <div class="ui-card"><strong>Marks Missed Guessing</strong><div style="font-size:20px">${a.marks_missed_guessing}</div></div>
            <div class="ui-card"><strong>Unattempted</strong><div style="font-size:20px">${a.unattempted_count}</div></div>
          </div>
          <h4>Accuracy by Time Spent</h4>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px">
            ${(a.time_curve || []).map(t => `<span class="ui-badge">${t.bucket}: ${t.count} Qs (${t.accuracy_pct ?? '-'}%)</span>`).join('')}
          </div>
          <h4>3-Point Action List</h4>
          <ul>${(a.action_list || []).map(x => `<li>${x}</li>`).join('')}</ul>
        `;
      } catch (e) {
        modal.querySelector('.pl-dyn-body').innerHTML = '<div class="ui-empty">Could not load mock analytics.</div>';
      }
    },

    openCommandPalette() {
      if (window.plReact && window.plReact.openCommandPalette) {
        window.plReact.openCommandPalette();
        return;
      }
      const actions = [
        { label: "Start Today's Session", hint: 'Practice', fn: () => { OverlayMgr.closeTop(); this.startTodaySession(); } },
        { label: 'Unified Review Queue (Due + Mistakes + Starred)', hint: 'Revision', fn: () => { OverlayMgr.closeTop(); this.openReviewQueue(); } },
        { label: 'My Private Notes (Search & Export)', hint: 'Notes', fn: () => { OverlayMgr.closeTop(); this.openNotesDrawer(); } },
        { label: 'One-Page Revision Sheet (Print / PDF)', hint: 'Print', fn: () => { OverlayMgr.closeTop(); this.openRevisionSheet(); } },
        { label: 'Methodology, Sources & Scoring', hint: 'Trust', fn: () => { OverlayMgr.closeTop(); this.openMethodologyModal(); } },
        { label: 'Open Handbook', hint: 'Navigate', fn: () => { OverlayMgr.closeTop(); window.app?.showTab?.('handbook'); } },
        { label: 'Open Testing Centre / Mocks', hint: 'Navigate', fn: () => { OverlayMgr.closeTop(); window.app?.showTab?.('mock'); } },
        { label: 'Open Settings & Theme (Light / Dark / High Contrast)', hint: 'Settings', fn: () => { OverlayMgr.closeTop(); this.openSettingsPage('prefs'); } },
      ];
      const modal = this._ensureModal('pl-cmdk-modal', 'Quick Command Palette', `
        <input id="pl-cmdk-input" type="search" placeholder="Type a command or screen..." style="width:100%;min-height:44px;padding:8px 12px;margin-bottom:10px;border:1px solid var(--ds-border);border-radius:var(--rad-md);background:var(--ds-surface);color:var(--ds-text)">
        <div id="pl-cmdk-list"></div>
      `);
      const listEl = modal.querySelector('#pl-cmdk-list');
      const inputEl = modal.querySelector('#pl-cmdk-input');
      const render = (q = '') => {
        const ql = q.trim().toLowerCase();
        const filtered = actions.filter(a => !ql || a.label.toLowerCase().includes(ql) || a.hint.toLowerCase().includes(ql));
        listEl.innerHTML = filtered.map((a, idx) => `<button type="button" class="pl-cmdk-item" data-idx="${idx}"><span>${a.label}</span><span class="ui-badge">${a.hint}</span></button>`).join('') || '<div class="ui-empty">No matching command.</div>';
        listEl.querySelectorAll('.pl-cmdk-item').forEach((btn, i) => {
          btn.onclick = () => filtered[i].fn();
        });
      };
      render('');
      inputEl.addEventListener('input', () => render(inputEl.value));
      setTimeout(() => inputEl.focus(), 30);
    },

    openMockPreTest(setName = 'A', mode = 'full_mock_50') {
      const sName = setName || window.app?.currentSet || 'A';
      const subjName = window.app?._lockedPaperName?.(sName) || `Set ${sName}`;
      const meta = mode === 'quick_blitz'
        ? { title: 'Quick 25-Question Blitz', q: 25, marks: 50, dur: '45 minutes' }
        : (mode === 'full_mock_70'
          ? { title: 'Extended 70-Question Mock exam', q: 70, marks: 140, dur: '126 minutes' }
          : { title: 'Full 100-Mark Mock exam', q: 50, marks: 100, dur: '90 minutes' });
      const modal = this._ensureModal('pl-pretest-modal', `Pre-Test Instructions · ${meta.title}`, `
        <div style="font-size:14px;line-height:1.6">
          <div class="pl-dash-grid" style="margin-bottom:12px">
            <div class="ui-card"><strong>Paper</strong><div>${subjName}</div></div>
            <div class="ui-card"><strong>Marks &amp; Duration</strong><div>${meta.marks} marks (${meta.q} Qs) &middot; ${meta.dur}</div></div>
            <div class="ui-card"><strong>Marking Scheme</strong><div>2 marks per MCQ &middot; Negative marking: none &middot; 50% Pass</div></div>
          </div>
          <div class="palette-legend" style="margin-bottom:12px">
            <div class="legend-item"><div class="legend-dot" style="background: var(--cbt-answered, #16a34a);"></div><span>Answered</span></div>
            <div class="legend-item"><div class="legend-dot" style="background: var(--cbt-not-answered, #dc2626);"></div><span>Not Answered</span></div>
            <div class="legend-item"><div class="legend-dot" style="background: var(--cbt-review, #7c3aed);"></div><span>Marked Review</span></div>
            <div class="legend-item"><div class="legend-dot" style="background: var(--cbt-not-visited, #94a3b8);"></div><span>Not Visited</span></div>
          </div>
          <ul>
            <li>The Paper (${subjName}) is locked for the duration of this Mock exam.</li>
            <li>Answers are scored on the server upon submission.</li>
          </ul>
          <label class="ui-toggle" style="margin:10px 0">
            <input type="checkbox" id="pl-pretest-ack">
            <span>I have read the instructions</span>
          </label>
          <button type="button" id="pl-pretest-start-btn" class="ui-btn ui-btn--primary" style="width:100%" disabled>Start Mock exam</button>
        </div>
      `);
      const ack = modal.querySelector('#pl-pretest-ack');
      const startBtn = modal.querySelector('#pl-pretest-start-btn');
      ack.onchange = () => { startBtn.disabled = !ack.checked; };
      startBtn.onclick = () => {
        OverlayMgr.closeTop();
        window.app.startMockTest(sName, mode);
      };
    },

    async openSettingsPage(section = 'profile') {
      if (section === 'account') section = 'profile';
      if (window.app && window.app.isTestActive && window.app.isTestActive()) {
        window.app.showToast('Finish or exit this test before opening Settings', 'warning');
        return;
      }
      let page = document.getElementById('pl-settings-page');
      if (!page) {
        page = document.createElement('section');
        page.id = 'pl-settings-page';
        page.style.cssText = 'position:fixed;inset:0;z-index:9500;background:var(--ds-bg);overflow-y:auto;padding-bottom:40px';
        document.body.appendChild(page);
      }
      page.style.display = 'block';
      const [meRes, idRes] = await Promise.all([
        window.app.apiFetch('/api/v1/user/me').then(r => r.json()).catch(() => ({})),
        window.app.apiFetch('/api/auth/identities').then(r => r.json()).catch(() => ({ data: [] })),
      ]);
      const prof = meRes.profile || window.app?.userProfile || {};
      const plan = meRes.plan || { name: 'Free Plan' };
      const ents = meRes.entitlements || {};
      const identities = idRes.data || [];
      const prefs = this.prefs || {};
      const isAdmin = ['owner', 'admin'].includes((meRes.role || prof.role || '').toLowerCase());

      const sections = [
        ['profile', 'Profile'],
        ['identities', 'Sign-in Methods'],
        ['security', 'Security'],
        ['prefs', 'Study Preferences'],
        ['data', 'Data & Privacy'],
        ['plan', 'Plan & Billing'],
        ['help', 'Help & Legal'],
      ];

      page.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;padding:12px 16px;border-bottom:1px solid var(--ds-border);background:var(--ds-surface)">
          <div style="display:flex;align-items:center;gap:10px">
            <button type="button" class="ui-btn ui-btn--ghost" onclick="document.getElementById('pl-settings-page').style.display='none'">← Back to App</button>
            <h2 style="margin:0;font-size:18px">Settings</h2>
          </div>
          <span id="pl-set-status" class="ui-badge"></span>
        </div>
        <div class="pl-settings-shell" data-mobile-detail="1">
          <nav class="pl-settings-nav" aria-label="Settings sections">
            ${sections.map(([k, lbl]) => `<button type="button" class="pl-settings-nav-item ${section === k ? 'active' : ''}" onclick="plFeatures.openSettingsPage('${k}')">${lbl}</button>`).join('')}
            ${isAdmin ? `<a class="pl-settings-nav-item" href="/admin" style="text-decoration:none;border-color:var(--ds-primary)">Admin Console →</a>` : ''}
          </nav>
          <div class="pl-settings-detail ui-card">
            <button type="button" class="ui-btn ui-btn--ghost pl-settings-back" onclick="document.querySelector('.pl-settings-shell').dataset.mobileDetail='0'">← All Settings</button>
            <div id="pl-settings-detail-body"></div>
          </div>
        </div>`;

      const body = page.querySelector('#pl-settings-detail-body');
      const setStatus = (txt) => { const el = document.getElementById('pl-set-status'); if (el) el.textContent = txt; };

      if (section === 'profile') {
        body.innerHTML = `
          <h3>Profile</h3>
          <p><strong>Handle:</strong> @${prof.handle || prof.user_id} <span class="ui-badge">${prof.auth_type || 'guest'}</span></p>
          ${prof.email ? `<p><strong>Email:</strong> ${prof.email}</p>` : ''}
          <div class="ui-field"><label for="sp-dn">Display Name</label><input id="sp-dn" type="text" value="${(prof.display_name || prof.name || '').replace(/"/g, '&quot;')}"></div>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <button type="button" class="ui-btn ui-btn--primary" id="sp-save-prof">Save Profile</button>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="document.getElementById('pl-settings-page').style.display='none'; app.openWorkspaceModal()">Account &amp; Sync</button>
            <button type="button" class="ui-btn ui-btn--ghost" onclick="document.getElementById('pl-settings-page').style.display='none'; app.signOutToGuest()">Log out</button>
          </div>`;
        body.querySelector('#sp-save-prof').onclick = async () => {
          setStatus('Saving...');
          const r = await window.app.apiFetch('/api/user/profile', { method: 'POST', body: { display_name: document.getElementById('sp-dn').value } });
          let d = {};
          try { d = await r.json(); } catch (e) { /* non-JSON error */ }
          if (r.ok && d.success && d.user) {
            window.app.userProfile = d.user;
            window.app.updateWorkspaceUI();
            setStatus('Saved');
          } else {
            setStatus(d.error || 'Failed');
          }
        };
      } else if (section === 'identities') {
        body.innerHTML = `
          <h3>Linked Sign-In Methods</h3>
          ${identities.map(i => `
            <div style="display:flex;justify-content:space-between;align-items:center;padding:10px 0;border-bottom:1px solid var(--ds-border)">
              <div><strong>${i.provider.toUpperCase()}</strong> ${i.is_primary ? '<span class="ui-badge ui-badge--success">Primary</span>' : ''}<br><span style="font-size:12px;color:var(--ds-text-muted)">${i.email || i.provider_subject}</span></div>
              ${identities.length > 1 ? `<button type="button" class="ui-btn ui-btn--danger" onclick="plFeatures.unlinkIdentity('${i.provider}')">Unlink</button>` : '<span class="ui-badge">Only method</span>'}
            </div>`).join('') || '<p>No linked identities found.</p>'}
          <div style="margin-top:14px">
            <label for="sp-new-pw">Set / Update Password (Minimum 8 characters)</label>
            <div style="display:flex;gap:8px;margin-top:6px">
              <input id="sp-new-pw" type="password" placeholder="New password (min 8 chars)" style="flex:1;min-height:44px;padding:8px 12px;border:1px solid var(--ds-border);border-radius:var(--rad-md)">
              <button type="button" class="ui-btn ui-btn--primary" onclick="plFeatures.setPasswordIdentity()">Save</button>
            </div>
          </div>`;
      } else if (section === 'security') {
        body.innerHTML = `
          <h3>Security</h3>
          ${isAdmin ? `<div class="ui-card" style="margin-bottom:12px"><strong>Two-Factor Authentication (TOTP)</strong><p style="font-size:13px">${prof.totp_enabled ? 'Enabled' : 'Not enabled'}</p><button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.setupTotpFromSettings()">${prof.totp_enabled ? 'Reconfigure 2FA' : 'Set up 2FA'}</button><div id="sp-totp-box" style="margin-top:8px"></div></div>` : ''}
          <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.logoutOtherDevices()">Log out other devices</button>`;
      } else if (section === 'prefs') {
        const sched = prefs.icai_schedule || {};
        const ca = sched.ca_final || {};
        const spomDates = sched.spom_dates || {};
        const curAtt = ca.attempt || (['May 2027', 'Nov 2027', 'May 2028', 'Nov 2028'].includes(prefs.target_attempt) ? prefs.target_attempt : 'May 2027');
        const curGrp = ca.group || 'both';
        const curLanding = (prefs.prefs?.study_room_settings?.default_landing) || 'home';
        body.innerHTML = `
          <h3>Study Preferences</h3>
          <form id="sp-prefs-form">
            <div class="ui-field"><label for="sp-default-landing">Default Landing Page</label><select id="sp-default-landing"><option value="home">Dashboard (Default)</option><option value="study-room">Study Room</option></select></div>
            <div class="ui-field"><label for="sp-set">Default Subject</label><select id="sp-set">${(window.plSubjectCtx ? window.plSubjectCtx.getSubjects().filter(s => s.is_published) : [{ id: 1, name: 'Corporate & Economic Laws (SPOM Set A)' }, { id: 2, name: 'Strategic Cost & Performance Management (SPOM Set B)' }]).map(s => `<option value="${s.id}">${s.name}</option>`).join('')}</select></div>
            <div class="ui-field"><label for="sp-attempt">CA Final Attempt (May / November only)</label><select id="sp-attempt"><option value="May 2027">May 2027 · Official ICAI timetable</option><option value="Nov 2027">Nov 2027 · Tentative (dates awaited)</option><option value="May 2028">May 2028 · Tentative (dates awaited)</option><option value="Nov 2028">Nov 2028 · Tentative (dates awaited)</option></select></div>
            <div class="ui-field"><label for="sp-ca-group">CA Final Target Group</label><select id="sp-ca-group"><option value="both">Both Groups (I &amp; II)</option><option value="group_1">Group I (Papers 1–3)</option><option value="group_2">Group II (Papers 4–6)</option></select><div id="sp-ca-date-hint" class="sr-meta-note" style="margin-top:4px"></div></div>
            <div class="ui-field"><label for="sp-spom-a-date">SPOM Set A Booked Date (dd/mm/yyyy, any date)</label><input id="sp-spom-a-date" type="date" lang="en-IN" value="${spomDates.LAW_SPOM || ''}"></div>
            <div class="ui-field"><label for="sp-spom-b-date">SPOM Set B Booked Date (dd/mm/yyyy, any date)</label><input id="sp-spom-b-date" type="date" lang="en-IN" value="${spomDates.SCPM_SPOM || ''}"></div>
            <div class="ui-field"><label for="sp-theme">Theme</label><select id="sp-theme"><option value="system">System</option><option value="light">Light</option><option value="dark">Dark</option><option value="high-contrast">High Contrast (AAA)</option></select></div>
            <div class="ui-field"><label for="sp-goal">Daily Question Target</label><input id="sp-goal" type="number" min="5" max="200" value="${prefs.daily_goal_questions || prefs.daily_goal || 20}"></div>
            <button type="submit" class="ui-btn ui-btn--primary">Save Preferences</button>
          </form>`;
        body.querySelector('#sp-default-landing').value = curLanding;
        body.querySelector('#sp-set').value = String(prefs.preferred_subject_id || (window.plSubjectCtx ? window.plSubjectCtx.getSubjectId() : 1));
        body.querySelector('#sp-attempt').value = curAtt;
        body.querySelector('#sp-ca-group').value = curGrp;
        body.querySelector('#sp-theme').value = prefs.theme || 'system';
        this.updateCaFinalDateHint('sp');
        body.querySelector('#sp-attempt').onchange = () => this.updateCaFinalDateHint('sp');
        body.querySelector('#sp-ca-group').onchange = () => this.updateCaFinalDateHint('sp');
        body.querySelector('#sp-prefs-form').onsubmit = async (e) => {
          e.preventDefault();
          setStatus('Saving...');
          const sid = Number(document.getElementById('sp-set').value || 1);
          const att = document.getElementById('sp-attempt').value || 'May 2027';
          const grp = document.getElementById('sp-ca-group').value || 'both';
          const b = {
            preferred_subject_id: sid,
            target_attempt: att,
            ca_final_attempt: att,
            ca_final_group: grp,
            sync_attempt_date: true,
            spom_dates: {
              LAW_SPOM: document.getElementById('sp-spom-a-date').value || '',
              SCPM_SPOM: document.getElementById('sp-spom-b-date').value || '',
            },
            theme: document.getElementById('sp-theme').value,
            default_landing: document.getElementById('sp-default-landing').value || 'home',
            daily_goal: Number(document.getElementById('sp-goal').value || 20),
            daily_goal_questions: Number(document.getElementById('sp-goal').value || 20),
          };
          const r = await window.app.apiFetch('/api/user/preferences', { method: 'POST', body: b });
          const d = await r.json().catch(() => ({}));
          if (r.ok && d.data) this.prefs = d.data;
          this.applyPreferences(d.data || b);
          if (window.app?.switchSubject) await window.app.switchSubject(sid, { showToastMessage: false, persist: false });
          setStatus(r.ok ? 'Saved' : 'Failed');
        };
      } else if (section === 'data') {
        body.innerHTML = `
          <h3>Data &amp; Privacy</h3>
          <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.exportUserJson()">Export All My Data (JSON)</button>
          <hr style="margin:16px 0;border-color:var(--ds-border)">
          <p style="color:var(--ds-danger)"><strong>Delete Account:</strong> Type your handle (<code>${prof.handle || prof.user_id}</code>) to permanently delete all data.</p>
          <input id="sp-del-handle" type="text" placeholder="Type your handle" style="min-height:44px;padding:8px 12px;border:1px solid var(--ds-border);border-radius:var(--rad-md);margin-right:8px">
          <button type="button" class="ui-btn ui-btn--danger" onclick="plFeatures.deleteAccountFromSettings()">Delete Account</button>`;
      } else if (section === 'plan') {
        body.innerHTML = `
          <h3>Plan &amp; Billing</h3>
          <div class="ui-card"><strong>${plan.name || 'Free Plan'}</strong><p style="font-size:13px;color:var(--ds-text-muted)">All SPOM practice, mocks, spaced repetition, and revision sheets are free.</p>
          <ul>${Object.entries(ents).map(([k, v]) => `<li><code>${k}</code>: ${v.enabled ? 'Included' : 'Locked'}</li>`).join('')}</ul></div>`;
      } else {
        body.innerHTML = `
          <h3>Help &amp; Legal</h3>
          <p>PrepLedger v3.0.0 · Independent CA Final SPOM study tool.</p>
          <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.openMethodologyModal()">Methodology &amp; Sources</button>`;
      }
    },

    async ensureStepUp() {
      const pw = prompt('Confirm your password to continue:');
      if (!pw) return false;
      const r = await window.app.apiFetch('/api/auth/step-up', { method: 'POST', body: { password: pw } });
      return r.ok;
    },

    async setPasswordIdentity() {
      const pw = document.getElementById('sp-new-pw')?.value || '';
      if (pw.length < 8) { window.app.showToast('Password must be at least 8 characters', 'error'); return; }
      let r = await window.app.apiFetch('/api/auth/identities/set-password', { method: 'POST', body: { password: pw } });
      if (r.status === 403 && await this.ensureStepUp()) {
        r = await window.app.apiFetch('/api/auth/identities/set-password', { method: 'POST', body: { password: pw } });
      }
      const d = await r.json();
      window.app.showToast(d.message || (d.success ? 'Password updated' : 'Failed'), d.success ? 'success' : 'error');
      if (d.success) this.openSettingsPage('identities');
    },

    async unlinkIdentity(provider) {
      let r = await window.app.apiFetch('/api/auth/identities/unlink', { method: 'POST', body: { provider } });
      if (r.status === 403 && await this.ensureStepUp()) {
        r = await window.app.apiFetch('/api/auth/identities/unlink', { method: 'POST', body: { provider } });
      }
      const d = await r.json();
      window.app.showToast(d.message || (d.success ? 'Unlinked' : 'Failed'), d.success ? 'success' : 'error');
      if (d.success) this.openSettingsPage('identities');
    },

    async setupTotpFromSettings() {
      const r = await window.app.apiFetch('/api/auth/totp/setup', { method: 'POST', body: {} });
      const d = await r.json();
      if (!d.success) return;
      const box = document.getElementById('sp-totp-box');
      if (box) {
        box.innerHTML = `<p style="font-size:12px">Secret: <code>${d.data.secret}</code></p><p style="font-size:12px;word-break:break-all">URI: <code>${d.data.otpauth_uri}</code></p><p style="font-size:12px">Backup codes: <code>${d.data.backup_codes.join(', ')}</code></p><input id="sp-totp-code" type="text" placeholder="6-digit code"><button type="button" class="ui-btn ui-btn--primary" onclick="plFeatures.enableTotpFromSettings()">Verify &amp; Enable</button>`;
      }
    },

    async enableTotpFromSettings() {
      const code = document.getElementById('sp-totp-code')?.value || '';
      const r = await window.app.apiFetch('/api/auth/totp/enable', { method: 'POST', body: { code } });
      const d = await r.json();
      window.app.showToast(d.message || (d.success ? '2FA Enabled' : 'Invalid code'), d.success ? 'success' : 'error');
    },

    async logoutOtherDevices() {
      await window.app.apiFetch('/api/auth/logout-all', { method: 'POST', body: {} });
      location.reload();
    },

    async deleteAccountFromSettings() {
      const h = document.getElementById('sp-del-handle')?.value || '';
      let r = await window.app.apiFetch('/api/user/delete', { method: 'POST', body: { confirm_handle: h } });
      if (r.status === 403 && await this.ensureStepUp()) {
        r = await window.app.apiFetch('/api/user/delete', { method: 'POST', body: { confirm_handle: h } });
      }
      const d = await r.json();
      if (d.success) location.reload();
      else window.app.showToast(d.error || 'Could not delete account', 'error');
    }
  };

  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      plFeatures.openCommandPalette();
    }
  });

  window.plFeatures = plFeatures;
})();
