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
        <div class="adm-table-wrap ui-card">
          <table class="adm-table">
            <thead><tr><th>Handle / ID</th><th>Role</th><th>Plan</th><th>Internal</th><th>Attempts</th><th>Actions</th></tr></thead>
            <tbody>
              ${rows.map(u => {
                const uid = esc(u.user_id);
                const role = (u.role || 'user').toLowerCase();
                const plan = (u.plan_code || 'free').toLowerCase();
                return `
                <tr>
                  <td>
                    <strong>@${esc(u.handle || u.user_id)}</strong>
                    ${u.is_suspended ? '<span class="ui-badge ui-badge--danger">Suspended</span>' : ''}
                    <br><span style="color:var(--ds-text-muted);font-size:12px">${esc(u.email || u.user_id)} &middot; ${esc(u.auth_type || 'guest')}</span>
                  </td>
                  <td>
                    ${isOwner ? `
                      <select class="adm-select" style="min-height:36px;padding:4px 8px" onchange="adm.changeRole('${uid}', this.value, '${esc(role)}', this)">
                        <option value="user" ${role === 'user' ? 'selected' : ''}>user</option>
                        <option value="admin" ${role === 'admin' ? 'selected' : ''}>admin</option>
                        <option value="owner" ${role === 'owner' ? 'selected' : ''}>owner</option>
                      </select>` : esc(role)}
                  </td>
                  <td>
                    <select class="adm-select" style="min-height:36px;padding:4px 8px" onchange="adm.changePlan('${uid}', this.value, '${esc(plan)}', this)">
                      <option value="free" ${plan === 'free' ? 'selected' : ''}>free</option>
                      <option value="pro" ${plan === 'pro' ? 'selected' : ''}>pro</option>
                    </select>
                  </td>
                  <td>${u.is_internal ? 'Yes' : 'No'}</td>
                  <td>${fmtIN(u.attempts_count)}</td>
                  <td style="display:flex;gap:6px;flex-wrap:wrap">
                    <button type="button" class="ui-btn ui-btn--secondary" style="min-height:36px" onclick="adm.toggleInternal('${uid}', ${!u.is_internal})">${u.is_internal ? 'Unmark Test' : 'Mark Test'}</button>
                    <button type="button" class="ui-btn ui-btn--secondary" style="min-height:36px" onclick="adm.forceLogout('${uid}')">Force Logout</button>
                    <button type="button" class="ui-btn ui-btn--secondary" style="min-height:36px" onclick="adm.forceReset('${uid}')">Force Reset</button>
                    <button type="button" class="ui-btn ui-btn--danger" style="min-height:36px" onclick="adm.suspendUser('${uid}', ${!u.is_suspended})">${u.is_suspended ? 'Reactivate' : 'Suspend'}</button>
                    <button type="button" class="ui-btn ui-btn--danger" style="min-height:36px" onclick="adm.deleteUser('${uid}')">Delete</button>
                  </td>
                </tr>`;
              }).join('') || '<tr><td colspan="6">No matching users found.</td></tr>'}
            </tbody>
          </table>
        </div>
        <div style="display:flex;justify-content:space-between;align-items:center;margin-top:12px">
          <button type="button" class="ui-btn ui-btn--secondary" ${this.userOffset <= 0 ? 'disabled' : ''} onclick="adm.renderUsers(document.getElementById('adm-content'), adm.userSearch, Math.max(0, adm.userOffset - adm.userLimit))">&larr; Prev</button>
          <span style="font-size:13px;color:var(--ds-text-muted)">Showing ${rows.length ? this.userOffset + 1 : 0}&ndash;${this.userOffset + rows.length}</span>
          <button type="button" class="ui-btn ui-btn--secondary" ${rows.length < this.userLimit ? 'disabled' : ''} onclick="adm.renderUsers(document.getElementById('adm-content'), adm.userSearch, adm.userOffset + adm.userLimit)">Next &rarr;</button>
        </div>`;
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

    async renderContent(host) {
      const ov = await api('/api/admin/overview');
      const a = ov.data || {};
      const pending = a.pending_mcqs || [];
      const reports = a.open_reports || [];
      const dups = a.duplicate_mcqs || [];
      host.innerHTML = `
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

    async modMcq(id, approve) {
      const reject_reason = approve ? '' : (prompt('Reason for rejection (optional):') || 'Needs revision');
      const r = await api('/api/admin/mcq/approve', { method: 'POST', body: { mcq_id: id, approve, reject_reason } });
      this.toast(r.success ? (approve ? `MCQ #${id} approved.` : `MCQ #${id} rejected.`) : (r.error || 'Moderation failed.'), r.success ? 'success' : 'error');
      this.renderContent(document.getElementById('adm-content'));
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
  adm.init();
})();
