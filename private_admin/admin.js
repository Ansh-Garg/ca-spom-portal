/* PrepLedger Admin Console (private_admin/admin.js) — XSS-safe, mobile-first, RBAC + step-up aware */
(function () {
  function esc(v) {
    return String(v ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function fmtDate(v) {
    if (!v) return '—';
    try {
      const d = new Date(String(v).replace(' ', 'T') + (String(v).includes('Z') || String(v).includes('+') ? '' : 'Z'));
      if (Number.isNaN(d.getTime())) return String(v).slice(0, 16);
      return d.toLocaleString('en-IN', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
    } catch (e) {
      return String(v).slice(0, 16);
    }
  }

  function fmtBytes(n) {
    const num = Number(n || 0);
    if (num < 1024) return `${num} B`;
    if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} KB`;
    return `${(num / (1024 * 1024)).toFixed(2)} MB`;
  }

  function getCookie(name) {
    const m = document.cookie.match(new RegExp('(?:^|; )' + name + '=([^;]*)'));
    return m ? decodeURIComponent(m[1]) : '';
  }

  let _csrf = '';
  let _stepUpResolve = null;

  async function api(url, opts = {}) {
    const method = (opts.method || 'GET').toUpperCase();
    const headers = Object.assign({}, opts.headers || {});
    if (!_csrf) _csrf = getCookie('pl_csrf');
    if (method !== 'GET' && _csrf) headers['X-CSRF-Token'] = _csrf;
    let body = opts.body;
    if (body && typeof body === 'object' && !(body instanceof FormData)) {
      headers['Content-Type'] = 'application/json';
      body = JSON.stringify(body);
    }
    const res = await fetch(url, { method, headers, body, credentials: 'same-origin' });
    const data = await res.json().catch(() => ({ success: false, error: `HTTP ${res.status}` }));
    if (res.status === 403 && data.step_up_required && !opts._retried) {
      const ok = await window.adm.promptStepUp();
      if (!ok) return data;
      return api(url, Object.assign({}, opts, { _retried: true }));
    }
    if (res.status === 403 && data.error === 'password_reset_required') {
      window.adm.openPasswordModal(true);
    }
    return data;
  }

  const TITLES = {
    overview: 'Overview',
    users: 'Users',
    content: 'Content & Reports',
    security: 'Security',
    backups: 'Backups',
    health: 'Health',
    analytics: 'Analytics',
    system: 'System & Flags',
    audit: 'Audit Log',
  };

  window.adm = {
    section: 'overview',
    actor: null,
    userPage: 0,
    userLimit: 25,
    userFilters: { q: '', role: '', status: '', plan: '', auth_type: '', internal: '', sort: 'created_desc' },
    _mcqMap: {},

    async init() {
      const me = await api('/api/user/me');
      if (!me || !me.authenticated || !me.profile) {
        location.href = '/login';
        return;
      }
      _csrf = me.csrf_token || getCookie('pl_csrf');
      this.actor = me.profile;
      const badge = document.getElementById('adm-actor-badge');
      if (badge) badge.textContent = `@${me.profile.handle || me.profile.user_id} (${me.profile.role || 'user'})`;
      if (me.profile.must_reset_password) {
        this.openPasswordModal(true);
        return;
      }
      await this.show('overview');
    },

    openPasswordModal(forced = false) {
      const modal = document.getElementById('adm-pw-modal');
      const title = document.getElementById('adm-pw-title');
      const sub = document.getElementById('adm-pw-sub');
      const cancel = document.getElementById('adm-pw-cancel');
      const err = document.getElementById('adm-pw-err');
      const p1 = document.getElementById('adm-pw-new');
      const p2 = document.getElementById('adm-pw-confirm');
      if (title) title.textContent = forced ? 'Password Reset Required' : 'Change Password';
      if (sub) sub.textContent = forced ? 'You must set a new password before continuing in the Admin Console.' : 'Enter a new strong password (at least 8 characters).';
      if (cancel) cancel.style.display = forced ? 'none' : 'inline-flex';
      if (err) err.style.display = 'none';
      if (p1) p1.value = '';
      if (p2) p2.value = '';
      if (modal) modal.hidden = false;
      if (p1) setTimeout(() => p1.focus(), 50);
    },

    closePasswordModal() {
      const modal = document.getElementById('adm-pw-modal');
      if (modal) modal.hidden = true;
    },

    async submitPasswordReset() {
      const p1 = document.getElementById('adm-pw-new')?.value.trim() || '';
      const p2 = document.getElementById('adm-pw-confirm')?.value.trim() || '';
      const err = document.getElementById('adm-pw-err');
      const btn = document.getElementById('adm-pw-submit');
      if (err) err.style.display = 'none';
      if (p1.length < 8) { if (err) { err.textContent = 'Password must be at least 8 characters.'; err.style.display = 'block'; } return; }
      if (p1 !== p2) { if (err) { err.textContent = 'Passwords do not match.'; err.style.display = 'block'; } return; }
      if (btn) btn.disabled = true;
      try {
        const res = await fetch('/api/auth/set-password', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': _csrf },
          credentials: 'same-origin',
          body: JSON.stringify({ password: p1 }),
        });
        const d = await res.json().catch(() => ({}));
        if (res.ok && d.success) {
          if (d.csrf_token) _csrf = d.csrf_token;
          if (this.actor) this.actor.must_reset_password = false;
          this.closePasswordModal();
          this.toast('Password updated successfully.', 'success');
          await this.show(this.section || 'overview');
        } else if (err) {
          err.textContent = d.error || 'Could not update password.';
          err.style.display = 'block';
        }
      } finally {
        if (btn) btn.disabled = false;
      }
    },

    toast(msg, kind = 'success') {
      const host = document.getElementById('adm-toast-region');
      if (!host) return;
      const el = document.createElement('div');
      el.className = `adm-toast adm-toast--${kind === 'error' ? 'error' : 'success'}`;
      el.textContent = msg;
      host.prepend(el);
      setTimeout(() => el.remove(), 4500);
    },

    promptStepUp() {
      return new Promise((resolve) => {
        _stepUpResolve = resolve;
        const modal = document.getElementById('adm-stepup-modal');
        const err = document.getElementById('adm-stepup-err');
        const pw = document.getElementById('adm-stepup-pw');
        const totp = document.getElementById('adm-stepup-totp');
        if (err) err.style.display = 'none';
        if (pw) pw.value = '';
        if (totp) totp.value = '';
        if (modal) modal.hidden = false;
        if (pw) setTimeout(() => pw.focus(), 50);
      });
    },

    cancelStepUp() {
      const modal = document.getElementById('adm-stepup-modal');
      if (modal) modal.hidden = true;
      if (_stepUpResolve) { const r = _stepUpResolve; _stepUpResolve = null; r(false); }
    },

    async submitStepUp() {
      const pw = document.getElementById('adm-stepup-pw')?.value || '';
      const totp_code = document.getElementById('adm-stepup-totp')?.value.trim() || '';
      const err = document.getElementById('adm-stepup-err');
      const r = await fetch('/api/auth/step-up', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': _csrf },
        credentials: 'same-origin',
        body: JSON.stringify({ password: pw, totp_code }),
      });
      const d = await r.json().catch(() => ({}));
      if (r.ok && d.success) {
        document.getElementById('adm-stepup-modal').hidden = true;
        if (_stepUpResolve) { const fn = _stepUpResolve; _stepUpResolve = null; fn(true); }
      } else if (err) {
        err.textContent = d.error || 'Verification failed.';
        err.style.display = 'block';
      }
    },

    async switchToStudent() {
      await api('/api/user/view-mode', { method: 'POST', body: { view_mode: 'student' } });
      location.href = '/';
    },

    async show(sec) {
      this.section = sec;
      document.getElementById('adm-sidebar')?.classList.remove('open');
      document.querySelectorAll('.adm-nav-btn').forEach((b) => b.classList.toggle('active', b.dataset.sec === sec));
      const title = document.getElementById('adm-page-title');
      if (title) title.textContent = TITLES[sec] || 'Overview';
      const host = document.getElementById('adm-content');
      if (!host) return;
      host.innerHTML = '<div class="ui-skeleton" style="height:140px"></div>';
      try {
        if (sec === 'overview') return await this.renderOverview(host);
        if (sec === 'users') return await this.renderUsers(host);
        if (sec === 'content') return await this.renderContent(host);
        if (sec === 'security') return await this.renderSecurity(host);
        if (sec === 'backups') return await this.renderBackups(host);
        if (sec === 'health') return await this.renderHealth(host);
        if (sec === 'analytics') return await this.renderAnalytics(host);
        if (sec === 'system') return await this.renderSystem(host);
        if (sec === 'audit') return await this.renderAudit(host);
      } catch (e) {
        host.innerHTML = `<div class="ui-card adm-err">Failed to load ${esc(sec)}. Please retry.</div>`;
      }
    },

    async renderOverview(host) {
      const [ov, audRes, secRes, bkpRes, hRes] = await Promise.all([
        api('/api/admin/overview'),
        api('/api/admin/content/audit'),
        api('/api/admin/security'),
        api('/api/admin/backups'),
        api('/api/admin/system-health'),
      ]);
      const d = ov.data || {};
      const s = audRes.summary || {};
      const sec = secRes.data || {};
      const bkp = bkpRes.data || {};
      const h = hRes.data || {};
      const recentAudit = d.recent_audit || [];
      const openReps = (d.open_reports || []).length;
      const pendingMcqs = (d.pending_mcqs || []).length;
      const dupCnt = (d.duplicate_mcqs || []).length;
      const failedCnt = (sec.failed_logins || []).length;
      const bkpAge = bkp.age_hours === null || bkp.age_hours === undefined ? 'Never' : `${bkp.age_hours}h ago`;

      host.innerHTML = `
        <div class="adm-grid">
          <div class="adm-kpi"><div class="adm-kpi-val">${esc(d.total_users ?? d.users_count ?? 0)}</div><div class="adm-kpi-lbl">Total Users</div><div class="adm-kpi-sub">7d signups: ${esc(d.signups_7d ?? 0)}</div></div>
          <div class="adm-kpi"><div class="adm-kpi-val">${esc(d.active_users_7d ?? 0)}</div><div class="adm-kpi-lbl">Active (7d)</div><div class="adm-kpi-sub">Mocks 7d: ${esc(d.mocks_7d ?? 0)}</div></div>
          <div class="adm-kpi"><div class="adm-kpi-val">${esc(s.total ?? 0)}</div><div class="adm-kpi-lbl">MCQs Audited</div><div class="adm-kpi-sub">Quality: ${esc(s.avg_quality_score ?? 0)}/100</div></div>
          <div class="adm-kpi"><div class="adm-kpi-val">${esc(s.approvable ?? 0)}</div><div class="adm-kpi-lbl">Approvable MCQs</div><div class="adm-kpi-sub">${esc(s.missing_distractors_count ?? 0)} missing distractors</div></div>
        </div>
        <div class="adm-grid-2">
          <div class="ui-card" style="padding:16px">
            <h3 style="margin:0 0 8px;font-size:16px">Needs Attention</h3>
            <div class="adm-attn-item"><span>Open question reports</span><button type="button" class="ui-btn ui-btn--secondary adm-ctl" onclick="adm.show('content')">${openReps}</button></div>
            <div class="adm-attn-item"><span>Pending user MCQs</span><button type="button" class="ui-btn ui-btn--secondary adm-ctl" onclick="adm.show('content')">${pendingMcqs}</button></div>
            <div class="adm-attn-item"><span>Potential duplicate questions</span><span class="adm-badge ${dupCnt ? 'adm-badge--warn' : 'adm-badge--ok'}">${dupCnt}</span></div>
            <div class="adm-attn-item"><span>Recent failed logins</span><button type="button" class="ui-btn ui-btn--secondary adm-ctl" onclick="adm.show('security')">${failedCnt}</button></div>
            <div class="adm-attn-item"><span>Last backup</span><button type="button" class="ui-btn ui-btn--secondary adm-ctl" onclick="adm.show('backups')">${esc(bkpAge)}</button></div>
            <div class="adm-attn-item"><span>Slow queries (&gt;100ms)</span><button type="button" class="ui-btn ui-btn--secondary adm-ctl" onclick="adm.show('health')">${esc((h.slow_queries || []).length)}</button></div>
          </div>
          <div class="ui-card" style="padding:16px">
            <h3 style="margin:0 0 8px;font-size:16px">Content Quality Gates</h3>
            <div class="adm-attn-item"><span>Approved</span><span class="adm-badge adm-badge--ok">${esc(s.by_status?.approved ?? 0)}</span></div>
            <div class="adm-attn-item"><span>Needs Review (incl. legacy Reviewed)</span><span class="adm-badge adm-badge--warn">${esc(s.by_status?.needs_review ?? 0)}</span></div>
            <div class="adm-attn-item"><span>Missing distractor reasons</span><span class="adm-badge adm-badge--danger">${esc(s.missing_distractors_count ?? 0)}</span></div>
            <div class="adm-attn-item"><span>Short explanations (&lt;40 chars)</span><span class="adm-badge adm-badge--warn">${esc(s.short_explanation_count ?? 0)}</span></div>
            <div class="adm-attn-item"><span>Unmapped chapter_id</span><span class="adm-badge ${s.missing_chapter_map_count ? 'adm-badge--danger' : 'adm-badge--ok'}">${esc(s.missing_chapter_map_count ?? 0)}</span></div>
            <div class="adm-attn-item"><span>Missing source/section ref</span><span class="adm-badge">${esc(s.missing_source_ref_count ?? 0)}</span></div>
          </div>
        </div>
        <div class="ui-card" style="padding:16px">
          <h3 style="margin:0 0 10px;font-size:16px">Recent Audit Activity</h3>
          <div class="adm-table-wrap">
            <table class="adm-table">
              <thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Target</th><th>Reason</th></tr></thead>
              <tbody>
                ${recentAudit.slice(0, 12).map((a) => `
                  <tr>
                    <td data-label="Time">${esc(fmtDate(a.created_at))}</td>
                    <td data-label="Actor">@${esc(a.actor_handle || '—')}</td>
                    <td data-label="Action"><code>${esc(a.action)}</code></td>
                    <td data-label="Target">${esc(a.target_type || '')} ${esc(a.target_id || '')}</td>
                    <td data-label="Reason">${esc(a.reason || '—')}</td>
                  </tr>`).join('') || '<tr><td colspan="5">No audit events recorded yet.</td></tr>'}
              </tbody>
            </table>
          </div>
        </div>`;
    },

    async renderUsers(host) {
      const f = this.userFilters;
      const params = new URLSearchParams({
        q: f.q, role: f.role, status: f.status, plan: f.plan,
        auth_type: f.auth_type, internal: f.internal, sort: f.sort,
        limit: String(this.userLimit), offset: String(this.userPage * this.userLimit),
      });
      const r = await api(`/api/admin/users?${params.toString()}`);
      const rows = r.data || [];
      const total = Number(r.total ?? rows.length);
      const totalPages = Math.max(1, Math.ceil(total / this.userLimit));
      const actorRole = (this.actor?.role || 'user').toLowerCase();

      host.innerHTML = `
        <div class="ui-card" style="padding:14px;margin-bottom:14px">
          <form class="adm-filter-bar" onsubmit="event.preventDefault(); adm.applyUserFilters()">
            <input id="u-q" class="adm-input" style="flex:1;min-width:180px" value="${esc(f.q)}" placeholder="Search name, @handle, email, ID" aria-label="Search users">
            <select id="u-role" class="adm-select" aria-label="Filter by role">
              <option value="">All roles</option>
              <option value="user" ${f.role === 'user' ? 'selected' : ''}>User</option>
              <option value="admin" ${f.role === 'admin' ? 'selected' : ''}>Admin</option>
              <option value="owner" ${f.role === 'owner' ? 'selected' : ''}>Owner</option>
            </select>
            <select id="u-status" class="adm-select" aria-label="Filter by status">
              <option value="">All statuses</option>
              <option value="active" ${f.status === 'active' ? 'selected' : ''}>Active</option>
              <option value="suspended" ${f.status === 'suspended' ? 'selected' : ''}>Suspended</option>
              <option value="reset_required" ${f.status === 'reset_required' ? 'selected' : ''}>Reset required</option>
            </select>
            <select id="u-auth" class="adm-select" aria-label="Filter by sign-in method">
              <option value="">All auth</option>
              <option value="guest" ${f.auth_type === 'guest' ? 'selected' : ''}>Guest</option>
              <option value="google" ${f.auth_type === 'google' ? 'selected' : ''}>Google</option>
              <option value="both" ${f.auth_type === 'both' ? 'selected' : ''}>Both</option>
            </select>
            <select id="u-int" class="adm-select" aria-label="Filter internal accounts">
              <option value="">All accounts</option>
              <option value="0" ${f.internal === '0' ? 'selected' : ''}>Students only</option>
              <option value="1" ${f.internal === '1' ? 'selected' : ''}>Internal only</option>
            </select>
            <select id="u-sort" class="adm-select" aria-label="Sort users">
              <option value="created_desc" ${f.sort === 'created_desc' ? 'selected' : ''}>Newest</option>
              <option value="login_desc" ${f.sort === 'login_desc' ? 'selected' : ''}>Last login</option>
              <option value="attempts_desc" ${f.sort === 'attempts_desc' ? 'selected' : ''}>Most active</option>
              <option value="handle_asc" ${f.sort === 'handle_asc' ? 'selected' : ''}>Handle A–Z</option>
            </select>
            <button type="submit" class="ui-btn ui-btn--primary adm-ctl">Apply</button>
            <a class="ui-btn ui-btn--secondary adm-ctl" style="text-decoration:none;display:inline-flex;align-items:center" href="/api/admin/users?${params.toString()}&format=csv">CSV</a>
          </form>
        </div>
        <div class="ui-card" style="padding:14px">
          <div class="adm-table-wrap">
            <table class="adm-table">
              <thead><tr><th>Name</th><th>Handle</th><th>Role &amp; Badges</th><th>Last Login</th><th>Activity</th><th>Actions</th></tr></thead>
              <tbody>
                ${rows.map((u) => {
                  const badges = [];
                  if (u.is_suspended) badges.push('<span class="adm-badge adm-badge--danger">Suspended</span>');
                  if (u.must_reset_password) badges.push('<span class="adm-badge adm-badge--warn">Reset</span>');
                  if (u.totp_enabled) badges.push('<span class="adm-badge adm-badge--ok">2FA</span>');
                  if (u.google_linked) badges.push('<span class="adm-badge">Google</span>');
                  if (u.is_internal) badges.push('<span class="adm-badge">Internal</span>');
                  return `
                  <tr>
                    <td data-label="Name"><strong>${esc(u.display_name || '—')}</strong></td>
                    <td data-label="Handle">@${esc(u.handle || u.user_id)}</td>
                    <td data-label="Role">${esc(u.role || 'user')} ${badges.join('')}</td>
                    <td data-label="Last login">${esc(fmtDate(u.last_login_at))}</td>
                    <td data-label="Activity">${u.attempts_count || 0} Qs · ${u.mocks_count || 0} mocks</td>
                    <td data-label="Actions">
                      <button type="button" class="ui-btn ui-btn--secondary adm-ctl" aria-label="Open actions for ${esc(u.handle || u.user_id)}" onclick="adm.openUserActions('${esc(u.user_id)}','${esc(u.handle || u.user_id)}','${esc(u.role || 'user')}',${u.is_suspended ? 1 : 0},${u.is_internal ? 1 : 0})">Actions</button>
                    </td>
                  </tr>`;
                }).join('') || '<tr><td colspan="6">No users match these filters.</td></tr>'}
              </tbody>
            </table>
          </div>
          <div class="adm-pager">
            <span>Showing ${rows.length} of ${total} users (page ${this.userPage + 1}/${totalPages})</span>
            <div style="display:flex;gap:8px">
              <button type="button" class="ui-btn ui-btn--secondary adm-ctl" ${this.userPage <= 0 ? 'disabled' : ''} onclick="adm.userPage--; adm.renderUsers(document.getElementById('adm-content'))">Previous</button>
              <button type="button" class="ui-btn ui-btn--secondary adm-ctl" ${this.userPage + 1 >= totalPages ? 'disabled' : ''} onclick="adm.userPage++; adm.renderUsers(document.getElementById('adm-content'))">Next</button>
            </div>
          </div>
        </div>
        ${actorRole === 'owner' ? '<p class="adm-muted-sm" style="margin-top:8px">Role changes require a reason and step-up verification.</p>' : ''}`;
    },

    applyUserFilters() {
      this.userPage = 0;
      this.userFilters = {
        q: document.getElementById('u-q')?.value.trim() || '',
        role: document.getElementById('u-role')?.value || '',
        status: document.getElementById('u-status')?.value || '',
        auth_type: document.getElementById('u-auth')?.value || '',
        internal: document.getElementById('u-int')?.value || '',
        sort: document.getElementById('u-sort')?.value || 'created_desc',
        plan: '',
      };
      this.renderUsers(document.getElementById('adm-content'));
    },

    openUserActions(uid, handle, role, isSusp, isInt) {
      const sheet = document.getElementById('adm-sheet-backdrop');
      const body = document.getElementById('adm-sheet-body');
      const title = document.getElementById('adm-sheet-title');
      if (!sheet || !body) return;
      if (title) title.textContent = `@${handle} (${role})`;
      const isOwner = (this.actor?.role || '').toLowerCase() === 'owner';
      const self = uid === this.actor?.user_id;
      const btns = [
        `<button type="button" class="ui-btn ui-btn--secondary adm-btn-full" onclick="document.getElementById('adm-sheet-backdrop').hidden=true; adm.openUserDetail('${esc(uid)}')">View details &amp; sessions</button>`,
      ];
      if (!self) {
        if (isOwner) {
          btns.push(`<button type="button" class="ui-btn ui-btn--secondary adm-btn-full" onclick="document.getElementById('adm-sheet-backdrop').hidden=true; adm.changeRole('${esc(uid)}','${esc(role)}')">Change role</button>`);
        }
        btns.push(`<button type="button" class="ui-btn ui-btn--secondary adm-btn-full" onclick="adm.userAction('/api/admin/user/internal',{target_user_id:'${esc(uid)}',is_internal:${!isInt}},'Updated internal flag')">${isInt ? 'Remove internal flag' : 'Mark internal'}</button>`);
        btns.push(`<button type="button" class="ui-btn ui-btn--secondary adm-btn-full" onclick="adm.userAction('/api/admin/user/force-logout',{target_user_id:'${esc(uid)}'},'Sessions revoked')">Force logout</button>`);
        btns.push(`<button type="button" class="ui-btn ui-btn--secondary adm-btn-full" onclick="adm.userAction('/api/admin/user/force-reset',{target_user_id:'${esc(uid)}'},'Password reset required on next login')">Force password reset</button>`);
        btns.push(`<button type="button" class="ui-btn ${isSusp ? 'ui-btn--primary' : 'ui-btn--danger'} adm-btn-full" onclick="adm.toggleSuspend('${esc(uid)}',${!isSusp})">${isSusp ? 'Reactivate user' : 'Suspend user'}</button>`);
        btns.push(`<button type="button" class="ui-btn ui-btn--danger adm-btn-full" onclick="adm.deleteUser('${esc(uid)}','${esc(handle)}')">Delete user</button>`);
      } else {
        btns.push('<p class="adm-muted-sm">Use Settings to delete your own account.</p>');
      }
      body.innerHTML = btns.join('');
      sheet.hidden = false;
    },

    async userAction(url, body, okMsg) {
      document.getElementById('adm-sheet-backdrop').hidden = true;
      const r = await api(url, { method: 'POST', body });
      this.toast(r.success ? okMsg : (r.error || r.message || 'Action failed.'), r.success ? 'success' : 'error');
      this.renderUsers(document.getElementById('adm-content'));
    },

    async toggleSuspend(uid, suspend) {
      const reason = suspend ? (prompt('Reason for suspension:') || '').trim() : 'Reactivated by admin';
      if (suspend && reason.length < 3) { this.toast('Enter a short reason.', 'error'); return; }
      await this.userAction('/api/admin/user/suspend', { target_user_id: uid, suspend, reason }, suspend ? 'User suspended.' : 'User reactivated.');
    },

    async changeRole(uid, currentRole) {
      const next = (prompt(`Enter new role (user / admin / owner). Current: ${currentRole}`, currentRole) || '').trim().toLowerCase();
      if (!next || !['user', 'admin', 'owner'].includes(next)) { this.toast('Invalid role.', 'error'); return; }
      const reason = (prompt('Reason for role change (required):') || '').trim();
      if (reason.length < 5) { this.toast('Enter a reason of at least 5 characters.', 'error'); return; }
      await this.userAction('/api/admin/user/role', { target_user_id: uid, role: next, reason }, 'Role updated.');
    },

    async deleteUser(uid, handle) {
      document.getElementById('adm-sheet-backdrop').hidden = true;
      const typed = (prompt(`Type ${handle} to permanently delete this account:`) || '').trim();
      if (typed !== handle) { this.toast('Deletion cancelled: handle did not match.', 'error'); return; }
      const reason = (prompt('Reason for deletion:') || 'Admin deletion').trim();
      const r = await api('/api/admin/user/delete', { method: 'POST', body: { target_user_id: uid, reason } });
      this.toast(r.success ? 'User deleted.' : (r.error || 'Delete failed.'), r.success ? 'success' : 'error');
      this.renderUsers(document.getElementById('adm-content'));
    },

    async openUserDetail(uid) {
      const modal = document.getElementById('adm-detail-modal');
      const body = document.getElementById('adm-detail-body');
      const title = document.getElementById('adm-detail-title');
      if (!modal || !body) return;
      body.innerHTML = '<div class="ui-skeleton" style="height:120px"></div>';
      modal.hidden = false;
      const r = await api(`/api/admin/user/detail?user_id=${encodeURIComponent(uid)}`);
      if (!r.success || !r.data) { body.innerHTML = '<p class="adm-err">Could not load user detail.</p>'; return; }
      const d = r.data;
      const p = d.profile || {};
      if (title) title.textContent = `${p.display_name || 'User'} (@${p.handle || uid})`;
      const sessions = d.sessions || [];
      const identities = d.identities || [];
      const audits = d.audits || [];
      body.innerHTML = `
        <p class="adm-muted-sm">Email: ${esc(p.email || '—')} · Role: ${esc(p.role || 'user')} · Created: ${esc(fmtDate(p.created_at))}</p>
        <h4>Sign-in methods (${identities.length})</h4>
        <div>${identities.map((i) => `<span class="adm-badge">${esc(i.provider)}${i.email ? ` (${esc(i.email)})` : ''}</span>`).join('') || '<span class="adm-muted-sm">Legacy credentials</span>'}</div>
        <h4 style="margin-top:14px">Sessions (${sessions.length})</h4>
        <div class="adm-table-wrap">
          <table class="adm-table">
            <thead><tr><th>IP</th><th>Created</th><th>Expires</th><th>Action</th></tr></thead>
            <tbody>
              ${sessions.map((s) => `
                <tr>
                  <td data-label="IP">${esc(s.ip_address || '—')}</td>
                  <td data-label="Created">${esc(fmtDate(s.created_at))}</td>
                  <td data-label="Expires">${esc(fmtDate(s.expires_at))}</td>
                  <td data-label="Action"><button type="button" class="ui-btn ui-btn--danger adm-ctl" onclick="adm.revokeSession(${s.id},'${esc(uid)}')">Revoke</button></td>
                </tr>`).join('') || '<tr><td colspan="4">No active sessions.</td></tr>'}
            </tbody>
          </table>
        </div>
        <h4 style="margin-top:14px">Audit Trail (${audits.length})</h4>
        <div class="adm-table-wrap">
          <table class="adm-table">
            <thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Reason</th></tr></thead>
            <tbody>
              ${audits.map((a) => `<tr><td data-label="Time">${esc(fmtDate(a.created_at))}</td><td data-label="Actor">@${esc(a.actor_handle || '—')}</td><td data-label="Action">${esc(a.action)}</td><td data-label="Reason">${esc(a.reason || '—')}</td></tr>`).join('') || '<tr><td colspan="4">No audit entries.</td></tr>'}
            </tbody>
          </table>
        </div>`;
    },

    async revokeSession(sessionId, uid) {
      const r = await api('/api/admin/session/revoke', { method: 'POST', body: { session_id: sessionId, target_user_id: uid } });
      this.toast(r.success ? 'Session revoked.' : (r.error || 'Could not revoke session.'), r.success ? 'success' : 'error');
      this.openUserDetail(uid);
    },

    async renderContent(host) {
      const [ov, subRes, audRes, acadRes] = await Promise.all([
        api('/api/admin/overview'),
        api('/api/v1/subjects'),
        api('/api/admin/content/audit'),
        api('/api/admin/content/academic-report'),
      ]);
      const a = ov.data || {};
      const subjects = subRes.data || [];
      const auditSum = audRes.summary || {};
      const acad = acadRes.data || {};
      const bySt = auditSum.by_status || {};
      const pending = a.pending_mcqs || [];
      const reports = a.open_reports || [];
      const critChs = (acad.chapters || []).filter((c) => c.coverage_status === 'empty' || c.coverage_status === 'critical_gap');
      const paperEntries = Object.entries(acad.papers || {});
      const topTraps = Object.entries(acad.trap_categories || {}).slice(0, 8);
      host.innerHTML = `
        <div class="ui-card" style="padding:16px;margin-bottom:14px">
          <div class="adm-modal-head"><h3 style="margin:0">Academic Quality &amp; Coverage Matrix</h3><span class="adm-badge">Rubric: ${esc(acad.avg_score_100 ?? 0)}/100 · ${esc(critChs.length)} gap ch</span></div>
          <div class="adm-grid">
            <div class="adm-kpi"><div class="adm-kpi-val">${esc(acad.tiers?.excellent ?? 0)}</div><div class="adm-kpi-lbl">Excellent (90–100)</div></div>
            <div class="adm-kpi"><div class="adm-kpi-val">${esc(acad.amendment_sensitive_count ?? 0)}</div><div class="adm-kpi-lbl">Amendment-Sensitive</div></div>
            <div class="adm-kpi"><div class="adm-kpi-val">${esc(acad.duplicate_pairs_count ?? 0)}</div><div class="adm-kpi-lbl">Duplicate Pairs</div></div>
            <div class="adm-kpi"><div class="adm-kpi-val">${esc(acad.critical_failure_count ?? 0)}</div><div class="adm-kpi-lbl">Critical Failures</div></div>
          </div>
          <div class="adm-grid-2" style="margin-top:10px">
            <div>
              <strong style="font-size:12.5px">Paper Coverage &amp; Key Balance</strong>
              ${paperEntries.map(([sn, p]) => `<div class="adm-attn-item" style="padding:6px 0"><span style="flex:1"><strong>${esc(sn)}</strong> · ${p.total} Qs · ${p.avg_score_100}/100 · ${p.chapters_critical_gap} gap ch</span><span class="adm-badge ${p.key_skew_warning ? 'adm-badge--warn' : ''}">${p.key_skew_warning ? `Skew ${p.max_key_share_pct}%` : 'Balanced'}</span></div>`).join('')}
            </div>
            <div>
              <strong style="font-size:12.5px">Top Trap Categories &amp; Cognitive Depth</strong>
              <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:6px">
                ${topTraps.map(([k, v]) => `<span class="adm-badge">${esc(k.replace(/_/g, ' '))}: ${v}</span>`).join('')}
              </div>
              <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:8px">
                ${Object.entries(acad.cognitive_levels || {}).map(([lv, v]) => `<span class="adm-badge">L${esc(lv)}: ${v}</span>`).join('')}
              </div>
              <p class="adm-muted-sm" style="margin-top:8px">Heuristic metadata aids triage; unreviewed items stay in review until approved. Full matrix: <code>docs/ACADEMIC_AUDIT_REPORT.md</code>.</p>
            </div>
          </div>
        </div>
        <div class="ui-card" style="padding:16px;margin-bottom:14px">
          <div class="adm-modal-head"><h3 style="margin:0">Academic Content Audit</h3><span class="adm-badge">Mean quality: ${esc(auditSum.avg_quality_score ?? 0)}/100</span></div>
          <div class="adm-grid">
            <div class="adm-kpi"><div class="adm-kpi-val">${esc(auditSum.total ?? 0)}</div><div class="adm-kpi-lbl">Total MCQs</div></div>
            <div class="adm-kpi"><div class="adm-kpi-val">${esc(bySt.approved ?? 0)}</div><div class="adm-kpi-lbl">Approved</div></div>
            <div class="adm-kpi"><div class="adm-kpi-val">${esc(auditSum.approvable ?? 0)}</div><div class="adm-kpi-lbl">Approvable</div></div>
            <div class="adm-kpi"><div class="adm-kpi-val">${esc(auditSum.missing_distractors_count ?? 0)}</div><div class="adm-kpi-lbl">Missing distractors</div></div>
          </div>
          <div class="adm-filter-bar">
            <select id="adm-audit-set" class="adm-select" aria-label="Filter audit queue by paper" onchange="if(adm._lastAuditFilter) adm.loadAuditQueue(adm._lastAuditFilter)">
              <option value="">All papers</option>
              ${['A', 'B', 'FR', 'AFM', 'AUDIT', 'DT', 'IDT', 'IBS'].map((p) => `<option value="${p}" ${this._lastAuditSet === p ? 'selected' : ''}>${p}</option>`).join('')}
            </select>
            <button type="button" class="ui-btn ui-btn--secondary adm-ctl" onclick="adm.loadAuditQueue('missing_distractors')">Missing distractors</button>
            <button type="button" class="ui-btn ui-btn--secondary adm-ctl" onclick="adm.loadAuditQueue('short_explanation')">Short explanation</button>
            <button type="button" class="ui-btn ui-btn--secondary adm-ctl" onclick="adm.loadAuditQueue('boilerplate')">Boilerplate</button>
            <button type="button" class="ui-btn ui-btn--secondary adm-ctl" onclick="adm.loadAuditQueue('missing_chapter')">Unmapped chapter</button>
            <button type="button" class="ui-btn ui-btn--primary adm-ctl" onclick="adm.loadAuditQueue('approvable')">Ready to approve</button>
          </div>
          <div id="adm-audit-queue"></div>
        </div>
        <div class="ui-card" style="padding:16px;margin-bottom:14px">
          <h3 style="margin-top:0">Search, Edit &amp; Delete MCQs</h3>
          <form class="adm-filter-bar" onsubmit="event.preventDefault(); adm.searchMcqs()">
            <select id="adm-mcq-set" class="adm-select" aria-label="Filter MCQs by paper">
              <option value="">All papers</option>
              ${['A', 'B', 'FR', 'AFM', 'AUDIT', 'DT', 'IDT', 'IBS'].map((p) => `<option value="${p}">${p}</option>`).join('')}
            </select>
            <input id="adm-mcq-q" type="search" class="adm-input" style="flex:1;min-width:180px" placeholder="Search by ID, chapter, topic, or stem..." aria-label="Search MCQs">
            <button type="submit" class="ui-btn ui-btn--primary adm-ctl">Search</button>
          </form>
          <div id="adm-mcq-search-results"><p class="adm-muted-sm">Enter a paper, ID, chapter code, or keyword to inspect, edit, or delete any MCQ.</p></div>
        </div>
        <div class="ui-card" style="padding:16px;margin-bottom:14px">
          <h3 style="margin-top:0">Paper Publish Control</h3>
          <div class="adm-grid-2">
            ${subjects.map((s) => `
              <div style="padding:10px;border:1px solid var(--ds-border);border-radius:10px;display:flex;justify-content:space-between;align-items:center;gap:8px">
                <div><strong>${esc(s.code)}</strong> · ${esc(s.name)}<div class="adm-muted-sm" style="margin:0">${s.mcq_count || 0} MCQs · ${s.chapter_count || 0} ch</div></div>
                <button type="button" class="ui-btn ${s.is_published ? 'ui-btn--secondary' : 'ui-btn--primary'} adm-ctl" onclick="adm.toggleSubjectPublish(${s.id}, ${!s.is_published})">${s.is_published ? 'Published' : 'Publish'}</button>
              </div>`).join('')}
          </div>
        </div>
        <div class="ui-card" style="padding:16px;margin-bottom:14px">
          <h3 style="margin-top:0">Pending MCQs (${pending.length})</h3>
          ${pending.map((m) => `
            <div class="adm-attn-item">
              <span style="flex:1;min-width:180px"><strong>#${m.id}</strong> (${esc(m.set_name)}/${esc(m.chapter_code)}): ${esc(m.question)}</span>
              <div class="adm-row-actions">
                <button type="button" class="ui-btn ui-btn--secondary adm-ctl" onclick="adm.openMcqEditor(${m.id})">Edit</button>
                <button type="button" class="ui-btn ui-btn--primary adm-ctl" onclick="adm.modMcq(${m.id}, true)">Approve</button>
                <button type="button" class="ui-btn ui-btn--secondary adm-ctl" onclick="adm.modMcq(${m.id}, false)">Reject</button>
                <button type="button" class="ui-btn ui-btn--danger adm-ctl" onclick="adm.openMcqDelete(${m.id})">Delete</button>
              </div>
            </div>`).join('') || '<p class="adm-muted-sm">No pending MCQs.</p>'}
        </div>
        <div class="ui-card" style="padding:16px">
          <h3 style="margin-top:0">Open Reports (${reports.length})</h3>
          ${reports.map((r) => `
            <div class="adm-attn-item">
              <span style="flex:1;min-width:180px">
                <strong>MCQ #${r.mcq_id}</strong> (${esc(r.set_name || '')}/${esc(r.chapter_code || '')}) · ${esc(r.reason)} · @${esc(r.handle || 'user')}
                ${r.details ? `<div class="adm-muted-sm" style="margin:2px 0 0">${esc(r.details)}</div>` : ''}
                ${r.mcq_question ? `<div class="adm-muted-sm" style="margin:2px 0 0">${esc(String(r.mcq_question).slice(0, 140))}</div>` : ''}
              </span>
              <div class="adm-row-actions">
                <button type="button" class="ui-btn ui-btn--secondary adm-ctl" onclick="adm.openMcqEditor(${r.mcq_id})">Edit MCQ</button>
                <button type="button" class="ui-btn ui-btn--danger adm-ctl" onclick="adm.openMcqDelete(${r.mcq_id})">Delete MCQ</button>
                <button type="button" class="ui-btn ui-btn--primary adm-ctl" onclick="adm.resolveRep(${r.id}, 'resolved')">Mark Fixed</button>
                <button type="button" class="ui-btn ui-btn--secondary adm-ctl" onclick="adm.resolveRep(${r.id}, 'dismissed')">Dismiss</button>
              </div>
            </div>`).join('') || '<p class="adm-muted-sm">No open reports.</p>'}
        </div>`;
      if (this._lastAuditFilter) {
        this.loadAuditQueue(this._lastAuditFilter);
      }
    },

    async loadAuditQueue(filter) {
      const box = document.getElementById('adm-audit-queue');
      if (!box) return;
      this._lastAuditFilter = filter || '';
      const setSel = document.getElementById('adm-audit-set');
      this._lastAuditSet = setSel ? setSel.value : (this._lastAuditSet || '');
      const qs = new URLSearchParams();
      if (filter) qs.set('filter', filter);
      if (this._lastAuditSet) qs.set('set', this._lastAuditSet);
      const r = await api(`/api/admin/content/audit?${qs.toString()}`);
      const items = r.items || [];
      box.innerHTML = items.length ? `
        <div class="adm-table-wrap">
          <table class="adm-table">
            <thead><tr><th>ID</th><th>Paper/Ch</th><th>Score</th><th>Issues</th><th>Action</th></tr></thead>
            <tbody>
              ${items.slice(0, 40).map((it) => `
                <tr>
                  <td data-label="ID">#${it.id}</td>
                  <td data-label="Paper">${esc(it.set_name)}/${esc(it.chapter_code || '—')}</td>
                  <td data-label="Score">${it.quality_score}</td>
                  <td data-label="Issues">${esc((it.issues || []).join(', ') || 'None')}</td>
                  <td data-label="Action">
                    <div class="adm-row-actions">
                      <button type="button" class="ui-btn ui-btn--secondary adm-ctl" onclick="adm.openMcqEditor(${it.id})">Edit</button>
                      ${it.can_approve ? `<button type="button" class="ui-btn ui-btn--primary adm-ctl" onclick="adm.modMcq(${it.id}, true)">Approve</button>` : '<span class="adm-badge adm-badge--danger">Blocked</span>'}
                      <button type="button" class="ui-btn ui-btn--danger adm-ctl" onclick="adm.openMcqDelete(${it.id})">Delete</button>
                    </div>
                  </td>
                </tr>`).join('')}
            </tbody>
          </table>
        </div>` : '<p class="adm-muted-sm">No items match this filter.</p>';
    },

    async searchMcqs() {
      const box = document.getElementById('adm-mcq-search-results');
      if (!box) return;
      const setVal = (document.getElementById('adm-mcq-set')?.value || '').trim();
      const qVal = (document.getElementById('adm-mcq-q')?.value || '').trim();
      const qs = new URLSearchParams({ limit: '40' });
      if (setVal) qs.set('set', setVal);
      if (qVal) qs.set('q', qVal);
      const r = await api(`/api/admin/mcqs?${qs.toString()}`);
      const rows = r.data || [];
      box.innerHTML = rows.length ? `
        <div class="adm-table-wrap">
          <table class="adm-table">
            <thead><tr><th>ID</th><th>Paper/Ch</th><th>Question</th><th>Key</th><th>Action</th></tr></thead>
            <tbody>
              ${rows.map((m) => `
                <tr>
                  <td data-label="ID">#${m.id}</td>
                  <td data-label="Paper">${esc(m.set_name)}/${esc(m.chapter_code || '—')}</td>
                  <td data-label="Question">${esc(String(m.question || '').slice(0, 110))}</td>
                  <td data-label="Key"><span class="adm-badge">${esc(m.correct_option)}</span></td>
                  <td data-label="Action">
                    <div class="adm-row-actions">
                      <button type="button" class="ui-btn ui-btn--secondary adm-ctl" onclick="adm.openMcqEditor(${m.id})">Edit</button>
                      <button type="button" class="ui-btn ui-btn--danger adm-ctl" onclick="adm.openMcqDelete(${m.id})">Delete</button>
                    </div>
                  </td>
                </tr>`).join('')}
            </tbody>
          </table>
        </div>` : '<p class="adm-muted-sm">No MCQs matched your search.</p>';
    },

    async openMcqEditor(id) {
      const modal = document.getElementById('adm-detail-modal');
      const title = document.getElementById('adm-detail-title');
      const body = document.getElementById('adm-detail-body');
      if (!modal || !body) return;
      title.textContent = `Edit MCQ #${id}`;
      body.innerHTML = '<div class="ui-skeleton" style="height:180px"></div>';
      modal.hidden = false;

      const r = await api(`/api/admin/mcq?id=${encodeURIComponent(id)}`);
      if (!r || !r.success || !r.data) {
        body.innerHTML = `<p class="adm-err">${esc((r && r.error) || 'Could not load MCQ.')}</p>`;
        return;
      }
      const { mcq, audit, chapters = [], versions = [], open_reports = [] } = r.data;
      this._editingMcq = { id: mcq.id, origKey: String(mcq.correct_option || 'A').toUpperCase() };
      const issues = (audit && audit.issues) || [];
      const chOptions = chapters.map((c) => `<option value="${esc(c.code)}" ${c.code === mcq.chapter_code ? 'selected' : ''}>${esc(c.code)} — ${esc(c.name)}</option>`).join('');
      const hasCurrentCh = chapters.some((c) => c.code === mcq.chapter_code);

      body.innerHTML = `
        <div class="adm-issues-strip">
          <span class="adm-badge ${audit?.can_approve ? 'adm-badge--ok' : 'adm-badge--danger'}">Quality: ${esc(audit?.quality_score ?? 0)}/100 · ${audit?.can_approve ? 'Ready' : 'Blocked'}</span>
          ${issues.map((iss) => `<span class="adm-badge adm-badge--warn">${esc(iss)}</span>`).join('')}
          ${open_reports.length ? `<span class="adm-badge adm-badge--danger">${open_reports.length} open report(s)</span>` : ''}
        </div>
        ${open_reports.length ? `<div class="adm-key-guard" style="margin-bottom:10px"><strong>Reported issues:</strong>${open_reports.map((rp) => `<div class="adm-muted-sm" style="margin:4px 0 0">@${esc(rp.handle || 'user')} · ${esc(rp.reason)}${rp.details ? `: ${esc(rp.details)}` : ''}</div>`).join('')}</div>` : ''}
        <form id="adm-mcq-edit-form" class="adm-col" onsubmit="event.preventDefault(); adm.saveMcqEdit(${mcq.id}, false)">
          <div class="adm-mcq-form-grid">
            <label class="adm-field"><span>Paper</span>
              <select name="set_name" class="adm-select">
                ${['A', 'B', 'FR', 'AFM', 'AUDIT', 'DT', 'IDT', 'IBS'].map((p) => `<option value="${p}" ${String(mcq.set_name || '').toUpperCase() === p ? 'selected' : ''}>${p}</option>`).join('')}
              </select>
            </label>
            <label class="adm-field"><span>Chapter</span>
              <select name="chapter_code" class="adm-select">
                ${!hasCurrentCh ? `<option value="${esc(mcq.chapter_code || '')}" selected>${esc(mcq.chapter_code || '(unmapped)')}</option>` : ''}
                ${chOptions}
              </select>
            </label>
            <label class="adm-field"><span>Correct Option</span>
              <select name="correct_option" id="adm-edit-correct-opt" class="adm-select" onchange="adm.toggleKeyGuard()">
                ${['A', 'B', 'C', 'D'].map((o) => `<option value="${o}" ${String(mcq.correct_option || '').toUpperCase() === o ? 'selected' : ''}>${o}</option>`).join('')}
              </select>
            </label>
            <label class="adm-field"><span>Marks</span>
              <input name="marks" type="number" min="1" max="20" class="adm-input" value="${esc(mcq.marks || 2)}">
            </label>
            <label class="adm-field"><span>Difficulty</span>
              <select name="difficulty" class="adm-select">
                ${['Easy', 'Moderate', 'Hard', 'Challenging'].map((df) => `<option value="${df}" ${String(mcq.difficulty || 'Moderate') === df ? 'selected' : ''}>${df}</option>`).join('')}
              </select>
            </label>
            <label class="adm-field"><span>Visibility</span>
              <select name="visibility" class="adm-select">
                ${['global', 'pending_review', 'hidden'].map((v) => `<option value="${v}" ${String(mcq.visibility || 'global') === v ? 'selected' : ''}>${v}</option>`).join('')}
              </select>
            </label>
          </div>
          <label class="adm-field"><span>Topic</span>
            <input name="topic" type="text" class="adm-input" value="${esc(mcq.topic || '')}">
          </label>
          <label class="adm-field"><span>Case Scenario (optional — leave blank for standalone MCQ)</span>
            <textarea name="case_scenario" class="adm-textarea" rows="3">${esc(mcq.case_scenario || '')}</textarea>
          </label>
          <label class="adm-field"><span>Question Stem</span>
            <textarea name="question" class="adm-textarea" rows="3" required>${esc(mcq.question || '')}</textarea>
          </label>
          <div class="adm-mcq-opt-grid">
            <label class="adm-field"><span>Option A</span><textarea name="option_a" class="adm-textarea" rows="2" required>${esc(mcq.option_a || '')}</textarea></label>
            <label class="adm-field"><span>Option B</span><textarea name="option_b" class="adm-textarea" rows="2" required>${esc(mcq.option_b || '')}</textarea></label>
            <label class="adm-field"><span>Option C</span><textarea name="option_c" class="adm-textarea" rows="2" required>${esc(mcq.option_c || '')}</textarea></label>
            <label class="adm-field"><span>Option D</span><textarea name="option_d" class="adm-textarea" rows="2" required>${esc(mcq.option_d || '')}</textarea></label>
          </div>
          <label class="adm-field"><span>Explanation (min 40 chars to approve)</span>
            <textarea name="explanation" class="adm-textarea" rows="3">${esc(mcq.explanation || '')}</textarea>
          </label>
          <div class="adm-mcq-opt-grid">
            <label class="adm-field"><span>Why Incorrect A (leave blank if A is correct)</span><textarea name="why_incorrect_a" class="adm-textarea" rows="2">${esc(mcq.why_incorrect_a || '')}</textarea></label>
            <label class="adm-field"><span>Why Incorrect B (leave blank if B is correct)</span><textarea name="why_incorrect_b" class="adm-textarea" rows="2">${esc(mcq.why_incorrect_b || '')}</textarea></label>
            <label class="adm-field"><span>Why Incorrect C (leave blank if C is correct)</span><textarea name="why_incorrect_c" class="adm-textarea" rows="2">${esc(mcq.why_incorrect_c || '')}</textarea></label>
            <label class="adm-field"><span>Why Incorrect D (leave blank if D is correct)</span><textarea name="why_incorrect_d" class="adm-textarea" rows="2">${esc(mcq.why_incorrect_d || '')}</textarea></label>
          </div>
          <div class="adm-mcq-form-grid">
            <label class="adm-field"><span>Section / Standard Ref</span><input name="section_ref" type="text" class="adm-input" value="${esc(mcq.section_ref || '')}"></label>
            <label class="adm-field"><span>Source Ref / URL</span><input name="source_url_or_ref" type="text" class="adm-input" value="${esc(mcq.source_url_or_ref || '')}"></label>
          </div>
          <label class="adm-field"><span>Exam Tip</span><textarea name="exam_tip" class="adm-textarea" rows="2">${esc(mcq.exam_tip || '')}</textarea></label>
          <div id="adm-key-guard-box" class="adm-key-guard" hidden>
            <strong>Answer-key change requires justification (step-up auth applies):</strong>
            <div class="adm-mcq-form-grid" style="margin-top:8px">
              <label class="adm-field"><span>Reason (min 10 chars)</span><input name="reason" id="adm-edit-reason" type="text" class="adm-input" placeholder="Why is the answer key changing?"></label>
              <label class="adm-field"><span>Source Reference</span><input name="source_ref" id="adm-edit-src" type="text" class="adm-input" value="${esc(mcq.section_ref || mcq.source_url_or_ref || '')}" placeholder="e.g. ICAI SM Ch 5 / Sec 143(12)"></label>
            </div>
          </div>
          <div id="adm-mcq-edit-err" class="adm-err" style="display:none"></div>
          <div class="adm-modal-actions" style="justify-content:space-between;flex-wrap:wrap">
            <button type="button" class="ui-btn ui-btn--danger adm-ctl" onclick="adm.openMcqDelete(${mcq.id})">Delete MCQ</button>
            <div class="adm-row-actions">
              <button type="button" class="ui-btn ui-btn--secondary adm-ctl" onclick="document.getElementById('adm-detail-modal').hidden=true">Cancel</button>
              <button type="submit" class="ui-btn ui-btn--secondary adm-ctl">Save Changes</button>
              <button type="button" class="ui-btn ui-btn--primary adm-ctl" onclick="adm.saveMcqEdit(${mcq.id}, true)">Save &amp; Approve</button>
            </div>
          </div>
        </form>
        ${versions.length ? `<div style="margin-top:14px;border-top:1px solid var(--ds-border);padding-top:10px"><strong>Version History (${versions.length})</strong><ul class="adm-ver-list">${versions.map((v) => `<li>${esc(fmtDate(v.created_at))} — ${esc(v.reason || 'edit')} (${esc(v.edited_by_user_id || '')})</li>`).join('')}</ul></div>` : ''}`;
    },

    toggleKeyGuard() {
      const box = document.getElementById('adm-key-guard-box');
      const sel = document.getElementById('adm-edit-correct-opt');
      if (!box || !sel || !this._editingMcq) return;
      box.hidden = sel.value.toUpperCase() === this._editingMcq.origKey;
    },

    async saveMcqEdit(id, approveAfter = false) {
      const form = document.getElementById('adm-mcq-edit-form');
      const errEl = document.getElementById('adm-mcq-edit-err');
      if (!form) return;
      if (errEl) { errEl.style.display = 'none'; errEl.textContent = ''; }
      const fd = new FormData(form);
      const payload = { id };
      for (const [k, v] of fd.entries()) payload[k] = String(v);
      const r = await api('/api/admin/mcq/update', { method: 'POST', body: payload });
      if (!r || !r.success) {
        if (errEl) { errEl.textContent = (r && (r.message || r.error)) || 'Could not update MCQ.'; errEl.style.display = 'block'; }
        return;
      }
      if (approveAfter) {
        const ar = await api('/api/admin/mcq/approve', { method: 'POST', body: { mcq_id: id, approve: true } });
        if (!ar || !ar.success) {
          const hint = (ar && ar.issues && ar.issues.length) ? ` (${ar.issues.join(', ')})` : '';
          this.toast(`Saved, but not approved: ${(ar && ar.error) || 'Failed'}${hint}`, 'error');
          this.openMcqEditor(id);
          return;
        }
        this.toast(`MCQ #${id} saved and approved.`, 'success');
      } else {
        this.toast(`MCQ #${id} updated.`, 'success');
      }
      document.getElementById('adm-detail-modal').hidden = true;
      await this.renderContent(document.getElementById('adm-content'));
      if (document.getElementById('adm-mcq-q')?.value || document.getElementById('adm-mcq-set')?.value) {
        this.searchMcqs();
      }
    },

    openMcqDelete(id) {
      const modal = document.getElementById('adm-detail-modal');
      const title = document.getElementById('adm-detail-title');
      const body = document.getElementById('adm-detail-body');
      if (!modal || !body) return;
      title.textContent = `Delete MCQ #${id}`;
      body.innerHTML = `
        <form class="adm-col" onsubmit="event.preventDefault(); adm.confirmMcqDelete(${id})">
          <p class="adm-muted-sm">This permanently removes MCQ #${id} and its associated open reports, bookmarks, and learner states. A full JSON snapshot is archived in <code>mcq_versions</code> before deletion. Step-up verification applies.</p>
          <label class="adm-field"><span>Deletion Reason (min 5 chars)</span>
            <input id="adm-del-reason" type="text" class="adm-input" minlength="5" required placeholder="e.g. Duplicate question / outdated law">
          </label>
          <label class="adm-field"><span>Type <strong>DELETE</strong> to confirm</span>
            <input id="adm-del-confirm" type="text" class="adm-input" required placeholder="DELETE">
          </label>
          <div id="adm-del-err" class="adm-err" style="display:none"></div>
          <div class="adm-modal-actions">
            <button type="button" class="ui-btn ui-btn--secondary adm-ctl" onclick="document.getElementById('adm-detail-modal').hidden=true">Cancel</button>
            <button type="submit" class="ui-btn ui-btn--danger adm-ctl">Delete Permanently</button>
          </div>
        </form>`;
      modal.hidden = false;
    },

    async confirmMcqDelete(id) {
      const reason = (document.getElementById('adm-del-reason')?.value || '').trim();
      const conf = (document.getElementById('adm-del-confirm')?.value || '').trim();
      const errEl = document.getElementById('adm-del-err');
      if (conf !== 'DELETE') {
        if (errEl) { errEl.textContent = 'Please type DELETE exactly to confirm.'; errEl.style.display = 'block'; }
        return;
      }
      const r = await api('/api/admin/mcq/delete', { method: 'POST', body: { mcq_id: id, reason } });
      if (!r || !r.success) {
        if (errEl) { errEl.textContent = (r && (r.error || r.message)) || 'Could not delete MCQ.'; errEl.style.display = 'block'; }
        return;
      }
      document.getElementById('adm-detail-modal').hidden = true;
      this.toast(`MCQ #${id} deleted (snapshot saved in mcq_versions).`, 'success');
      await this.renderContent(document.getElementById('adm-content'));
    },

    async modMcq(id, approve) {
      const reject_reason = approve ? '' : (prompt('Reason for rejection:') || 'Needs revision');
      const r = await api('/api/admin/mcq/approve', { method: 'POST', body: { mcq_id: id, approve, reject_reason } });
      const hint = (r.issues && r.issues.length) ? ` (${r.issues.join(', ')})` : '';
      this.toast(r.success ? (approve ? `MCQ #${id} approved.` : `MCQ #${id} rejected.`) : `${r.error || 'Failed.'}${hint}`, r.success ? 'success' : 'error');
      this.renderContent(document.getElementById('adm-content'));
    },

    async resolveRep(id, status) {
      const r = await api('/api/admin/report/resolve', { method: 'POST', body: { report_id: id, status, admin_notes: status } });
      this.toast(r.success ? 'Report updated.' : (r.error || 'Failed.'), r.success ? 'success' : 'error');
      this.renderContent(document.getElementById('adm-content'));
    },

    async toggleSubjectPublish(sid, pub) {
      const r = await api('/api/admin/subject/publish', { method: 'POST', body: { subject_id: sid, is_published: pub } });
      this.toast(r.success ? 'Subject updated.' : (r.error || 'Failed.'), r.success ? 'success' : 'error');
      this.renderContent(document.getElementById('adm-content'));
    },

    async renderSecurity(host) {
      const r = await api('/api/admin/security');
      const d = r.data || {};
      const admins = d.admins_2fa || [];
      const sessions = d.admin_sessions || [];
      const failed = d.failed_logins || [];
      const locked = d.locked_keys || [];
      host.innerHTML = `
        <div class="adm-grid-2">
          <div class="ui-card" style="padding:16px">
            <h3 style="margin-top:0">Admin 2FA Posture</h3>
            ${admins.map((a) => `<div class="adm-attn-item"><span>@${esc(a.handle || a.user_id)} (${esc(a.role)})</span><span class="adm-badge ${a.totp_enabled ? 'adm-badge--ok' : 'adm-badge--danger'}">${a.totp_enabled ? '2FA Enabled' : '2FA Missing'}</span></div>`).join('')}
            <button type="button" class="ui-btn ui-btn--primary adm-ctl" style="margin-top:10px" onclick="adm.setupTotp()">Setup / Reset My 2FA</button>
          </div>
          <div class="ui-card" style="padding:16px">
            <h3 style="margin-top:0">Rate-Limit / Locked Keys (${locked.length})</h3>
            ${locked.slice(0, 12).map((l) => `<div class="adm-attn-item"><span><code>${esc(l.key)}</code></span><span class="adm-badge ${l.locked_until ? 'adm-badge--danger' : 'adm-badge--warn'}">${l.attempts} tries</span></div>`).join('') || '<p class="adm-muted-sm">No locked keys.</p>'}
          </div>
        </div>
        <div class="ui-card" style="padding:16px;margin-bottom:14px">
          <h3 style="margin-top:0">Active Admin Sessions (${sessions.length})</h3>
          <div class="adm-table-wrap">
            <table class="adm-table">
              <thead><tr><th>Admin</th><th>Role</th><th>IP</th><th>Last Seen</th><th>Expires</th></tr></thead>
              <tbody>
                ${sessions.map((s) => `<tr><td data-label="Admin">@${esc(s.handle || s.user_id)}</td><td data-label="Role">${esc(s.role)}</td><td data-label="IP">${esc(s.ip_address || '—')}</td><td data-label="Last seen">${esc(fmtDate(s.last_seen_at))}</td><td data-label="Expires">${esc(fmtDate(s.expires_at))}</td></tr>`).join('') || '<tr><td colspan="5">None.</td></tr>'}
              </tbody>
            </table>
          </div>
        </div>
        <div class="ui-card" style="padding:16px">
          <h3 style="margin-top:0">Recent Failed Logins (${failed.length})</h3>
          <div class="adm-table-wrap">
            <table class="adm-table">
              <thead><tr><th>Time</th><th>Event</th><th>IP</th></tr></thead>
              <tbody>
                ${failed.map((f) => `<tr><td data-label="Time">${esc(fmtDate(f.created_at))}</td><td data-label="Event">${esc(f.event_type)}</td><td data-label="IP">${esc(f.ip_address || '—')}</td></tr>`).join('') || '<tr><td colspan="3">No recent failures.</td></tr>'}
              </tbody>
            </table>
          </div>
        </div>`;
    },

    async setupTotp() {
      const r = await api('/api/auth/totp/setup', { method: 'POST', body: {} });
      if (!r.success || !r.data) { this.toast(r.error || 'Setup failed.', 'error'); return; }
      const modal = document.getElementById('adm-detail-modal');
      const title = document.getElementById('adm-detail-title');
      const body = document.getElementById('adm-detail-body');
      title.textContent = 'Enable Two-Factor Authentication';
      body.innerHTML = `
        <p class="adm-muted-sm">Add this secret to your authenticator app, then enter the 6-digit code to enable.</p>
        <p><strong>Secret:</strong> <code>${esc(r.data.secret)}</code></p>
        <p class="adm-muted-sm">Save these one-time backup codes safely: <code>${esc((r.data.backup_codes || []).join(', '))}</code></p>
        <div class="adm-filter-bar">
          <input id="totp-enable-code" class="adm-input" inputmode="numeric" maxlength="6" placeholder="6-digit code" aria-label="6-digit authenticator code">
          <button type="button" class="ui-btn ui-btn--primary adm-ctl" onclick="adm.enableTotp()">Enable 2FA</button>
        </div>`;
      modal.hidden = false;
    },

    async enableTotp() {
      const code = document.getElementById('totp-enable-code')?.value.trim() || '';
      const r = await api('/api/auth/totp/enable', { method: 'POST', body: { code } });
      this.toast(r.success ? '2FA enabled.' : (r.message || r.error || 'Invalid code.'), r.success ? 'success' : 'error');
      if (r.success) {
        document.getElementById('adm-detail-modal').hidden = true;
        this.renderSecurity(document.getElementById('adm-content'));
      }
    },

    async renderBackups(host) {
      const r = await api('/api/admin/backups');
      const d = r.data || {};
      const hist = d.history || [];
      host.innerHTML = `
        <div class="ui-card" style="padding:16px;margin-bottom:14px">
          <h3 style="margin-top:0">Database Backups</h3>
          <p class="adm-muted-sm">Last backup: <strong>${esc(d.last_backup_at ? fmtDate(d.last_backup_at) : 'Never')}</strong>${d.age_hours !== null && d.age_hours !== undefined ? ` (${esc(d.age_hours)}h ago)` : ''}</p>
          <div class="adm-filter-bar">
            <button type="button" class="ui-btn ui-btn--primary adm-ctl" onclick="adm.downloadBackup(false)">Download Redacted Backup</button>
            <button type="button" class="ui-btn ui-btn--secondary adm-ctl" onclick="adm.downloadBackup(true)">Download Encrypted Full Backup</button>
          </div>
          <p class="adm-muted-sm" style="margin-top:8px">Dry-run verify locally: <code>python scripts/restore_backup.py &lt;file.json&gt; --dry-run</code></p>
        </div>
        <div class="ui-card" style="padding:16px">
          <h3 style="margin-top:0">Backup History (${hist.length})</h3>
          <div class="adm-table-wrap">
            <table class="adm-table">
              <thead><tr><th>Time</th><th>By</th><th>Mode</th><th>Size</th></tr></thead>
              <tbody>
                ${hist.map((b) => `<tr><td data-label="Time">${esc(fmtDate(b.at))}</td><td data-label="By">@${esc(b.by || '—')}</td><td data-label="Mode">${b.redacted ? 'Redacted' : 'Encrypted'}</td><td data-label="Size">${esc(fmtBytes(b.size_bytes))}</td></tr>`).join('') || '<tr><td colspan="4">No backups recorded yet.</td></tr>'}
              </tbody>
            </table>
          </div>
        </div>`;
    },

    async downloadBackup(encrypted) {
      const headers = {};
      if (encrypted) {
        const pp = (prompt('Enter encryption passphrase (at least 12 characters):') || '').trim();
        if (pp.length < 12) { this.toast('Passphrase must be at least 12 characters.', 'error'); return; }
        headers['X-Backup-Passphrase'] = pp;
      }
      const ok = await this.promptStepUp();
      if (!ok) return;
      const url = encrypted ? '/api/admin/backup?include_secrets=1' : '/api/admin/backup';
      const res = await fetch(url, { credentials: 'same-origin', headers });
      if (!res.ok) {
        const d = await res.json().catch(() => ({}));
        this.toast(d.error || `Backup failed (${res.status}).`, 'error');
        return;
      }
      const blob = await res.blob();
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = encrypted ? 'prepledger_backup_encrypted.json' : 'prepledger_backup_redacted.json';
      a.click();
      URL.revokeObjectURL(a.href);
      this.toast('Backup downloaded.', 'success');
      this.renderBackups(document.getElementById('adm-content'));
    },

    async renderHealth(host) {
      const r = await api('/api/admin/system-health');
      const d = r.data || {};
      const eps = d.endpoints || d.routes || [];
      const slow = d.slow_queries || [];
      host.innerHTML = `
        <div class="adm-grid">
          <div class="adm-kpi"><div class="adm-kpi-val">${esc(d.total_requests ?? 0)}</div><div class="adm-kpi-lbl">Requests</div></div>
          <div class="adm-kpi"><div class="adm-kpi-val">${esc(d.error_rate_pct ?? 0)}%</div><div class="adm-kpi-lbl">Error rate</div></div>
          <div class="adm-kpi"><div class="adm-kpi-val">${esc(slow.length)}</div><div class="adm-kpi-lbl">Slow queries (&gt;100ms)</div></div>
          <div class="adm-kpi"><div class="adm-kpi-val">${esc(d.cold_starts ?? 0)}</div><div class="adm-kpi-lbl">Cold starts</div></div>
        </div>
        <div class="ui-card" style="padding:16px;margin-bottom:14px">
          <h3 style="margin-top:0">Endpoint Latency</h3>
          <div class="adm-table-wrap">
            <table class="adm-table">
              <thead><tr><th>Endpoint</th><th>Hits</th><th>p50 (ms)</th><th>p95 (ms)</th></tr></thead>
              <tbody>
                ${(Array.isArray(eps) ? eps : Object.entries(eps).map(([k, v]) => ({ path: k, ...v }))).slice(0, 30).map((e) => `
                  <tr>
                    <td data-label="Endpoint"><code>${esc(e.path || e.endpoint || '—')}</code></td>
                    <td data-label="Hits">${esc(e.count ?? e.hits ?? 0)}</td>
                    <td data-label="p50">${esc(e.p50_ms ?? e.p50 ?? '—')}</td>
                    <td data-label="p95">${esc(e.p95_ms ?? e.p95 ?? '—')}</td>
                  </tr>`).join('') || '<tr><td colspan="4">Warm up endpoints to collect metrics.</td></tr>'}
              </tbody>
            </table>
          </div>
        </div>
        <div class="ui-card" style="padding:16px">
          <h3 style="margin-top:0">Slow Queries (&gt;100ms)</h3>
          ${slow.slice(0, 15).map((q) => `<div class="adm-attn-item"><code>${esc(String(q.sql || q).slice(0, 100))}</code><span class="adm-badge adm-badge--warn">${esc(q.ms ?? q.duration_ms ?? '—')}ms</span></div>`).join('') || '<p class="adm-muted-sm">No slow queries logged.</p>'}
        </div>`;
    },

    async renderAnalytics(host) {
      const r = await api('/api/admin/analytics/funnel');
      const d = r.data || {};
      host.innerHTML = `
        <div class="adm-grid">
          <div class="adm-kpi"><div class="adm-kpi-val">${esc(d.total_users ?? 0)}</div><div class="adm-kpi-lbl">Non-internal users</div></div>
          <div class="adm-kpi"><div class="adm-kpi-val">${esc(d.attempted_users ?? 0)}</div><div class="adm-kpi-lbl">Attempted MCQ</div></div>
          <div class="adm-kpi"><div class="adm-kpi-val">${esc(d.mock_users ?? 0)}</div><div class="adm-kpi-lbl">Completed mock</div></div>
          <div class="adm-kpi"><div class="adm-kpi-val">${esc(d.returned_7d ?? 0)}</div><div class="adm-kpi-lbl">7d returning</div></div>
        </div>`;
    },

    async renderSystem(host) {
      const r = await api('/api/admin/system/env-check');
      const flags = r.flags || {};
      const checks = r.data || [];
      host.innerHTML = `
        <div class="ui-card" style="padding:16px;margin-bottom:14px">
          <div class="adm-modal-head"><h3 style="margin:0">Cache &amp; Maintenance</h3><button type="button" class="ui-btn ui-btn--secondary adm-ctl" onclick="adm.clearCache()">Clear Server Cache</button></div>
          <div class="adm-table-wrap">
            <table class="adm-table">
              <thead><tr><th>Flag</th><th>Value</th></tr></thead>
              <tbody>${Object.entries(flags).map(([k, v]) => `<tr><td data-label="Flag"><code>${esc(k)}</code></td><td data-label="Value">${esc(v)}</td></tr>`).join('') || '<tr><td colspan="2">No flags set.</td></tr>'}</tbody>
            </table>
          </div>
        </div>
        <div class="ui-card" style="padding:16px">
          <h3 style="margin-top:0">Environment Checks</h3>
          ${(Array.isArray(checks) ? checks : []).map((c) => `<div class="adm-attn-item"><span>${esc(c.name || c.key)}</span><span class="adm-badge ${c.ok ? 'adm-badge--ok' : 'adm-badge--warn'}">${esc(c.ok ? 'OK' : (c.status || 'Check'))}</span></div>`).join('') || '<p class="adm-muted-sm">No checks returned.</p>'}
        </div>`;
    },

    async clearCache() {
      const r = await api('/api/admin/cache/clear', { method: 'POST', body: {} });
      this.toast(r.success ? 'Server cache cleared.' : (r.error || 'Failed.'), r.success ? 'success' : 'error');
    },

    async renderAudit(host) {
      const r = await api('/api/admin/audit?limit=100');
      const rows = r.data || [];
      host.innerHTML = `
        <div class="ui-card" style="padding:16px">
          <div class="adm-modal-head">
            <h3 style="margin:0">Append-Only Audit Log (${rows.length})</h3>
            <a class="ui-btn ui-btn--secondary adm-ctl" style="text-decoration:none;display:inline-flex;align-items:center" href="/api/admin/audit?limit=200&format=csv">Export CSV</a>
          </div>
          <div class="adm-table-wrap">
            <table class="adm-table">
              <thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Target</th><th>Reason</th><th>IP</th></tr></thead>
              <tbody>
                ${rows.map((a) => `
                  <tr>
                    <td data-label="Time">${esc(fmtDate(a.created_at))}</td>
                    <td data-label="Actor">@${esc(a.actor_handle || '—')}</td>
                    <td data-label="Action"><code>${esc(a.action)}</code></td>
                    <td data-label="Target">${esc(a.target_type || '')} ${esc(a.target_id || '')}</td>
                    <td data-label="Reason">${esc(a.reason || '—')}</td>
                    <td data-label="IP">${esc(a.ip_address || '—')}</td>
                  </tr>`).join('') || '<tr><td colspan="6">No audit entries.</td></tr>'}
              </tbody>
            </table>
          </div>
        </div>`;
    },
  };

  window.addEventListener('DOMContentLoaded', () => adm.init());
})();
