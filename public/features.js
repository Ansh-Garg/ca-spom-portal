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
      if (focusable) setTimeout(() => focusable.focus(), 30);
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
      try {
        const res = await window.app.apiFetch('/api/user/preferences');
        const d = await res.json();
        if (d.success && d.data) {
          this.prefs = d.data;
          this.applyPreferences(d.data);
          if (!d.data.onboarding_done) {
            this.openOnboardingWizard();
          }
        }
      } catch (e) {}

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
      this.loadDashboardSummary();
      this.renderAdminNavIfAllowed();
      this.setupMockTabSwitchGuard();
    },

    applyPreferences(p) {
      const theme = p.theme || 'system';
      document.documentElement.setAttribute('data-theme', theme);
      const sub = p.prefs || {};
      document.body.setAttribute('data-density', sub.density || 'comfortable');
      document.body.setAttribute('data-font', sub.font_size || 'md');
    },

    renderAdminNavIfAllowed() {
      const isAdmin = window.app?.userProfile?.role === 'admin';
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
      host.innerHTML = `<div class="pl-dash-grid">${'<div class="ui-card"><div class="ui-skeleton" style="height:90px"></div></div>'.repeat(4)}</div>`;
      try {
        const set = window.app.currentSet || 'A';
        const res = await window.app.apiFetch(`/api/v1/dashboard?set=${set}`);
        const d = await res.json();
        if (!d.success || !d.data) return;
        const s = d.data;
        if (s.counts && document.getElementById('stat-total-q')) {
          document.getElementById('stat-total-q').textContent = s.counts.total_mcqs;
        }
        const sp = s.study_plan || {};
        const rd = s.readiness_estimate || {};
        const ch = s.cohorts || {};
        let countdownText = 'Set exam date in Settings';
        if (sp.days_left !== null && sp.days_left !== undefined) {
          countdownText = `${fmtIN(sp.days_left)} days left · ${fmtIN(sp.recommended_daily)} Qs/day`;
        }
        const goalPct = Math.min(100, Math.round(((s.today_count || 0) / Math.max(1, s.daily_goal || 20)) * 100));

        // Build 91-day heatmap cells
        const heatCells = [];
        const today = new Date();
        for (let i = 90; i >= 0; i--) {
          const dt = new Date(today.getTime() - i * 86400000).toISOString().slice(0, 10);
          const cnt = s.heatmap?.[dt] || 0;
          const lvl = cnt === 0 ? 0 : cnt < 5 ? 1 : cnt < 15 ? 2 : 3;
          heatCells.push(`<div class="pl-heat-cell" data-lvl="${lvl}" title="${dt}: ${cnt} Qs"></div>`);
        }

        const weakHtml = (s.weak_chapters || []).length
          ? s.weak_chapters.map(w => `
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:6px 0;border-bottom:1px solid var(--ds-border)">
                <span style="font-size:13px">${w.name} (${w.accuracy}%)</span>
                <button type="button" class="ui-btn ui-btn--secondary" style="min-height:36px;padding:0 10px" onclick="app.showTab('practice'); app.startPracticeSession('chapter', 10, '${w.code}')">Drill</button>
              </div>`).join('')
          : '<div class="ui-empty" style="padding:12px">No weak chapters yet — keep practicing!</div>';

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

        host.innerHTML = `
          <div class="pl-dash-grid">
            <div class="ui-card">
              <div style="font-size:12px;color:var(--ds-text-muted)">Study Plan &amp; Readiness <span data-pl-tooltip="${rd.method || 'Estimated from accuracy and coverage.'}" style="cursor:help">ⓘ</span></div>
              <div style="font-size:18px;font-weight:700;margin:4px 0">${countdownText}</div>
              <div style="font-size:13px;margin:4px 0">Readiness: <strong>${rd.label || 'Not enough data yet'}</strong></div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px">
                <span class="ui-badge ui-badge--success">🔥 ${fmtIN(s.streak_days)}d streak${s.grace_used ? ' (grace)' : ''}</span>
                <span class="ui-badge">Unseen: ${fmtIN(ch.unseen || 0)}</span>
                <span class="ui-badge">Mastered: ${fmtIN(ch.mastered || 0)}</span>
                <span class="ui-badge">Due: ${fmtIN(s.revision_due_count)}</span>
              </div>
            </div>
            <div class="ui-card">
              <div style="display:flex;justify-content:space-between;align-items:center">
                <div>
                  <div style="font-size:12px;color:var(--ds-text-muted)">Daily Goal</div>
                  <div style="font-size:22px;font-weight:700">${fmtIN(s.today_count)} / ${fmtIN(s.daily_goal)} Qs</div>
                </div>
                <span class="ui-badge">${goalPct}%</span>
              </div>
              <div class="ui-progress" style="margin:10px 0"><div class="ui-progress__fill" style="width:${goalPct}%"></div></div>
              <div style="display:flex;gap:8px;flex-wrap:wrap">${resumeHtml}</div>
            </div>
            <div class="ui-card">
              <div style="font-size:12px;color:var(--ds-text-muted);margin-bottom:6px">90-Day Study Heatmap</div>
              <div class="pl-heatmap">${heatCells.join('')}</div>
            </div>
            <div class="ui-card">
              <div style="font-size:12px;color:var(--ds-text-muted);margin-bottom:6px">Weak Chapters (One-Click Drill)</div>
              ${weakHtml}
            </div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px">
            <button type="button" class="ui-btn ui-btn--secondary" onclick="app.showTab('practice'); app.startPracticeSession('mixed', 10)">Start 10 Qs</button>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="app.showTab('practice'); app.startPracticeSession('mixed', 25)">Start 25 Qs</button>
            <button type="button" class="ui-btn ui-btn--primary" onclick="app.startMockTest(app.currentSet || 'A', 'full_mock_50')">Full Mock</button>
            <button type="button" class="ui-btn ui-btn--ghost" onclick="plFeatures.openSettingsModal()">⚙ Settings</button>
            <button type="button" class="ui-btn ui-btn--ghost" onclick="plFeatures.openShortcutsModal()">? Shortcuts</button>
          </div>
          ${achHtml}
        `;
      } catch (e) {
        host.innerHTML = '';
      }
    },

    // B. Settings Modal (6 Tabs)
    async openSettingsModal(tab = 'profile') {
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
      const prefSet = document.getElementById('pref-set');
      if (prefSet) prefSet.value = p.preferred_set || 'A';
      const prefTheme = document.getElementById('pref-theme');
      if (prefTheme) prefTheme.value = p.theme || 'system';
      const prefGoal = document.getElementById('pref-goal');
      if (prefGoal) prefGoal.value = p.daily_goal || 20;
      const prefExam = document.getElementById('pref-exam-date');
      if (prefExam) prefExam.value = p.exam_date || '';
      const prefDensity = document.getElementById('pref-density');
      if (prefDensity) prefDensity.value = p.prefs?.density || 'comfortable';
      const prefFont = document.getElementById('pref-font');
      if (prefFont) prefFont.value = p.prefs?.font_size || 'md';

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
      const body = {
        preferred_set: document.getElementById('pref-set')?.value || 'A',
        theme: document.getElementById('pref-theme')?.value || 'system',
        daily_goal: Number(document.getElementById('pref-goal')?.value || 20),
        exam_date: document.getElementById('pref-exam-date')?.value || '',
        onboarding_done: 1,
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

    // C. Onboarding Wizard
    openOnboardingWizard() {
      const m = document.getElementById('pl-onboarding-modal');
      if (m) OverlayMgr.open(m);
    },

    async finishOnboarding(skip = false) {
      const body = skip ? { onboarding_done: 1 } : {
        preferred_set: document.getElementById('onb-set')?.value || 'A',
        exam_date: document.getElementById('onb-exam')?.value || '',
        daily_goal: Number(document.getElementById('onb-goal')?.value || 20),
        theme: document.getElementById('onb-theme')?.value || 'system',
        onboarding_done: 1
      };
      await window.app.apiFetch('/api/user/preferences', { method: 'POST', body }).catch(() => {});
      this.applyPreferences(body);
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
    }
  };

  window.plFeatures = plFeatures;
})();
