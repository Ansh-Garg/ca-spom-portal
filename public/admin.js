(() => {
  function getCookie(name) {
    const m = document.cookie.match(new RegExp('(?:^|; )' + name + '=([^;]*)'));
    return m ? decodeURIComponent(m[1]) : '';
  }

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
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    });
    return res.json();
  }

  const adm = {
    section: 'overview',
    me: null,

    async init() {
      const me = await api('/api/v1/user/me');
      if (!me.authenticated || !['owner', 'admin'].includes(me.role)) {
        location.href = '/';
        return;
      }
      this.me = me;
      window._admCsrf = me.csrf_token;
      document.getElementById('adm-actor-badge').textContent = `@${me.profile?.handle || me.user_id} (${me.role})`;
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
      document.getElementById('adm-page-title').textContent = sec.charAt(0).toUpperCase() + sec.slice(1);
      const host = document.getElementById('adm-content');
      host.innerHTML = '<div class="ui-skeleton" style="height:140px"></div>';

      if (sec === 'overview') return this.renderOverview(host);
      if (sec === 'users') return this.renderUsers(host);
      if (sec === 'content') return this.renderContent(host);
      if (sec === 'analytics') return this.renderAnalytics(host);
      if (sec === 'system') return this.renderSystem(host);
      if (sec === 'audit') return this.renderAudit(host);
    },

    async renderOverview(host) {
      const [ov, hp] = await Promise.all([api('/api/admin/overview'), api('/api/admin/system-health?hours=24')]);
      const a = ov.data || {};
      const h = hp.data || {};
      host.innerHTML = `
        <div class="pl-dash-grid" style="margin-bottom:16px">
          <div class="ui-card"><strong>Total Users</strong><div style="font-size:24px">${a.total_users ?? 0}</div></div>
          <div class="ui-card"><strong>Active Today</strong><div style="font-size:24px">${a.active_today ?? 0}</div></div>
          <div class="ui-card"><strong>Open Reports</strong><div style="font-size:24px">${(a.open_reports || []).length}</div></div>
          <div class="ui-card"><strong>API p95 (24h)</strong><div style="font-size:24px">${h.p95_ms ?? 0} ms</div></div>
        </div>
        <div class="ui-card">
          <strong>System Summary:</strong> ${h.total_requests ?? 0} requests · p50 ${h.p50_ms ?? 0}ms · Error rate ${((h.error_rate || 0) * 100).toFixed(2)}% · Cache hit ${((h.cache_hit_rate || 0) * 100).toFixed(1)}%
        </div>`;
    },

    async renderUsers(host, q = '') {
      const d = await api(`/api/admin/users?q=${encodeURIComponent(q)}&limit=50`);
      const rows = d.data || [];
      host.innerHTML = `
        <div style="display:flex;gap:8px;margin-bottom:12px;flex-wrap:wrap">
          <input id="adm-u-search" type="search" value="${q.replace(/"/g, '&quot;')}" placeholder="Search handle, ID, or email..." style="flex:1;min-height:44px;padding:8px 12px;border:1px solid var(--ds-border);border-radius:var(--rad-md)">
          <button type="button" class="ui-btn ui-btn--primary" onclick="adm.renderUsers(document.getElementById('adm-content'), document.getElementById('adm-u-search').value)">Search</button>
        </div>
        <div class="adm-table-wrap ui-card">
          <table class="adm-table">
            <thead><tr><th>Handle / ID</th><th>Role</th><th>Plan</th><th>Internal</th><th>Attempts</th><th>Actions</th></tr></thead>
            <tbody>
              ${rows.map(u => `
                <tr>
                  <td><strong>@${u.handle || u.user_id}</strong><br><span style="color:var(--ds-text-muted)">${u.email || u.user_id}</span></td>
                  <td>${u.role}${u.is_suspended ? ' <span class="ui-badge ui-badge--danger">Suspended</span>' : ''}</td>
                  <td>${u.plan_code}</td>
                  <td>${u.is_internal ? 'Yes' : 'No'}</td>
                  <td>${u.attempts_count}</td>
                  <td style="display:flex;gap:6px;flex-wrap:wrap">
                    <button type="button" class="ui-btn ui-btn--secondary" style="min-height:36px" onclick="adm.toggleInternal('${u.user_id}', ${!u.is_internal})">${u.is_internal ? 'Unmark Test' : 'Mark Test'}</button>
                    <button type="button" class="ui-btn ui-btn--secondary" style="min-height:36px" onclick="adm.forceLogout('${u.user_id}')">Force Logout</button>
                    <button type="button" class="ui-btn ui-btn--danger" style="min-height:36px" onclick="adm.suspendUser('${u.user_id}', ${!u.is_suspended})">${u.is_suspended ? 'Reactivate' : 'Suspend'}</button>
                  </td>
                </tr>`).join('')}
            </tbody>
          </table>
        </div>`;
    },

    async toggleInternal(uid, val) {
      await api('/api/admin/user/internal', { method: 'POST', body: { target_user_id: uid, is_internal: val } });
      this.renderUsers(document.getElementById('adm-content'));
    },

    async forceLogout(uid) {
      await api('/api/admin/user/force-logout', { method: 'POST', body: { target_user_id: uid } });
      this.renderUsers(document.getElementById('adm-content'));
    },

    async suspendUser(uid, suspend) {
      const reason = prompt('Reason for status change:') || 'Admin action';
      await api('/api/admin/user/suspend', { method: 'POST', body: { target_user_id: uid, suspend, reason } });
      this.renderUsers(document.getElementById('adm-content'));
    },

    async renderContent(host) {
      const ov = await api('/api/admin/overview');
      const a = ov.data || {};
      host.innerHTML = `
        <h3>Pending User MCQs (${(a.pending_mcqs || []).length})</h3>
        ${(a.pending_mcqs || []).map(m => `
          <div class="ui-card" style="margin-bottom:8px">
            <div><strong>#${m.id} (${m.set_name}/${m.chapter_code})</strong>: ${m.question}</div>
            <div style="display:flex;gap:8px;margin-top:8px">
              <button type="button" class="ui-btn ui-btn--primary" onclick="adm.modMcq(${m.id}, true)">Approve</button>
              <button type="button" class="ui-btn ui-btn--danger" onclick="adm.modMcq(${m.id}, false)">Reject</button>
            </div>
          </div>`).join('') || '<p>No pending MCQs.</p>'}
        <h3>Open Question Reports (${(a.open_reports || []).length})</h3>
        ${(a.open_reports || []).map(r => `
          <div class="ui-card" style="margin-bottom:8px">
            <div><strong>MCQ #${r.mcq_id}</strong> (${r.reason}): ${r.details || r.mcq_question}</div>
            <button type="button" class="ui-btn ui-btn--secondary" style="margin-top:8px" onclick="adm.resolveRep(${r.id})">Mark Fixed</button>
          </div>`).join('') || '<p>No open reports.</p>'}`;
    },

    async modMcq(id, approve) {
      await api('/api/admin/mcq/approve', { method: 'POST', body: { mcq_id: id, approve } });
      this.renderContent(document.getElementById('adm-content'));
    },

    async resolveRep(id) {
      await api('/api/admin/report/resolve', { method: 'POST', body: { report_id: id, status: 'fixed' } });
      this.renderContent(document.getElementById('adm-content'));
    },

    async renderAnalytics(host) {
      const [fn, ia] = await Promise.all([api('/api/admin/analytics/funnel'), api('/api/v1/admin/item-analysis?set=A')]);
      const f = fn.data || {};
      const items = ia.data || [];
      host.innerHTML = `
        <div class="pl-dash-grid" style="margin-bottom:16px">
          <div class="ui-card"><strong>Signups (non-internal)</strong><div style="font-size:22px">${f.signups ?? 0}</div></div>
          <div class="ui-card"><strong>First Attempt</strong><div style="font-size:22px">${f.first_attempt_users ?? 0}</div></div>
          <div class="ui-card"><strong>First Mock</strong><div style="font-size:22px">${f.first_mock_users ?? 0}</div></div>
        </div>
        <h3>Item Analysis (n &ge; 20 flagged first)</h3>
        ${items.slice(0, 15).map(x => `<div class="ui-card" style="margin-bottom:8px"><strong>#${x.question_id} (${x.chapter_code})</strong> · n=${x.n} · p=${x.difficulty_index ?? '-'} ${x.flagged ? `<span class="ui-badge ui-badge--danger">${(x.reasons||[]).join('; ')}</span>` : '<span class="ui-badge ui-badge--success">OK</span>'}</div>`).join('') || '<div class="ui-empty">No items with sufficient sample yet.</div>'}`;
    },

    async renderSystem(host) {
      const env = await api('/api/admin/system/env-check');
      const chk = env.data || {};
      const flags = env.flags || {};
      host.innerHTML = `
        <div class="ui-card" style="margin-bottom:14px">
          <h3>Environment Checklist (Configured / Missing)</h3>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            ${Object.entries(chk).map(([k, v]) => `<span class="ui-badge ${v ? 'ui-badge--success' : 'ui-badge--danger'}">${k}: ${v ? 'Set' : 'Missing'}</span>`).join('')}
          </div>
        </div>
        <div class="ui-card" style="margin-bottom:14px">
          <h3>Controls</h3>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <button type="button" class="ui-btn ui-btn--secondary" onclick="api('/api/admin/cache/clear', {method:'POST', body:{}}).then(() => alert('Cache cleared'))">Clear Cache</button>
            <a class="ui-btn ui-btn--secondary" href="/api/admin/backup" target="_blank">Download DB Backup</a>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="adm.toggleFlag('maintenance_mode', '${flags.maintenance_mode === '1' ? '0' : '1'}')">Maintenance Mode: ${flags.maintenance_mode === '1' ? 'ON' : 'OFF'}</button>
          </div>
        </div>`;
    },

    async toggleFlag(key, value) {
      await api('/api/admin/flags', { method: 'POST', body: { key, value } });
      this.renderSystem(document.getElementById('adm-content'));
    },

    async renderAudit(host) {
      const d = await api('/api/admin/audit?limit=50');
      const rows = d.data || [];
      host.innerHTML = `
        <div style="margin-bottom:12px">
          <a class="ui-btn ui-btn--secondary" href="/api/admin/audit?format=csv">Export CSV</a>
        </div>
        <div class="adm-table-wrap ui-card">
          <table class="adm-table">
            <thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Target</th><th>Reason</th></tr></thead>
            <tbody>
              ${rows.map(r => `<tr><td>${String(r.created_at).slice(0, 19)}</td><td>${r.actor_handle || '-'}</td><td>${r.action}</td><td>${r.target_type || ''}:${r.target_id || ''}</td><td>${r.reason || ''}</td></tr>`).join('')}
            </tbody>
          </table>
        </div>`;
    },
  };

  window.adm = adm;
  adm.init();
})();
