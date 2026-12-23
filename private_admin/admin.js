(() => {
  function getCookie(name) {
    const m = document.cookie.match(new RegExp('(?:^|; )' + name + '=([^;]*)'));
    return m ? decodeURIComponent(m[1]) : '';
  }

  function esc(val) {
    return String(val ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function fmtIN(n) {
    try { return Number(n ?? 0).toLocaleString('en-IN'); } catch { return String(n ?? 0); }
  }

  function fmtDateTime(val) {
    if (!val) return '—';
    try {
      const s = String(val).replace(' ', 'T');
      const d = new Date(s.endsWith('Z') || s.includes('+') ? s : `${s}Z`);
      if (Number.isNaN(d.getTime())) return String(val).slice(0, 16);
      return d.toLocaleString('en-IN', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
    } catch {
      return String(val).slice(0, 16);
    }
  }

  function fmtRel(val) {
    if (!val) return 'Never';
    try {
      const s = String(val).replace(' ', 'T');
      const d = new Date(s.endsWith('Z') || s.includes('+') ? s : `${s}Z`);
      const diffSec = Math.floor((Date.now() - d.getTime()) / 1000);
      if (Number.isNaN(diffSec) || diffSec < 0) return fmtDateTime(val);
      if (diffSec < 60) return 'Just now';
      if (diffSec < 3600) return `${Math.floor(diffSec / 60)}m ago`;
      if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}h ago`;
      return `${Math.floor(diffSec / 86400)}d ago`;
    } catch {
      return String(val).slice(0, 10);
    }
  }

  let _stepUpResolver = null;

  async function api(url, opts = {}) {
    const headers = { ...(opts.headers || {}) };
    if (opts.method && opts.method !== 'GET') {
      headers['Content-Type'] = 'application/json';
      headers['X-CSRF-Token'] = getCookie('pl_csrf') || window._admCsrf || '';
    }
    const res = await fetch(url, {
      credentials: 'same-origin',
      ...opts,
      headers,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    });
    let data;
    try {
      data = await res.json();
    } catch {
      data = { success: res.ok, error: `HTTP ${res.status}` };
    }
    if (res.status === 403 && data && data.step_up_required && !opts._retriedStepUp) {
      const verified = await adm.requestStepUp();
      if (verified) {
        return api(url, { ...opts, _retriedStepUp: true });
      }
      return { success: false, error: 'Step-up verification cancelled.' };
    }
    if (!res.ok && data.success === undefined) {
      data.success = false;
    }
    return data;
  }

  const SECTION_TITLES = {
    overview: 'Overview',
    users: 'Users & Access',
    content: 'Content & Reports',
    analytics: 'Analytics & Item Health',
    system: 'System & Flags',
    audit: 'Audit Log',
  };

  const adm = {
    section: 'overview',
    me: null,
    userSearch: '',
    userOffset: 0,
    userLimit: 25,
    analyticsSet: 'A',
    healthHours: 24,
    auditFilters: { actor: '', action: '', target: '', from: '', to: '' },

    toast(msg, kind = 'success') {
      const region = document.getElementById('adm-toast-region');
      if (!region) return;
      const el = document.createElement('div');
      el.className = `adm-toast adm-toast--${kind === 'error' ? 'error' : 'success'}`;
      el.textContent = msg;
      region.innerHTML = '';
      region.appendChild(el);
      clearTimeout(this._toastTimer);
      this._toastTimer = setTimeout(() => { if (region.contains(el)) el.remove(); }, 4500);
    },

    requestStepUp() {
      const modal = document.getElementById('adm-stepup-modal');
      const pw = document.getElementById('adm-stepup-pw');
      const totp = document.getElementById('adm-stepup-totp');
      const err = document.getElementById('adm-stepup-err');
      if (!modal) return Promise.resolve(false);
      pw.value = '';
      totp.value = '';
      err.style.display = 'none';
      modal.hidden = false;
      pw.focus();
      return new Promise(resolve => { _stepUpResolver = resolve; });
    },

    cancelStepUp() {
      const modal = document.getElementById('adm-stepup-modal');
      if (modal) modal.hidden = true;
      if (_stepUpResolver) { const r = _stepUpResolver; _stepUpResolver = null; r(false); }
    },

    async submitStepUp() {
      const pw = document.getElementById('adm-stepup-pw').value;
      const code = document.getElementById('adm-stepup-totp').value.trim();
      const err = document.getElementById('adm-stepup-err');
      err.style.display = 'none';
      let res;
      if (code) {
        res = await api('/api/auth/totp/verify', { method: 'POST', body: { code }, _retriedStepUp: true });
      } else if (pw) {
        res = await api('/api/auth/step-up', { method: 'POST', body: { password: pw }, _retriedStepUp: true });
      } else {
        err.textContent = 'Enter your password or 6-digit 2FA code.';
        err.style.display = 'block';
        return;
      }
      if (!res.success) {
        err.textContent = res.error || 'Verification failed.';
        err.style.display = 'block';
        return;
      }
      document.getElementById('adm-stepup-modal').hidden = true;
      this.toast('Identity verified for 10 minutes.', 'success');
      if (_stepUpResolver) { const r = _stepUpResolver; _stepUpResolver = null; r(true); }
    },

    async init() {
      const me = await api('/api/v1/user/me');
      if (!me.authenticated || !['owner', 'admin'].includes((me.role || '').toLowerCase())) {
        location.href = '/';
        return;
      }
      this.me = me;
      window._admCsrf = me.csrf_token;
      const badge = document.getElementById('adm-actor-badge');
      if (badge) badge.textContent = `@${me.profile?.handle || me.user_id} (${me.role})`;
      this.show('overview');
    },

    async switchToStudent() {
      await api('/api/user/view-mode', { method: 'POST', body: { view_mode: 'student' } });
      location.href = '/';
    },

    async show(sec) {
      this.section = sec;
      document.getElementById('adm-sidebar')?.classList.remove('open');
      document.querySelectorAll('.adm-nav-btn').forEach(b => b.classList.toggle('active', b.dataset.sec === sec));
      const titleEl = document.getElementById('adm-page-title');
      if (titleEl) titleEl.textContent = SECTION_TITLES[sec] || sec;
      const host = document.getElementById('adm-content');
      host.innerHTML = '<div class="ui-skeleton" style="height:140px"></div>';
      try {
        if (sec === 'overview') return await this.renderOverview(host);
        if (sec === 'users') return await this.renderUsers(host, this.userSearch, this.userOffset);
        if (sec === 'content') return await this.renderContent(host);
        if (sec === 'analytics') return await this.renderAnalytics(host);
        if (sec === 'system') return await this.renderSystem(host);
        if (sec === 'audit') return await this.renderAudit(host);
      } catch (e) {
        host.innerHTML = `<div class="ui-empty">Failed to load section: ${esc(e?.message || 'Error')}</div>`;
      }
    },

    async renderOverview(host) {
      const [ov, hp] = await Promise.all([api('/api/admin/overview'), api('/api/admin/system-health?hours=24')]);
      const a = ov.data || {};
      const h = hp.data || {};
      const spikes = a.spike_details || [];
      host.innerHTML = `
        <div class="adm-grid">
          <div class="ui-card"><strong>Total Users</strong><div style="font-size:24px;margin-top:4px">${fmtIN(a.total_users ?? 0)}</div></div>
          <div class="ui-card"><strong>Active Today</strong><div style="font-size:24px;margin-top:4px">${fmtIN(a.active_today ?? 0)}</div></div>
          <div class="ui-card"><strong>Pending MCQs</strong><div style="font-size:24px;margin-top:4px">${fmtIN((a.pending_mcqs || []).length)}</div></div>
          <div class="ui-card"><strong>Open Reports</strong><div style="font-size:24px;margin-top:4px">${fmtIN((a.open_reports || []).length)}</div></div>
          <div class="ui-card"><strong>Failed-Login Spikes</strong><div style="font-size:24px;margin-top:4px">${fmtIN(a.failed_login_spikes ?? 0)}</div></div>
          <div class="ui-card"><strong>API p95 (24h)</strong><div style="font-size:24px;margin-top:4px">${fmtIN(h.p95_ms ?? 0)} ms</div></div>
        </div>
        <div class="ui-card" style="margin-bottom:16px">
          <strong>System Summary (24h):</strong> ${fmtIN(h.total_requests ?? 0)} requests &middot; p50 ${h.p50_ms ?? 0}ms &middot; p99 ${h.p99_ms ?? 0}ms &middot; Error rate ${((h.error_rate || 0) * 100).toFixed(2)}% &middot; Cache hit ${((h.cache_hit_rate || 0) * 100).toFixed(1)}%
        </div>
        ${spikes.length ? `
          <div class="ui-card adm-table-wrap">
            <h3 style="margin-top:0">Recent Failed-Login Spikes</h3>
            <table class="adm-table">
              <thead><tr><th>Key</th><th>Kind</th><th>Failures</th><th>Updated</th></tr></thead>
              <tbody>
                ${spikes.map(s => `<tr><td>${esc(s.key)}</td><td>${esc(s.kind)}</td><td>${fmtIN(s.fail_count)}</td><td>${esc(String(s.updated_at || '').slice(0, 19))}</td></tr>`).join('')}
              </tbody>
            </table>
          </div>` : ''}`;
    },

    async renderUsers(host, q = '', offset = 0) {
      this.userSearch = q;
      this.userOffset = Math.max(0, offset);
      const d = await api(`/api/admin/users?q=${encodeURIComponent(q)}&limit=${this.userLimit}&offset=${this.userOffset}`);
      if (!d.success) {
        host.innerHTML = `<div class="ui-empty">${esc(d.error || 'Failed to load users.')}</div>`;
        return;
      }
      const rows = d.data || [];
      const isOwner = (this.me?.role || '').toLowerCase() === 'owner';
      host.innerHTML = `
        <form class="adm-filter-bar" onsubmit="event.preventDefault(); adm.renderUsers(document.getElementById('adm-content'), document.getElementById('adm-u-search').value, 0)">
          <input id="adm-u-search" class="adm-input" type="search" value="${esc(q)}" placeholder="Search handle, ID, or email..." style="flex:1;min-width:220px">
          <button type="submit" class="ui-btn ui-btn--primary">Search</button>
          ${q ? `<button type="button" class="ui-btn ui-btn--secondary" onclick="adm.renderUsers(document.getElementById('adm-content'), '', 0)">Clear</button>` : ''}
        </form>
        <div class="adm-table-wrap ui-card" style="overflow:visible">
          <table class="adm-table">
            <thead><tr><th>User</th><th>Role / Plan</th><th>Joined &amp; Last Login</th><th>Activity (What they're doing)</th><th style="width:52px;text-align:right">Actions</th></tr></thead>
            <tbody>
              ${rows.map(u => {
                const uid = esc(u.user_id);
                const role = (u.role || 'user').toLowerCase();
                const plan = (u.plan_code || 'free').toLowerCase();
                const lastActiveRaw = u.last_activity_at || u.last_login_at || u.created_at;
                const lastActiveMs = lastActiveRaw ? new Date(String(lastActiveRaw).replace(' ', 'T') + (String(lastActiveRaw).includes('Z') ? '' : 'Z')).getTime() : 0;
                const isRecent15m = Boolean(lastActiveMs && (Date.now() - lastActiveMs) < 15 * 60 * 1000);
                const statusBadge = u.is_suspended
                  ? '<span class="ui-badge ui-badge--danger">Suspended</span>'
                  : (u.sessions_count > 0 && isRecent15m
                    ? '<span class="ui-badge ui-badge--success">Active now</span>'
                    : (u.sessions_count > 0
                      ? '<span class="ui-badge">Signed in</span>'
                      : '<span class="ui-badge" style="opacity:0.7">Offline</span>'));
                const activityLine = u.last_mode
                  ? `${esc(u.last_mode)} · Set ${esc(u.last_set || 'A')} (${fmtRel(u.last_activity_at)})`
                  : (u.sessions_count > 0 ? 'Signed in · idle' : 'No activity yet');
                return `
                <tr>
                  <td>
                    <button type="button" style="background:none;border:none;padding:0;color:var(--ds-primary);font-weight:700;cursor:pointer;text-align:left" onclick="adm.openUserDetail('${uid}')">@${esc(u.handle || u.user_id)}</button>
                    ${statusBadge}
                    ${u.is_internal ? '<span class="ui-badge">Internal</span>' : ''}
                    <br><span style="color:var(--ds-text-muted);font-size:12px">${esc(u.display_name || '')}${u.display_name && u.email ? ' · ' : ''}${esc(u.email || u.user_id)} · ${esc(u.auth_type || 'guest')}</span>
                  </td>
                  <td>
                    <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
                      ${isOwner ? `
                        <select class="adm-select" style="min-height:32px;padding:2px 6px;font-size:12px" aria-label="Role" onchange="adm.changeRole('${uid}', this.value, '${esc(role)}', this)">
                          <option value="user" ${role === 'user' ? 'selected' : ''}>user</option>
                          <option value="admin" ${role === 'admin' ? 'selected' : ''}>admin</option>
                          <option value="owner" ${role === 'owner' ? 'selected' : ''}>owner</option>
                        </select>` : `<span class="ui-badge">${esc(role)}</span>`}
                      <select class="adm-select" style="min-height:32px;padding:2px 6px;font-size:12px" aria-label="Plan" onchange="adm.changePlan('${uid}', this.value, '${esc(plan)}', this)">
                        <option value="free" ${plan === 'free' ? 'selected' : ''}>free</option>
                        <option value="pro" ${plan === 'pro' ? 'selected' : ''}>pro</option>
                      </select>
                    </div>
                  </td>
                  <td style="font-size:12px;line-height:1.5">
                    <div><strong>Joined:</strong> ${fmtDateTime(u.created_at)}</div>
                    <div style="color:var(--ds-text-muted)"><strong>Last login:</strong> ${fmtRel(u.last_login_at)} &middot; <strong>Active:</strong> ${fmtRel(lastActiveRaw)}</div>
                  </td>
                  <td style="font-size:12px;line-height:1.5">
                    <div><strong>${fmtIN(u.attempts_count)}</strong> Qs &middot; <strong>${fmtIN(u.mocks_count || 0)}</strong> mocks</div>
                    <div style="color:var(--ds-text-muted)">${activityLine}</div>
                  </td>
                  <td style="text-align:right;position:relative">
                    <div class="adm-kebab-wrap">
                      <button type="button" class="adm-kebab-btn" aria-haspopup="menu" aria-label="User actions for ${uid}" onclick="adm.toggleUserMenu(event, '${uid}')">&#8942;</button>
                      <div class="adm-kebab-menu" id="adm-u-menu-${uid}" role="menu" hidden>
                        <button type="button" role="menuitem" onclick="adm.closeUserMenus(); adm.openUserDetail('${uid}')">Inspect Activity &amp; Profile</button>
                        <button type="button" role="menuitem" onclick="adm.closeUserMenus(); adm.toggleInternal('${uid}', ${!u.is_internal})">${u.is_internal ? 'Unmark Internal Test' : 'Mark Internal Test'}</button>
                        <button type="button" role="menuitem" onclick="adm.closeUserMenus(); adm.forceLogout('${uid}')">Force Logout (${u.sessions_count || 0})</button>
                        <button type="button" role="menuitem" onclick="adm.closeUserMenus(); adm.forceReset('${uid}')">Force Password Reset</button>
                        <button type="button" role="menuitem" class="is-danger" onclick="adm.closeUserMenus(); adm.suspendUser('${uid}', ${!u.is_suspended})">${u.is_suspended ? 'Reactivate User' : 'Suspend User'}</button>
                        <button type="button" role="menuitem" class="is-danger" onclick="adm.closeUserMenus(); adm.deleteUser('${uid}')">Delete User</button>
                      </div>
                    </div>
                  </td>
                </tr>`;
              }).join('') || '<tr><td colspan="5">No matching users found.</td></tr>'}
            </tbody>
          </table>
        </div>
        <div style="display:flex;justify-content:space-between;align-items:center;margin-top:12px">
          <button type="button" class="ui-btn ui-btn--secondary" ${this.userOffset <= 0 ? 'disabled' : ''} onclick="adm.renderUsers(document.getElementById('adm-content'), adm.userSearch, Math.max(0, adm.userOffset - adm.userLimit))">&larr; Prev</button>
          <span style="font-size:13px;color:var(--ds-text-muted)">Showing ${rows.length ? this.userOffset + 1 : 0}&ndash;${this.userOffset + rows.length}</span>
          <button type="button" class="ui-btn ui-btn--secondary" ${rows.length < this.userLimit ? 'disabled' : ''} onclick="adm.renderUsers(document.getElementById('adm-content'), adm.userSearch, adm.userOffset + adm.userLimit)">Next &rarr;</button>
        </div>`;
    },

    closeUserMenus() {
      document.querySelectorAll('.adm-kebab-menu').forEach(m => { m.hidden = true; });
    },

    toggleUserMenu(ev, uid) {
      ev.stopPropagation();
      const target = document.getElementById(`adm-u-menu-${uid}`);
      if (!target) return;
      const wasHidden = target.hidden;
      this.closeUserMenus();
      target.hidden = !wasHidden;
    },

    async changeRole(uid, newRole, oldRole, selectEl) {
      const r = await api('/api/admin/user/role', { method: 'POST', body: { target_user_id: uid, role: newRole, reason: 'Admin console role update' } });
      if (!r.success) {
        if (selectEl) selectEl.value = oldRole;
        this.toast(r.message || r.error || 'Could not update role.', 'error');
        return;
      }
      this.toast(r.message || 'Role updated.', 'success');
      this.renderUsers(document.getElementById('adm-content'), this.userSearch, this.userOffset);
    },

    async changePlan(uid, newPlan, oldPlan, selectEl) {
      const r = await api('/api/admin/plan/assign', { method: 'POST', body: { target_user_id: uid, plan_code: newPlan, reason: 'Admin console plan update' } });
      if (!r.success) {
        if (selectEl) selectEl.value = oldPlan;
        this.toast(r.message || r.error || 'Could not update plan.', 'error');
        return;
      }
      this.toast(r.message || 'Plan updated.', 'success');
      this.renderUsers(document.getElementById('adm-content'), this.userSearch, this.userOffset);
    },

    async toggleInternal(uid, val) {
      const r = await api('/api/admin/user/internal', { method: 'POST', body: { target_user_id: uid, is_internal: val } });
      this.toast(r.success ? 'Internal flag updated.' : (r.error || 'Failed to update internal flag.'), r.success ? 'success' : 'error');
      this.renderUsers(document.getElementById('adm-content'), this.userSearch, this.userOffset);
    },

    async forceLogout(uid) {
      const r = await api('/api/admin/user/force-logout', { method: 'POST', body: { target_user_id: uid } });
      this.toast(r.success ? `Revoked ${r.revoked ?? 0} session(s).` : (r.error || 'Force logout failed.'), r.success ? 'success' : 'error');
      this.renderUsers(document.getElementById('adm-content'), this.userSearch, this.userOffset);
    },

    async forceReset(uid) {
      const r = await api('/api/admin/user/force-reset', { method: 'POST', body: { target_user_id: uid } });
      this.toast(r.success ? 'Password reset required on next login.' : (r.error || 'Force reset failed.'), r.success ? 'success' : 'error');
      this.renderUsers(document.getElementById('adm-content'), this.userSearch, this.userOffset);
    },

    async suspendUser(uid, suspend) {
      const reason = prompt('Reason for status change:') || 'Admin action';
      const r = await api('/api/admin/user/suspend', { method: 'POST', body: { target_user_id: uid, suspend, reason } });
      this.toast(r.success ? (r.message || 'User status updated.') : (r.message || r.error || 'Status update failed.'), r.success ? 'success' : 'error');
      this.renderUsers(document.getElementById('adm-content'), this.userSearch, this.userOffset);
    },

    async deleteUser(uid) {
      if (!confirm(`Permanently delete user ${uid} and all their progress? This cannot be undone.`)) return;
      const r = await api('/api/admin/user/delete', { method: 'POST', body: { target_user_id: uid, reason: 'Admin console deletion' } });
      this.toast(r.success ? 'User deleted.' : (r.error || 'Could not delete user.'), r.success ? 'success' : 'error');
      this.renderUsers(document.getElementById('adm-content'), this.userSearch, this.userOffset);
    },

    async openUserDetail(uid) {
      const modal = document.getElementById('adm-detail-modal');
      const title = document.getElementById('adm-detail-title');
      const body = document.getElementById('adm-detail-body');
      if (!modal || !body) return;
      title.textContent = `User: ${uid}`;
      body.innerHTML = '<div class="ui-skeleton" style="height:120px"></div>';
      modal.hidden = false;
      const res = await api(`/api/admin/user/detail?user_id=${encodeURIComponent(uid)}`);
      if (!res.success || !res.data) {
        body.innerHTML = `<div class="ui-empty">${esc(res.error || 'Could not load user detail.')}</div>`;
        return;
      }
      const { profile: p, identities, sessions, attempts, audits, recent_events = [], active_practice, preferences = {} } = res.data;
      body.innerHTML = `
        <div style="font-size:13px;line-height:1.6;margin-bottom:12px">
          <div><strong>Name:</strong> ${esc(p.display_name || p.name || '-')} &middot; <strong>Handle:</strong> @${esc(p.handle || p.user_id)}</div>
          <div><strong>Role:</strong> ${esc(p.role)} &middot; <strong>Plan:</strong> ${esc(p.plan_code || 'free')} &middot; <strong>Auth:</strong> ${esc(p.auth_type || 'guest')}</div>
          <div><strong>Created:</strong> ${fmtDateTime(p.created_at)} &middot; <strong>Last Login:</strong> ${fmtDateTime(p.last_login_at)} (${fmtRel(p.last_login_at)})</div>
          <div><strong>Target Attempt:</strong> ${esc(preferences.target_attempt || 'Not set')} &middot; <strong>Daily Goal:</strong> ${fmtIN(preferences.daily_goal || 20)} Qs</div>
        </div>
        ${active_practice ? `<div class="ui-card" style="padding:8px 10px;margin-bottom:10px;font-size:12px"><strong>Active Practice Session:</strong> Set ${esc(active_practice.set_name)} (${esc(active_practice.mode)}) &middot; Q${(active_practice.current_index || 0) + 1} &middot; ${fmtRel(active_practice.updated_at)}</div>` : ''}
        <h4 style="margin:10px 0 6px">Recent Question Activity (${recent_events.length})</h4>
        <div style="font-size:12px;max-height:130px;overflow-y:auto;margin-bottom:10px">
          ${recent_events.map(ev => `<div>${ev.is_correct ? '✓' : '✗'} Q#${ev.question_id} &middot; Set ${esc(ev.set_name)} (${esc(ev.mode)}) &middot; ${ev.time_spent_sec || 0}s &middot; ${fmtRel(ev.created_at)}</div>`).join('') || 'No question events yet.'}
        </div>
        <h4 style="margin:10px 0 6px">Linked Identities (${identities.length})</h4>
        <div style="font-size:13px;margin-bottom:10px">
          ${identities.map(i => `<span class="ui-badge">${esc(i.provider)}${i.email ? `: ${esc(i.email)}` : ''}</span>`).join(' ') || 'None'}
        </div>
        <h4 style="margin:10px 0 6px">Active Sessions (${sessions.length})</h4>
        <div style="font-size:12px;color:var(--ds-text-muted);margin-bottom:10px">
          ${sessions.map(s => `<div>#${s.id} &middot; ${esc(s.ip_address || '-')} &middot; ${esc((s.user_agent || '').slice(0, 48))} &middot; expires ${fmtDateTime(s.expires_at)}</div>`).join('') || 'No active sessions.'}
        </div>
        <h4 style="margin:10px 0 6px">Recent Mock Attempts (${attempts.length})</h4>
        <div style="font-size:12px;margin-bottom:10px">
          ${attempts.map(a => `<div>Set ${esc(a.set_name)} (${esc(a.mode)}): ${a.score}/${a.max_marks} (${a.percentage}%) &middot; ${a.passed ? 'PASS' : 'FAIL'}</div>`).join('') || 'No mock attempts yet.'}
        </div>
        <h4 style="margin:10px 0 6px">Audit Trail (${audits.length})</h4>
        <div style="font-size:12px;color:var(--ds-text-muted)">
          ${audits.map(au => `<div>${fmtDateTime(au.created_at)} &middot; ${esc(au.actor_handle || '-')} &middot; <strong>${esc(au.action)}</strong> ${esc(au.reason || '')}</div>`).join('') || 'No audit events.'}
        </div>`;
    },

    async renderContent(host) {
      const [ov, subRes, audRes] = await Promise.all([
        api('/api/admin/overview'),
        api('/api/v1/subjects'),
        api('/api/admin/content/audit'),
      ]);
      const a = ov.data || {};
      const subjects = subRes.data || [];
      const auditSum = audRes.summary || {};
      const bySt = auditSum.by_status || {};
      const pending = a.pending_mcqs || [];
      const reports = a.open_reports || [];
      const dups = a.duplicate_mcqs || [];
      host.innerHTML = `
        <div class="ui-card" style="margin-bottom:14px">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:10px">
            <h3 style="margin:0">Academic Content Audit</h3>
            <span class="ui-badge">Mean quality: ${esc(String(auditSum.avg_quality_score ?? 0))}/100</span>
          </div>
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(125px,1fr));gap:8px;margin-bottom:10px">
            <div style="padding:8px 10px;border:1px solid var(--ds-border);border-radius:var(--rad-sm)"><strong>${auditSum.total || 0}</strong><div style="font-size:11px;color:var(--ds-text-muted)">Total MCQs</div></div>
            <div style="padding:8px 10px;border:1px solid var(--ds-border);border-radius:var(--rad-sm)"><strong>${bySt.approved || 0}</strong><div style="font-size:11px;color:var(--ds-text-muted)">Approved</div></div>
            <div style="padding:8px 10px;border:1px solid var(--ds-border);border-radius:var(--rad-sm)"><strong>${auditSum.approvable || 0}</strong><div style="font-size:11px;color:var(--ds-text-muted)">Ready to approve</div></div>
            <div style="padding:8px 10px;border:1px solid var(--ds-border);border-radius:var(--rad-sm)"><strong>${auditSum.missing_distractors_count || 0}</strong><div style="font-size:11px;color:var(--ds-text-muted)">Missing distractors</div></div>
            <div style="padding:8px 10px;border:1px solid var(--ds-border);border-radius:var(--rad-sm)"><strong>${auditSum.short_explanation_count || 0}</strong><div style="font-size:11px;color:var(--ds-text-muted)">Short explanation</div></div>
            <div style="padding:8px 10px;border:1px solid var(--ds-border);border-radius:var(--rad-sm)"><strong>${auditSum.missing_chapter_map_count || 0}</strong><div style="font-size:11px;color:var(--ds-text-muted)">Unmapped chapter</div></div>
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap">
            <button type="button" class="ui-btn ui-btn--secondary" onclick="adm.loadAuditQueue('missing_distractors')">Missing distractors</button>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="adm.loadAuditQueue('short_explanation')">Short explanation</button>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="adm.loadAuditQueue('boilerplate')">Boilerplate</button>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="adm.loadAuditQueue('missing_source')">Missing source</button>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="adm.loadAuditQueue('missing_chapter')">Missing chapter</button>
            <button type="button" class="ui-btn ui-btn--primary" onclick="adm.loadAuditQueue('approvable')">Ready to approve</button>
          </div>
          <div id="adm-audit-queue" style="margin-top:10px"></div>
        </div>
        <div class="ui-card" style="margin-bottom:14px">
          <h3 style="margin-top:0">CA Final &amp; SPOM Papers (Publish Control)</h3>
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:8px">
            ${subjects.map(s => `
              <div style="padding:10px;border:1px solid var(--ds-border);border-radius:var(--rad-sm);display:flex;justify-content:space-between;align-items:center;gap:8px">
                <div>
                  <div style="font-weight:700;font-size:13px">${esc(s.code)} &middot; ${esc(s.name)}</div>
                  <div style="font-size:12px;color:var(--ds-text-muted)">${s.mcq_count || 0} MCQs &middot; ${s.chapter_count || 0} chapters</div>
                </div>
                <button type="button" class="ui-btn ${s.is_published ? 'ui-btn--secondary' : 'ui-btn--primary'}" onclick="adm.toggleSubjectPublish(${s.id}, ${!s.is_published})">${s.is_published ? 'Published' : 'Publish'}</button>
              </div>
            `).join('')}
          </div>
        </div>
        <div class="ui-card" style="margin-bottom:14px">
          <h3 style="margin-top:0">Search &amp; Edit Question Bank</h3>
          <form class="adm-filter-bar" onsubmit="event.preventDefault(); adm.searchMcqs()">
            <select id="adm-mcq-set" class="adm-select">
              <option value="">All Papers</option>
              <option value="A">Set A (Law SPOM)</option>
              <option value="B">Set B (SCPM SPOM)</option>
              <option value="FR">Paper 1 (FR)</option>
              <option value="AFM">Paper 2 (AFM)</option>
              <option value="AUDIT">Paper 3 (AUDIT)</option>
              <option value="DT">Paper 4 (DT)</option>
              <option value="IDT">Paper 5 (IDT)</option>
              <option value="IBS">Paper 6 (IBS)</option>
            </select>
            <input id="adm-mcq-q" class="adm-input" style="flex:1;min-width:200px" placeholder="Search question text, topic, chapter, or ID...">
            <button type="submit" class="ui-btn ui-btn--primary">Search MCQs</button>
          </form>
          <div id="adm-mcq-results"></div>
        </div>
        <div class="ui-card" style="margin-bottom:14px">
          <h3 style="margin-top:0">Bulk MCQ Import (JSON Array or CSV)</h3>
          <textarea id="adm-bulk-raw" class="adm-input" rows="4" style="width:100%;font-family:monospace;font-size:12px" placeholder='[{"set_name":"A","chapter_code":"A_DIR","question":"...","option_a":"...","option_b":"...","option_c":"...","option_d":"...","correct_option":"A"}]'></textarea>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px;align-items:center">
            <input type="file" accept=".json,.csv" onchange="adm.loadBulkFile(this)" style="font-size:13px">
            <button type="button" class="ui-btn ui-btn--secondary" onclick="adm.downloadBulkTemplate('csv')">Download CSV Template</button>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="adm.downloadBulkTemplate('json')">Download JSON Template</button>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="adm.previewBulkImport()">Validate &amp; Preview</button>
            <button type="button" class="ui-btn ui-btn--primary" id="adm-bulk-upload-btn" disabled onclick="adm.submitBulkImport()">Upload Valid MCQs</button>
          </div>
          <div id="adm-bulk-preview" style="margin-top:10px;font-size:13px"></div>
        </div>
        <h3>Pending User MCQs (${pending.length})</h3>
        ${pending.map(m => `
          <div class="ui-card" style="margin-bottom:8px">
            <div><strong>#${m.id} (${esc(m.set_name)}/${esc(m.chapter_code)})</strong>: ${esc(m.question)}</div>
            <div style="display:flex;gap:8px;margin-top:8px;flex-wrap:wrap">
              <button type="button" class="ui-btn ui-btn--primary" onclick="adm.modMcq(${m.id}, true)">Approve</button>
              <button type="button" class="ui-btn ui-btn--danger" onclick="adm.modMcq(${m.id}, false)">Reject</button>
            </div>
          </div>`).join('') || '<p>No pending MCQs.</p>'}
        <h3>Open Question Reports (${reports.length})</h3>
        ${reports.map(r => `
          <div class="ui-card" style="margin-bottom:10px">
            <div style="margin-bottom:8px">
              <strong>MCQ #${r.mcq_id}</strong> (${esc(r.set_name || '')}/${esc(r.chapter_code || '')}) &middot; Reason: <em>${esc(r.reason)}</em> &middot; by @${esc(r.handle || 'user')}
              <div style="margin-top:4px;font-size:13px;color:var(--ds-text-muted)">${esc(r.details || r.mcq_question)}</div>
            </div>
            <div class="adm-filter-bar" style="margin-bottom:0">
              <select id="adm-rep-opt-${r.id}" class="adm-select" style="min-height:38px">
                <option value="">Keep current answer</option>
                <option value="A">Fix answer to A</option>
                <option value="B">Fix answer to B</option>
                <option value="C">Fix answer to C</option>
                <option value="D">Fix answer to D</option>
              </select>
              <input id="adm-rep-note-${r.id}" class="adm-input" style="min-height:38px;flex:1;min-width:160px" placeholder="Resolution note (optional)">
              <button type="button" class="ui-btn ui-btn--primary" style="min-height:38px" onclick="adm.resolveRep(${r.id}, 'resolved')">Mark Fixed</button>
              <button type="button" class="ui-btn ui-btn--secondary" style="min-height:38px" onclick="adm.resolveRep(${r.id}, 'dismissed')">Dismiss</button>
            </div>
          </div>`).join('') || '<p>No open reports.</p>'}
        <h3>Potential Duplicate Questions (${dups.length})</h3>
        <div class="adm-table-wrap ui-card">
          <table class="adm-table">
            <thead><tr><th>Original</th><th>Duplicate</th><th>Set/Chapter</th><th>Snippet</th></tr></thead>
            <tbody>
              ${dups.slice(0, 25).map(x => `<tr><td>#${x.original_id}</td><td>#${x.duplicate_id}</td><td>${esc(x.set_name)}/${esc(x.chapter_code)}</td><td>${esc(x.snippet)}</td></tr>`).join('') || '<tr><td colspan="4">No duplicates detected.</td></tr>'}
            </tbody>
          </table>
        </div>`;
    },

    async loadAuditQueue(filter) {
      const box = document.getElementById('adm-audit-queue');
      if (!box) return;
      box.innerHTML = '<div class="ui-skeleton" style="height:48px"></div>';
      const r = await api(`/api/admin/content/audit?filter=${encodeURIComponent(filter || '')}`);
      const items = r.items || [];
      if (!items.length) {
        box.innerHTML = '<p style="font-size:13px;color:var(--ds-text-muted)">No items match this audit filter.</p>';
        return;
      }
      box.innerHTML = `
        <div class="adm-table-wrap">
          <table class="adm-table">
            <thead><tr><th>ID</th><th>Paper / Ch</th><th>Score</th><th>Issues</th><th>Action</th></tr></thead>
            <tbody>
              ${items.slice(0, 30).map(it => `
                <tr>
                  <td>#${it.id}</td>
                  <td>${esc(it.set_name || '')} / ${esc(it.chapter_code || '')}</td>
                  <td>${it.quality_score}</td>
                  <td style="font-size:12px">${esc((it.issues || []).join(', ') || 'None')}</td>
                  <td>
                    ${it.can_approve
                      ? `<button type="button" class="ui-btn ui-btn--primary" style="min-height:32px;font-size:12px" onclick="adm.modMcq(${it.id}, true)">Approve</button>`
                      : `<span class="ui-badge">Blocked</span>`}
                  </td>
                </tr>`).join('')}
            </tbody>
          </table>
        </div>`;
    },

    async modMcq(id, approve) {
      const reject_reason = approve ? '' : (prompt('Reason for rejection (optional):') || 'Needs revision');
      const r = await api('/api/admin/mcq/approve', { method: 'POST', body: { mcq_id: id, approve, reject_reason } });
      const issueHint = (r.issues && r.issues.length) ? ` (${r.issues.join(', ')})` : '';
      this.toast(r.success ? (approve ? `MCQ #${id} approved.` : `MCQ #${id} rejected.`) : `${r.error || 'Moderation failed.'}${issueHint}`, r.success ? 'success' : 'error');
      this.renderContent(document.getElementById('adm-content'));
    },

    async searchMcqs() {
      const s = document.getElementById('adm-mcq-set')?.value || '';
      const q = document.getElementById('adm-mcq-q')?.value.trim() || '';
      const box = document.getElementById('adm-mcq-results');
      if (!box) return;
      box.innerHTML = '<div class="ui-skeleton" style="height:60px"></div>';
      const r = await api(`/api/admin/mcqs?set=${encodeURIComponent(s)}&q=${encodeURIComponent(q)}&limit=30`);
      const rows = r.data || [];
      this._mcqMap = {};
      rows.forEach(m => { this._mcqMap[m.id] = m; });
      box.innerHTML = rows.map(m => `
        <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;padding:8px 0;border-bottom:1px solid var(--ds-border)">
          <div style="font-size:13px"><strong>#${m.id} (${esc(m.set_name)}/${esc(m.chapter_code)})</strong> <span class="ui-badge">${esc(m.visibility)}</span> ${esc(String(m.question || '').slice(0, 110))}</div>
          <button type="button" class="ui-btn ui-btn--secondary" style="min-height:36px" onclick="adm.openMcqEditor(${m.id})">Edit</button>
        </div>`).join('') || '<div class="ui-empty">No matching MCQs found.</div>';
    },

    openMcqEditor(id) {
      const m = (this._mcqMap || {})[id];
      if (!m) return;
      const modal = document.getElementById('adm-detail-modal');
      const title = document.getElementById('adm-detail-title');
      const body = document.getElementById('adm-detail-body');
      title.textContent = `Edit MCQ #${m.id}`;
      body.innerHTML = `
        <form onsubmit="event.preventDefault(); adm.saveMcqEdit(${m.id})" style="display:flex;flex-direction:column;gap:8px">
          <label style="font-size:12px;font-weight:600">Question</label>
          <textarea id="edm-q" class="adm-input" rows="3">${esc(m.question)}</textarea>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px">
            <div><label style="font-size:12px">Option A</label><input id="edm-a" class="adm-input" style="width:100%" value="${esc(m.option_a)}"></div>
            <div><label style="font-size:12px">Option B</label><input id="edm-b" class="adm-input" style="width:100%" value="${esc(m.option_b)}"></div>
            <div><label style="font-size:12px">Option C</label><input id="edm-c" class="adm-input" style="width:100%" value="${esc(m.option_c)}"></div>
            <div><label style="font-size:12px">Option D</label><input id="edm-d" class="adm-input" style="width:100%" value="${esc(m.option_d)}"></div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <div><label style="font-size:12px">Correct</label><select id="edm-corr" class="adm-select">${['A','B','C','D'].map(k => `<option value="${k}" ${m.correct_option===k?'selected':''}>${k}</option>`).join('')}</select></div>
            <div><label style="font-size:12px">Visibility</label><select id="edm-vis" class="adm-select">${['global','pending_review','rejected'].map(v => `<option value="${v}" ${m.visibility===v?'selected':''}>${v}</option>`).join('')}</select></div>
            <div style="flex:1"><label style="font-size:12px">Section Ref</label><input id="edm-ref" class="adm-input" style="width:100%" value="${esc(m.section_ref || '')}"></div>
          </div>
          <label style="font-size:12px;font-weight:600">Explanation</label>
          <textarea id="edm-exp" class="adm-input" rows="2">${esc(m.explanation || '')}</textarea>
          <label style="font-size:12px;font-weight:600">Exam Tip</label>
          <input id="edm-tip" class="adm-input" value="${esc(m.exam_tip || '')}">
          <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:6px">
            <button type="submit" class="ui-btn ui-btn--primary">Save Changes</button>
          </div>
        </form>`;
      modal.hidden = false;
    },

    async saveMcqEdit(id) {
      const payload = {
        id,
        question: document.getElementById('edm-q').value,
        option_a: document.getElementById('edm-a').value,
        option_b: document.getElementById('edm-b').value,
        option_c: document.getElementById('edm-c').value,
        option_d: document.getElementById('edm-d').value,
        correct_option: document.getElementById('edm-corr').value,
        visibility: document.getElementById('edm-vis').value,
        section_ref: document.getElementById('edm-ref').value,
        explanation: document.getElementById('edm-exp').value,
        exam_tip: document.getElementById('edm-tip').value,
      };
      const r = await api('/api/admin/mcq/update', { method: 'POST', body: payload });
      this.toast(r.success ? `MCQ #${id} updated.` : (r.message || r.error || 'Update failed.'), r.success ? 'success' : 'error');
      if (r.success) {
        document.getElementById('adm-detail-modal').hidden = true;
        this.searchMcqs();
      }
    },

    async toggleSubjectPublish(subjectId, isPublished) {
      const r = await api('/api/admin/subject/publish', { method: 'POST', body: { subject_id: subjectId, is_published: isPublished } });
      this.toast(r.success ? (isPublished ? 'Paper published.' : 'Paper unpublished.') : (r.error || 'Failed to update paper.'), r.success ? 'success' : 'error');
      if (r.success) this.loadTab('content');
    },

    downloadBulkTemplate(fmt) {
      const sample = [{
        set_name: 'A',
        chapter_code: 'A_DIR',
        topic: 'Independent Directors',
        question: 'Sample question text under Section 149 of the Companies Act, 2013?',
        option_a: 'Option A text',
        option_b: 'Option B text',
        option_c: 'Option C text',
        option_d: 'Option D text',
        correct_option: 'B',
        explanation: 'Concise statutory rationale citing Section 149.',
        section_ref: 'Section 149(6)',
        source_tag: 'ICAI BoS Module',
        difficulty: 'medium'
      }];
      let content = '';
      let mime = 'application/json';
      let ext = 'json';
      if (fmt === 'csv') {
        const cols = Object.keys(sample[0]);
        const escCsv = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`;
        content = [cols.join(','), cols.map(c => escCsv(sample[0][c])).join(',')].join('\n');
        mime = 'text/csv';
        ext = 'csv';
      } else {
        content = JSON.stringify(sample, null, 2);
      }
      const blob = new Blob([content], { type: mime });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = `prepledger-mcq-template.${ext}`;
      a.click();
    },

    loadBulkFile(input) {
      const f = input?.files?.[0];
      if (!f) return;
      const reader = new FileReader();
      reader.onload = () => {
        const el = document.getElementById('adm-bulk-raw');
        if (el) el.value = String(reader.result || '');
      };
      reader.readAsText(f);
    },

    _parseBulkRows(raw) {
      const txt = (raw || '').trim();
      if (!txt) return [];
      if (txt.startsWith('[') || txt.startsWith('{')) {
        const parsed = JSON.parse(txt);
        return Array.isArray(parsed) ? parsed : (parsed.mcqs || [parsed]);
      }
      // Simple CSV parser (header row + data rows)
      const lines = txt.split(/\r?\n/).filter(l => l.trim());
      if (lines.length < 2) return [];
      const splitCsv = (line) => {
        const out = []; let cur = ''; let q = false;
        for (let i = 0; i < line.length; i++) {
          const ch = line[i];
          if (ch === '"' && line[i + 1] === '"') { cur += '"'; i++; }
          else if (ch === '"') q = !q;
          else if (ch === ',' && !q) { out.push(cur.trim()); cur = ''; }
          else cur += ch;
        }
        out.push(cur.trim());
        return out;
      };
      const hdr = splitCsv(lines[0]).map(h => h.toLowerCase());
      return lines.slice(1).map(l => {
        const cols = splitCsv(l);
        const obj = {};
        hdr.forEach((h, idx) => { obj[h] = cols[idx] ?? ''; });
        return obj;
      });
    },

    previewBulkImport() {
      const raw = document.getElementById('adm-bulk-raw')?.value || '';
      const box = document.getElementById('adm-bulk-preview');
      const btn = document.getElementById('adm-bulk-upload-btn');
      let rows = [];
      try {
        rows = this._parseBulkRows(raw);
      } catch (e) {
        if (box) box.innerHTML = `<span class="ui-badge ui-badge--danger">Parse error: ${esc(e.message)}</span>`;
        if (btn) btn.disabled = true;
        return;
      }
      const req = ['set_name', 'chapter_code', 'question', 'option_a', 'option_b', 'option_c', 'option_d', 'correct_option'];
      const valid = [];
      const invalid = [];
      rows.forEach((r, idx) => {
        const miss = req.filter(k => !String(r[k] || '').trim());
        const corr = String(r.correct_option || '').trim().toUpperCase();
        if (miss.length) invalid.push(`Row ${idx + 1}: missing ${miss.join(', ')}`);
        else if (!['A', 'B', 'C', 'D'].includes(corr)) invalid.push(`Row ${idx + 1}: invalid correct_option '${corr}'`);
        else valid.push({ ...r, set_name: String(r.set_name).trim().toUpperCase(), correct_option: corr });
      });
      this._validBulkMcqs = valid;
      if (btn) btn.disabled = valid.length === 0;
      if (box) {
        box.innerHTML = `
          <div><span class="ui-badge ui-badge--success">${valid.length} valid</span> <span class="ui-badge ${invalid.length ? 'ui-badge--danger' : ''}">${invalid.length} invalid</span></div>
          ${invalid.length ? `<div style="color:var(--ds-danger);margin-top:6px">${invalid.slice(0, 5).map(esc).join('<br>')}</div>` : ''}`;
      }
    },

    async submitBulkImport() {
      const mcqs = this._validBulkMcqs || [];
      if (!mcqs.length) return;
      const r = await api('/api/v1/mcqs/bulk-upload', { method: 'POST', body: { mcqs } });
      this.toast(r.success ? `Imported ${r.inserted ?? mcqs.length} MCQs.` : (r.error || 'Bulk upload failed.'), r.success ? 'success' : 'error');
      if (r.success) {
        this._validBulkMcqs = [];
        document.getElementById('adm-bulk-raw').value = '';
        document.getElementById('adm-bulk-preview').innerHTML = '';
        document.getElementById('adm-bulk-upload-btn').disabled = true;
      }
    },

    async resolveRep(id, status = 'resolved') {
      const corrected_option = document.getElementById(`adm-rep-opt-${id}`)?.value || '';
      const admin_notes = document.getElementById(`adm-rep-note-${id}`)?.value || '';
      const r = await api('/api/admin/report/resolve', { method: 'POST', body: { report_id: id, status, corrected_option, admin_notes } });
      this.toast(r.success ? `Report #${id} marked ${status}.` : (r.error || 'Resolve failed.'), r.success ? 'success' : 'error');
      this.renderContent(document.getElementById('adm-content'));
    },

    async renderAnalytics(host) {
      const set = this.analyticsSet || 'A';
      const [fn, ia] = await Promise.all([api('/api/admin/analytics/funnel'), api(`/api/v1/admin/item-analysis?set=${encodeURIComponent(set)}`)]);
      const f = fn.data || {};
      const items = ia.data || [];
      const convAttempt = f.signups ? ((f.first_attempt_users / f.signups) * 100).toFixed(1) : '0.0';
      const convMock = f.signups ? ((f.first_mock_users / f.signups) * 100).toFixed(1) : '0.0';
      host.innerHTML = `
        <div class="adm-grid">
          <div class="ui-card"><strong>Signups (non-internal)</strong><div style="font-size:22px">${fmtIN(f.signups ?? 0)}</div></div>
          <div class="ui-card"><strong>First Attempt</strong><div style="font-size:22px">${fmtIN(f.first_attempt_users ?? 0)} <span style="font-size:13px;color:var(--ds-text-muted)">(${convAttempt}%)</span></div></div>
          <div class="ui-card"><strong>First Mock</strong><div style="font-size:22px">${fmtIN(f.first_mock_users ?? 0)} <span style="font-size:13px;color:var(--ds-text-muted)">(${convMock}%)</span></div></div>
        </div>
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:10px">
          <h3 style="margin:0">Item Analysis (Set ${esc(set)}, n &ge; 20 flagged first)</h3>
          <div style="display:flex;gap:6px">
            <button type="button" class="ui-btn ${set === 'A' ? 'ui-btn--primary' : 'ui-btn--secondary'}" onclick="adm.analyticsSet='A'; adm.renderAnalytics(document.getElementById('adm-content'))">Set A</button>
            <button type="button" class="ui-btn ${set === 'B' ? 'ui-btn--primary' : 'ui-btn--secondary'}" onclick="adm.analyticsSet='B'; adm.renderAnalytics(document.getElementById('adm-content'))">Set B</button>
          </div>
        </div>
        ${items.slice(0, 25).map(x => `<div class="ui-card" style="margin-bottom:8px"><strong>#${x.question_id} (${esc(x.chapter_code)})</strong> &middot; n=${fmtIN(x.n)} &middot; p=${x.difficulty_index ?? '-'} ${x.flagged ? `<span class="ui-badge ui-badge--danger">${esc((x.reasons || []).join('; '))}</span>` : '<span class="ui-badge ui-badge--success">OK</span>'}</div>`).join('') || '<div class="ui-empty">No items with sufficient sample yet (requires n &ge; 5 to preview).</div>'}`;
    },

    async renderSystem(host) {
      const hours = this.healthHours || 24;
      const [env, hp] = await Promise.all([api('/api/admin/system/env-check'), api(`/api/admin/system-health?hours=${hours}`)]);
      const chk = env.data || {};
      const flags = env.flags || {};
      const h = hp.data || {};
      host.innerHTML = `
        <div class="ui-card" style="margin-bottom:14px">
          <h3 style="margin-top:0">Environment Checklist (Configured / Missing)</h3>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            ${Object.entries(chk).map(([k, v]) => `<span class="ui-badge ${v ? 'ui-badge--success' : 'ui-badge--danger'}">${esc(k)}: ${v ? 'Set' : 'Missing'}</span>`).join('')}
          </div>
        </div>
        <div class="ui-card" style="margin-bottom:14px">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px">
            <h3 style="margin:0">System Health (${hours}h)</h3>
            <div style="display:flex;gap:6px">
              <button type="button" class="ui-btn ${hours === 24 ? 'ui-btn--primary' : 'ui-btn--secondary'}" onclick="adm.healthHours=24; adm.renderSystem(document.getElementById('adm-content'))">24h</button>
              <button type="button" class="ui-btn ${hours === 168 ? 'ui-btn--primary' : 'ui-btn--secondary'}" onclick="adm.healthHours=168; adm.renderSystem(document.getElementById('adm-content'))">7d</button>
            </div>
          </div>
          <div>${fmtIN(h.total_requests ?? 0)} requests &middot; p50 ${h.p50_ms ?? 0}ms &middot; p95 ${h.p95_ms ?? 0}ms &middot; p99 ${h.p99_ms ?? 0}ms &middot; Errors ${((h.error_rate || 0) * 100).toFixed(2)}% &middot; Cache hit ${((h.cache_hit_rate || 0) * 100).toFixed(1)}%</div>
        </div>
        <div class="ui-card" style="margin-bottom:14px">
          <h3 style="margin-top:0">Controls</h3>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <button type="button" class="ui-btn ui-btn--secondary" onclick="adm.clearCache()">Clear Cache</button>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="adm.downloadBackup()">Download DB Backup</button>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="adm.toggleFlag('maintenance_mode', '${flags.maintenance_mode === '1' ? '0' : '1'}')">Maintenance Mode: ${flags.maintenance_mode === '1' ? 'ON' : 'OFF'}</button>
          </div>
        </div>`;
    },

    async clearCache() {
      const r = await api('/api/admin/cache/clear', { method: 'POST', body: {} });
      this.toast(r.success ? (r.message || 'Server cache cleared.') : (r.error || 'Failed to clear cache.'), r.success ? 'success' : 'error');
    },

    async downloadBackup() {
      const res = await fetch('/api/admin/backup', { credentials: 'same-origin' });
      if (res.status === 403) {
        const d = await res.json().catch(() => ({}));
        if (d.step_up_required) {
          const ok = await this.requestStepUp();
          if (ok) return this.downloadBackup();
        }
        this.toast(d.error || 'Permission denied.', 'error');
        return;
      }
      if (!res.ok) {
        this.toast(`Backup failed (HTTP ${res.status}).`, 'error');
        return;
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `spom_backup_${new Date().toISOString().slice(0, 10)}.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      this.toast('Backup downloaded.', 'success');
    },

    async toggleFlag(key, value) {
      const r = await api('/api/admin/flags', { method: 'POST', body: { key, value } });
      this.toast(r.success ? `Flag ${key} updated.` : (r.error || 'Flag update failed.'), r.success ? 'success' : 'error');
      this.renderSystem(document.getElementById('adm-content'));
    },

    async renderAudit(host) {
      const f = this.auditFilters;
      const qs = new URLSearchParams({
        actor: f.actor || '',
        action: f.action || '',
        target: f.target || '',
        from: f.from || '',
        to: f.to || '',
        limit: '100',
      }).toString();
      const d = await api(`/api/admin/audit?${qs}`);
      const rows = d.data || [];
      host.innerHTML = `
        <form class="adm-filter-bar" onsubmit="event.preventDefault(); adm.applyAuditFilters()">
          <input id="adm-aud-actor" class="adm-input" value="${esc(f.actor)}" placeholder="Actor handle...">
          <input id="adm-aud-action" class="adm-input" value="${esc(f.action)}" placeholder="Action (e.g. user.suspend)">
          <input id="adm-aud-target" class="adm-input" value="${esc(f.target)}" placeholder="Target ID...">
          <button type="submit" class="ui-btn ui-btn--primary">Filter</button>
          <a class="ui-btn ui-btn--secondary" href="/api/admin/audit?${qs}&format=csv">Export CSV</a>
        </form>
        <div class="adm-table-wrap ui-card">
          <table class="adm-table">
            <thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Target</th><th>Reason</th></tr></thead>
            <tbody>
              ${rows.map(r => `<tr><td>${esc(String(r.created_at || '').slice(0, 19))}</td><td>${esc(r.actor_handle || '-')}</td><td>${esc(r.action)}</td><td>${esc(r.target_type || '')}:${esc(r.target_id || '')}</td><td>${esc(r.reason || '')}</td></tr>`).join('') || '<tr><td colspan="5">No audit entries match these filters.</td></tr>'}
            </tbody>
          </table>
        </div>`;
    },

    applyAuditFilters() {
      this.auditFilters = {
        actor: document.getElementById('adm-aud-actor')?.value.trim() || '',
        action: document.getElementById('adm-aud-action')?.value.trim() || '',
        target: document.getElementById('adm-aud-target')?.value.trim() || '',
        from: '',
        to: '',
      };
      this.renderAudit(document.getElementById('adm-content'));
    },
  };

  window.adm = adm;
  document.addEventListener('click', (e) => {
    if (!e.target.closest('.adm-kebab-wrap')) adm.closeUserMenus();
  });
  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') adm.closeUserMenus();
  });
  adm.init();
})();
