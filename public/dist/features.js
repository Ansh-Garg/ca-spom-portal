(()=>{(function(){let d=e=>{try{return Number(e).toLocaleString("en-IN")}catch{return String(e)}},l={stack:[],lastFocused:null,open(e,t){if(!e)return;this.lastFocused=document.activeElement,this.stack.includes(e)||this.stack.push(e),e._onCloseCb=t,e.classList.add("active","open"),document.body.classList.add("modal-open");try{history.pushState({plOverlay:!0},"")}catch{}let s=e.querySelector('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])');s&&setTimeout(()=>s.focus(),30)},closeTop(){let e=this.stack.pop();if(!e)return!1;if(e.classList.remove("active","open"),typeof e._onCloseCb=="function"&&e._onCloseCb(),this.stack.length===0&&(document.body.classList.remove("modal-open"),this.lastFocused&&typeof this.lastFocused.focus=="function"))try{this.lastFocused.focus()}catch{}return!0}};window.plOverlayMgr=l,window.addEventListener("keydown",e=>{e.key==="Escape"&&l.stack.length>0?(e.preventDefault(),l.closeTop()):e.key==="?"&&!["INPUT","TEXTAREA","SELECT"].includes(document.activeElement?.tagName)&&window.app&&window.app.isAuthenticated&&window.plFeatures.openShortcutsModal()}),window.addEventListener("popstate",()=>{l.stack.length>0&&l.closeTop()}),window.visualViewport&&window.visualViewport.addEventListener("resize",()=>{let e=window.visualViewport,t=Math.max(0,window.innerHeight-e.height);document.documentElement.style.setProperty("--kb-offset",`${t}px`)}),"serviceWorker"in navigator&&window.addEventListener("load",()=>{navigator.serviceWorker.register("/sw.js").catch(()=>{})}),document.addEventListener("click",e=>{let t=e.target.closest("[data-pl-tooltip]");if(document.querySelectorAll(".ui-tooltip-pop.open").forEach(i=>i.remove()),!t)return;e.stopPropagation();let s=document.createElement("div");s.className="ui-tooltip-pop open",s.textContent=t.getAttribute("data-pl-tooltip"),document.body.appendChild(s);let o=t.getBoundingClientRect(),a=Math.min(window.innerHeight-s.offsetHeight-12,o.bottom+8),n=Math.max(12,Math.min(window.innerWidth-s.offsetWidth-12,o.left));s.style.top=`${Math.max(12,a)}px`,s.style.left=`${n}px`});let f={prefs:{theme:"system",density:"comfortable",font_size:"md",daily_goal:20,preferred_set:"A",exam_date:"",prefs:{}},_lastUndoMistakes:null,async initAfterAuth(){if(!window.app||!window.app.isAuthenticated)return;if(await this.loadDashboardSummary(),(window.app.userProfile||{}).auth_type==="guest"&&window.app.authConfig?.google_enabled){let t=Number(localStorage.getItem("pl_guest_sessions")||"0")+1;localStorage.setItem("pl_guest_sessions",String(t));let s=Number(localStorage.getItem("pl_google_nudge_dismissed_until")||"0");t>=3&&Date.now()>s&&this.showGoogleNudgeBanner()}this.renderAdminNavIfAllowed(),this.setupMockTabSwitchGuard()},can(e){let t=window.app?.entitlements||{};return!t||Object.keys(t).length===0?!0:!!(t[e]&&t[e].enabled)},applyPreferences(e){let t=e.theme||"system";try{localStorage.setItem("spom_theme",t)}catch{}let s=t==="system"?window.matchMedia&&window.matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light":t;document.documentElement.setAttribute("data-theme",s),window.app&&typeof window.app.renderAuthGoogleButton=="function"&&(window.app.renderAuthGoogleButton(),window.app.renderGoogleSignInButton());let o=e.prefs||{};document.body.setAttribute("data-density",o.density||"comfortable"),document.body.setAttribute("data-font",o.font_size||"md")},renderAdminNavIfAllowed(){let e=["owner","admin"].includes((window.app?.userProfile?.role||"").toLowerCase()),t=document.getElementById("nav-admin-btn");t&&(t.style.display=e?"inline-flex":"none");let s=document.getElementById("nav-studio");s&&(s.style.display=e?"inline-flex":"none")},showGoogleNudgeBanner(){if(window.app?.practiceState?.active||window.app?.mockExam?.active)return;let e=document.getElementById("google-nudge-banner");e&&(e.style.display="flex")},handleMobilePracticePrimary(){if(!window.app)return;(window.app.practiceState||{}).isAnswerChecked?window.app.nextPracticeQuestion():window.app.checkPracticeAnswer(),this.syncMobilePracticeButton()},syncMobilePracticeButton(){let e=document.getElementById("btn-practice-primary-mobile");if(!e||!window.app)return;let t=window.app.practiceState||{},s=t.questions||[],o=t.currentIndex>=s.length-1;t.isAnswerChecked?(e.textContent=o?"Finish":"Next \u2192",e.disabled=!1):(e.textContent="Check Answer",e.disabled=!t.selectedOption)},async loadDashboardSummary(){let e=document.getElementById("pl-dashboard-enhanced");if(!(!e||!window.app?.isAuthenticated)){e.innerHTML=`<div class="pl-dash-grid">${'<div class="ui-card"><div class="ui-skeleton" style="height:90px"></div></div>'.repeat(4)}</div>`;try{let t=window.app.currentSet||"A",o=await(await window.app.apiFetch(`/api/v1/dashboard?set=${t}`)).json();if(!o.success||!o.data)return;let a=o.data,n=a.today_plan||null;a.preferences&&(this.prefs=a.preferences,this.applyPreferences(a.preferences),!a.preferences.onboarding_done&&!this._onboardingShown&&(this._onboardingShown=!0,this.openOnboardingWizard())),a.counts&&document.getElementById("stat-total-q")&&(document.getElementById("stat-total-q").textContent=a.counts.total_mcqs);let i=a.study_plan||{},b=a.readiness_estimate||{},c=a.cohorts||{},g="Set exam date in Settings";i.days_left!==null&&i.days_left!==void 0&&(g=i.days_left<0?"Exam passed / set next attempt":`${d(i.days_left)} days left \xB7 ${d(i.recommended_daily)} Qs/day`);let h=Math.min(100,Math.round((a.today_count||0)/Math.max(1,a.daily_goal||20)*100)),p=a.heatmap_view||{mode:"onboarding",window_days:0,label:"Set your exam date to track consistency",show_heatmap:!1},y="";if(p.mode==="countdown")y=`
            <div class="ui-card" id="pl-heatmap-card" data-heatmap-mode="countdown">
              <div style="font-size:12px;color:var(--ds-text-muted)">Exam Countdown \xB7 Set ${t}</div>
              <div style="font-size:24px;font-weight:800;margin:6px 0">${d(i.days_left)} days left</div>
              <p style="font-size:13px;color:var(--ds-text-muted);margin:0 0 10px">Final stretch \u2014 focus on full mocks and due reviews.</p>
              <button type="button" class="ui-btn ui-btn--primary" onclick="plFeatures.openMockPreTest('${t}', 'full_mock_50')">Start Mock</button>
            </div>`;else if(p.mode==="passed")y=`
            <div class="ui-card" id="pl-heatmap-card" data-heatmap-mode="passed">
              <div style="font-size:12px;color:var(--ds-text-muted)">Study Consistency</div>
              <div style="font-size:16px;font-weight:700;margin:6px 0">${p.label}</div>
              <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.openSettingsPage('prefs')">Update Exam Date</button>
            </div>`;else if(!p.show_heatmap)y=`
            <div class="ui-card" id="pl-heatmap-card" data-heatmap-mode="onboarding">
              <div style="font-size:12px;color:var(--ds-text-muted)">Study Consistency</div>
              <div style="font-size:15px;font-weight:600;margin:6px 0">${p.label}</div>
              <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.openSettingsPage('prefs')">Set Exam Date</button>
            </div>`;else{let u=Math.max(1,Math.min(90,Number(p.window_days||90))),S=[],T=new Date;for(let w=u-1;w>=0;w--){let k=new Date(T.getTime()-w*864e5).toISOString().slice(0,10),v=a.heatmap?.[k]||0,M=v===0?0:v<5?1:v<15?2:3;S.push(`<div class="pl-heat-cell" data-lvl="${M}" title="${k}: ${v} Qs"></div>`)}y=`
            <div class="ui-card" id="pl-heatmap-card" data-heatmap-mode="${p.mode}">
              <div style="font-size:12px;color:var(--ds-text-muted);margin-bottom:6px">Study Consistency \xB7 ${p.label}</div>
              <div class="pl-heatmap">${S.join("")}</div>
            </div>`}let r=(a.weak_chapters||[]).length?a.weak_chapters.map(u=>`
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:6px 0;border-bottom:1px solid var(--ds-border)">
                <span style="font-size:13px">${u.name} (${u.accuracy}%)</span>
                <button type="button" class="ui-btn ui-btn--secondary" style="min-height:36px;padding:0 10px" onclick="app.showTab('practice'); app.startPracticeSession('chapter', 10, '${u.code}')">Drill</button>
              </div>`).join(""):'<div class="ui-empty" style="padding:12px">No weak chapters yet \u2014 keep practicing!</div>',m=a.resume_practice?`<button type="button" class="ui-btn ui-btn--primary" onclick="plFeatures.resumePracticeSession()">Resume Practice (Q${(a.resume_practice.current_index||0)+1})</button>`:a.resume_mock?'<button type="button" class="ui-btn ui-btn--primary" onclick="plFeatures.resumeMockSession()">Resume Active Mock</button>':`<button type="button" class="ui-btn ui-btn--primary" onclick="app.showTab('practice'); app.startPracticeSession('mixed', 10)">Quick 10Q Drill</button>`,$=a.preferences?.prefs?.achievements!==!1?`
          <div class="ui-card">
            <h4 style="margin:0 0 8px">Achievements</h4>
            <div style="display:flex;gap:8px;flex-wrap:wrap">
              ${(a.achievements||[]).map(u=>`<span class="ui-badge ${u.unlocked?"ui-badge--success":""}" title="${u.desc}">${u.unlocked?"\u2713":"\u25CB"} ${u.title}</span>`).join("")}
            </div>
          </div>`:"",_=n?`
          <div class="ui-card pl-today-card" style="margin-bottom:14px">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px">
              <div>
                <div style="font-size:12px;color:var(--ds-text-muted)">Today's Plan (Set ${t}) <span data-pl-tooltip="Built from your due spaced-repetition items, Mistakes Book, and highest-weight unseen chapters." style="cursor:help">\u24D8</span></div>
                <div style="font-size:17px;font-weight:700">${d(n.done_today)} / ${d(n.daily_target)} questions completed today</div>
              </div>
              <button type="button" class="ui-btn ui-btn--primary" onclick="plFeatures.startTodaySession()">Start Today's Session</button>
            </div>
            ${(n.blocks||[]).length?`<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">${n.blocks.map(u=>`<span class="ui-badge">${u.label}: ${d(u.count)} (~${d(u.est_minutes)}m)</span>`).join("")}</div>`:""}
            ${n.diagnosis&&n.diagnosis.sample_size>0?`<div style="margin-top:10px;font-size:13px;color:var(--ds-text-muted)"><strong>Diagnosis:</strong> ${n.diagnosis.label} \u2014 ${n.diagnosis.evidence} <em>${n.diagnosis.action}</em></div>`:""}
            ${(n.needle_movers||[]).length?`<div style="margin-top:10px;font-size:13px"><strong>What moves the needle most:</strong> ${n.needle_movers.map(u=>`<span class="ui-badge">${u.chapter} (+~${u.expected_marks_gain}m / ${u.est_hours}h)</span>`).join(" ")}</div>`:""}
            ${n.exam_day_mode&&n.exam_day_plan?`<div style="margin-top:10px;padding:10px;border-radius:var(--rad-md);background:var(--ds-warning-bg);font-size:13px"><strong>Exam-Day Mode (${d(n.exam_day_plan.days_left??0)}d left):</strong> ${n.exam_day_plan.focus}</div>`:""}
          </div>`:"";e.innerHTML=`
          ${_}
          <div class="pl-dash-grid">
            <div class="ui-card">
              <div style="font-size:12px;color:var(--ds-text-muted)">Study Plan &amp; Readiness <span data-pl-tooltip="${b.method||"Estimated from accuracy and coverage."}" style="cursor:help">\u24D8</span></div>
              <div style="font-size:18px;font-weight:700;margin:4px 0">${g}</div>
              <div style="font-size:13px;margin:4px 0">Readiness: <strong>${b.label||"Not enough data yet"}</strong></div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px">
                <span class="ui-badge ui-badge--success">\u{1F525} ${d(a.streak_days)}d streak${a.grace_used?" (grace)":""}</span>
                <span class="ui-badge">Unseen: ${d(c.unseen||0)}</span>
                <span class="ui-badge">Mastered: ${d(c.mastered||0)}</span>
                <span class="ui-badge">Due: ${d(a.revision_due_count)}</span>
              </div>
            </div>
            <div class="ui-card">
              <div style="display:flex;justify-content:space-between;align-items:center">
                <div>
                  <div style="font-size:12px;color:var(--ds-text-muted)">Daily Goal</div>
                  <div style="font-size:22px;font-weight:700">${d(a.today_count)} / ${d(a.daily_goal)} Qs</div>
                </div>
                <span class="ui-badge">${h}%</span>
              </div>
              <div class="ui-progress" style="margin:10px 0"><div class="ui-progress__fill" style="width:${h}%"></div></div>
              <div style="display:flex;gap:8px;flex-wrap:wrap">${m}</div>
            </div>
            ${y}
            <div class="ui-card">
              <div style="font-size:12px;color:var(--ds-text-muted);margin-bottom:6px">Weak Chapters (One-Click Drill)</div>
              ${r}
            </div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px">
            <button type="button" class="ui-btn ui-btn--secondary" onclick="app.showTab('practice'); app.startPracticeSession('mixed', 10)">Start 10 Qs</button>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="app.showTab('practice'); app.startPracticeSession('mixed', 25)">Start 25 Qs</button>
            <button type="button" class="ui-btn ui-btn--primary" onclick="app.startMockTest(app.currentSet || 'A', 'full_mock_50')">Full Mock</button>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.openReviewQueue()">Review Queue</button>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.openNotesDrawer()">My Notes</button>
            <button type="button" class="ui-btn ui-btn--ghost" onclick="plFeatures.openRevisionSheet()">Revision Sheet</button>
            <button type="button" class="ui-btn ui-btn--ghost" onclick="plFeatures.openMethodologyModal()">Methodology</button>
            <button type="button" class="ui-btn ui-btn--ghost" onclick="plFeatures.openCommandPalette()">Search (Ctrl+K)</button>
            <button type="button" class="ui-btn ui-btn--ghost" onclick="plFeatures.openSettingsModal()">Settings</button>
            <button type="button" class="ui-btn ui-btn--ghost" onclick="plFeatures.openShortcutsModal()">Shortcuts</button>
          </div>
          ${$}
        `}catch{e.innerHTML=""}}},async openSettingsModal(e="profile"){return this.openSettingsPage(e)},async _openLegacySettingsModal(e="profile"){let t=document.getElementById("pl-settings-modal");t&&(l.open(t),this.switchSettingsTab(e),await this.loadSettingsData())},switchSettingsTab(e){document.querySelectorAll("#pl-settings-tabs .ui-tab").forEach(t=>t.classList.toggle("active",t.dataset.tab===e)),document.querySelectorAll(".pl-settings-pane").forEach(t=>{t.style.display=t.dataset.pane===e?"block":"none"})},async loadSettingsData(){let e=window.app?.userProfile||{},t=document.getElementById("set-prof-handle");t&&(t.textContent=`@${e.handle||e.user_id||"guest"}`);let s=document.getElementById("set-prof-type");s&&(s.textContent=e.auth_type==="google"?"Google Account":"Guest Account");let o=document.getElementById("set-display-name");o&&(o.value=e.display_name||e.name||"");let a=this.prefs||{},n=document.getElementById("pref-set");n&&(n.value=a.preferred_set||"A");let i=document.getElementById("pref-theme");i&&(i.value=a.theme||"system");let b=document.getElementById("pref-goal");b&&(b.value=a.daily_goal||20);let c=document.getElementById("pref-exam-date");c&&(c.value=a.exam_date||"");let g=document.getElementById("pref-density");g&&(g.value=a.prefs?.density||"comfortable");let h=document.getElementById("pref-font");h&&(h.value=a.prefs?.font_size||"md");try{let y=await(await window.app.apiFetch("/api/user/sessions")).json(),r=document.getElementById("set-sessions-list");r&&y.success&&(r.innerHTML=(y.sessions||[]).map(m=>`
            <div style="display:flex;justify-content:space-between;align-items:center;padding:8px 0;border-bottom:1px solid var(--ds-border)">
              <div style="font-size:13px"><strong>${(m.user_agent||"Browser").slice(0,40)}</strong><br><span style="color:var(--ds-text-muted)">IP: ${m.ip_address||"-"} \xB7 Expires: ${String(m.expires_at).slice(0,10)}</span></div>
              <button type="button" class="ui-btn ui-btn--danger" style="min-height:36px" onclick="plFeatures.revokeSession(${m.id})">Revoke</button>
            </div>`).join("")||'<div class="ui-empty">No active sessions found.</div>')}catch{}},async savePreferencesForm(e){e.preventDefault();let t={preferred_set:document.getElementById("pref-set")?.value||"A",theme:document.getElementById("pref-theme")?.value||"system",daily_goal:Number(document.getElementById("pref-goal")?.value||20),exam_date:document.getElementById("pref-exam-date")?.value||"",onboarding_done:1,prefs:{density:document.getElementById("pref-density")?.value||"comfortable",font_size:document.getElementById("pref-font")?.value||"md",achievements:document.getElementById("pref-achievements")?.checked!==!1}},o=await(await window.app.apiFetch("/api/user/preferences",{method:"POST",body:t})).json();o.success&&(this.prefs=o.data,this.applyPreferences(o.data),window.app.showToast("Preferences saved!","success"),this.loadDashboardSummary())},async revokeSession(e){await window.app.apiFetch("/api/user/sessions/revoke",{method:"POST",body:{session_id:e}}),this.loadSettingsData()},async exportUserJson(){let t=await(await window.app.apiFetch("/api/user/export")).json(),s=new Blob([JSON.stringify(t.data||t,null,2)],{type:"application/json"}),o=document.createElement("a");o.href=URL.createObjectURL(s),o.download=`prepledger-export-${Date.now()}.json`,o.click()},async confirmDeleteAccount(){let e=(document.getElementById("set-delete-confirm")?.value||"").trim(),s=await(await window.app.apiFetch("/api/user/delete",{method:"POST",body:{confirm_handle:e}})).json();s.success?location.reload():window.app.showToast(s.error||"Handle confirmation mismatch","error")},openOnboardingWizard(){let e=document.getElementById("pl-onboarding-modal");e&&l.open(e)},async finishOnboarding(e=!1){let t=e?{onboarding_done:1}:{preferred_set:document.getElementById("onb-set")?.value||"A",exam_date:document.getElementById("onb-exam")?.value||"",daily_goal:Number(document.getElementById("onb-goal")?.value||20),theme:document.getElementById("onb-theme")?.value||"system",onboarding_done:1};await window.app.apiFetch("/api/user/preferences",{method:"POST",body:t}).catch(()=>{}),this.applyPreferences(t),l.closeTop(),this.loadDashboardSummary()},openReportModal(e){this._reportMcqId=e;let t=document.getElementById("pl-report-modal");t&&l.open(t)},async submitQuestionReport(e){if(e.preventDefault(),!this._reportMcqId)return;let t=document.getElementById("rep-reason")?.value||"wrong_key",s=document.getElementById("rep-details")?.value||"";(await(await window.app.apiFetch("/api/practice/report",{method:"POST",body:{mcq_id:this._reportMcqId,reason:t,details:s}})).json()).success&&(l.closeTop(),window.app.showToast("Report submitted to admin queue. Thank you!","success"))},async resumePracticeSession(){let t=await(await window.app.apiFetch("/api/practice/session")).json();t.success&&t.data&&window.app&&(window.app.showToast("Resuming saved practice session...","info"),window.app.showTab("practice"),window.app.startPracticeSession(t.data.mode||"mixed",(t.data.question_ids||[]).length||10))},setupMockTabSwitchGuard(){document.addEventListener("visibilitychange",()=>{document.hidden&&window.app?.mockExam?.active&&(window.app.mockExam.tabSwitches=(window.app.mockExam.tabSwitches||0)+1)}),window.addEventListener("beforeunload",e=>{window.app?.mockExam?.active&&(e.preventDefault(),e.returnValue="")})},openCalculatorModal(){let e=document.getElementById("pl-calc-modal");e&&l.open(e)},openShortcutsModal(){let e=document.getElementById("pl-shortcuts-modal");e&&l.open(e)},toggleMobileMockPalette(){let e=document.querySelector("#mock-exam-view .palette-panel, #mock-palette-panel");e&&(e.classList.add("mock-palette-drawer"),e.classList.toggle("open"))},async loadAdminOverview(){let e=document.getElementById("pl-admin-panel-body");if(e){e.innerHTML='<div class="ui-skeleton" style="height:120px"></div>';try{let s=await(await window.app.apiFetch("/api/admin/overview")).json();if(!s.success){e.innerHTML=`<div class="ui-empty">${s.error||"Admin access required"}</div>`;return}let o=s.data,a=tp?`
          <div class="ui-card pl-today-card" style="margin-bottom:14px">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px">
              <div>
                <div style="font-size:12px;color:var(--ds-text-muted)">Today's Plan (Set ${set}) <span data-pl-tooltip="Built from your due spaced-repetition items, Mistakes Book, and highest-weight unseen chapters." style="cursor:help">\u24D8</span></div>
                <div style="font-size:17px;font-weight:700">${d(tp.done_today)} / ${d(tp.daily_target)} questions completed today</div>
              </div>
              <button type="button" class="ui-btn ui-btn--primary" onclick="plFeatures.startTodaySession()">Start Today's Session</button>
            </div>
            ${(tp.blocks||[]).length?`<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">${tp.blocks.map(n=>`<span class="ui-badge">${n.label}: ${d(n.count)} (~${d(n.est_minutes)}m)</span>`).join("")}</div>`:""}
            ${tp.diagnosis&&tp.diagnosis.sample_size>0?`<div style="margin-top:10px;font-size:13px;color:var(--ds-text-muted)"><strong>Diagnosis:</strong> ${tp.diagnosis.label} \u2014 ${tp.diagnosis.evidence} <em>${tp.diagnosis.action}</em></div>`:""}
            ${(tp.needle_movers||[]).length?`<div style="margin-top:10px;font-size:13px"><strong>What moves the needle most:</strong> ${tp.needle_movers.map(n=>`<span class="ui-badge">${n.chapter} (+~${n.expected_marks_gain}m / ${n.est_hours}h)</span>`).join(" ")}</div>`:""}
            ${tp.exam_day_mode&&tp.exam_day_plan?`<div style="margin-top:10px;padding:10px;border-radius:var(--rad-md);background:var(--ds-warning-bg);font-size:13px"><strong>Exam-Day Mode (${d(tp.exam_day_plan.days_left??0)}d left):</strong> ${tp.exam_day_plan.focus}</div>`:""}
          </div>`:"";e.innerHTML=`
          ${a}
          <div class="pl-dash-grid">
            <div class="ui-card"><strong>Total Users</strong><div style="font-size:24px">${d(o.total_users)}</div></div>
            <div class="ui-card"><strong>Active Today</strong><div style="font-size:24px">${d(o.active_today)}</div></div>
            <div class="ui-card"><strong>Failed-Login Spikes</strong><div style="font-size:24px">${d(o.failed_login_spikes)}</div></div>
            <div class="ui-card"><strong>Open Question Reports</strong><div style="font-size:24px">${d((o.open_reports||[]).length)}</div></div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:16px">
            <a class="ui-btn ui-btn--secondary" href="/api/admin/backup" target="_blank">Download DB Backup</a>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.clearServerCache()">Clear Server Cache</button>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.loadSystemHealth()">System Health (24h)</button>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.loadItemAnalysis()">Item Analysis (n&ge;20)</button>
          </div>
          <div id="pl-admin-health-box" style="margin-bottom:14px"></div>
          <h4>Pending User MCQs (${(o.pending_mcqs||[]).length})</h4>
          ${(o.pending_mcqs||[]).map(n=>`
            <div class="ui-card" style="margin-bottom:8px">
              <div><strong>#${n.id} (${n.set_name}/${n.chapter_code})</strong>: ${n.question}</div>
              <div style="display:flex;gap:8px;margin-top:8px">
                <button type="button" class="ui-btn ui-btn--primary" onclick="plFeatures.moderateMcq(${n.id}, true)">Approve</button>
                <button type="button" class="ui-btn ui-btn--danger" onclick="plFeatures.moderateMcq(${n.id}, false)">Reject</button>
              </div>
            </div>`).join("")||"<p>No pending MCQs.</p>"}
          <h4>Question Reports (${(o.open_reports||[]).length})</h4>
          ${(o.open_reports||[]).map(n=>`
            <div class="ui-card" style="margin-bottom:8px">
              <div><strong>MCQ #${n.mcq_id}</strong> (${n.reason}) by @${n.handle||"user"}: ${n.details||n.mcq_question}</div>
              <button type="button" class="ui-btn ui-btn--secondary" style="margin-top:8px" onclick="plFeatures.resolveReport(${n.id})">Mark Resolved</button>
            </div>`).join("")||"<p>No open reports.</p>"}
          <h4>Potential Duplicate Questions (${(o.duplicate_mcqs||[]).length})</h4>
          <div class="table-scroll-wrap"><table style="width:100%;font-size:13px"><tr><th>Orig ID</th><th>Dup ID</th><th>Set/Chap</th><th>Snippet</th></tr>
            ${(o.duplicate_mcqs||[]).slice(0,15).map(n=>`<tr><td>#${n.original_id}</td><td>#${n.duplicate_id}</td><td>${n.set_name}/${n.chapter_code}</td><td>${n.snippet}</td></tr>`).join("")}
          </table></div>
        `}catch{e.innerHTML='<div class="ui-empty">Failed to load admin overview.</div>'}}},async moderateMcq(e,t){let s=t?"":prompt("Reason for rejection (optional):")||"Needs revision";await window.app.apiFetch("/api/admin/mcq/approve",{method:"POST",body:{mcq_id:e,approve:t,reject_reason:s}}),this.loadAdminOverview()},async resolveReport(e){await window.app.apiFetch("/api/admin/report/resolve",{method:"POST",body:{report_id:e,status:"resolved"}}),this.loadAdminOverview()},async clearServerCache(){let t=await(await window.app.apiFetch("/api/admin/cache/clear",{method:"POST",body:{}})).json();window.app.showToast(t.message||"Cache cleared","success")},async loadSystemHealth(){let e=document.getElementById("pl-admin-health-box");if(!e)return;let s=await(await window.app.apiFetch("/api/admin/system-health?hours=24")).json();if(!s.success)return;let o=s.data;e.innerHTML=`<div class="ui-card"><strong>System Health (24h):</strong> ${d(o.total_requests)} reqs \xB7 p50 ${o.p50_ms}ms \xB7 p95 ${o.p95_ms}ms \xB7 p99 ${o.p99_ms}ms \xB7 Errors ${(o.error_rate*100).toFixed(2)}% \xB7 Cache hit ${(o.cache_hit_rate*100).toFixed(1)}%</div>`},async loadItemAnalysis(){let e=document.getElementById("pl-admin-health-box");if(!e)return;let t=window.app?.currentSet||"A",o=await(await window.app.apiFetch(`/api/v1/admin/item-analysis?set=${t}`)).json();if(!o.success)return;let a=o.data||[];e.innerHTML=`<div class="ui-card"><strong>Item Analysis (Set ${t}, n&ge;20 flagged first):</strong>${a.length?a.slice(0,10).map(n=>`<div style="padding:6px 0;border-bottom:1px solid var(--ds-border);font-size:13px"><strong>#${n.question_id} (${n.chapter_code})</strong> \xB7 n=${n.n} \xB7 p=${n.difficulty_index??"-"} ${n.flagged?`<span class="ui-badge ui-badge--danger">${(n.reasons||[]).join("; ")}</span>`:'<span class="ui-badge ui-badge--success">OK</span>'}</div>`).join(""):'<p style="margin:6px 0 0">Not enough attempts yet (requires n&ge;5 to preview, n&ge;20 to flag).</p>'}</div>`},_ensureModal(e,t,s){let o=document.getElementById(e);return o||(o=document.createElement("div"),o.id=e,o.className="ui-modal-backdrop",o.setAttribute("role","dialog"),o.setAttribute("aria-modal","true"),o.innerHTML=`
          <div class="ui-modal" style="max-width:680px;width:95vw;max-height:85vh;overflow-y:auto">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">
              <h3 class="pl-dyn-title" style="margin:0"></h3>
              <button type="button" class="ui-btn ui-btn--ghost" onclick="plOverlayMgr.closeTop()" aria-label="Close">\u2715</button>
            </div>
            <div class="pl-dyn-body"></div>
          </div>`,document.body.appendChild(o)),o.querySelector(".pl-dyn-title").textContent=t,o.querySelector(".pl-dyn-body").innerHTML=s,l.open(o),o},async startTodaySession(){let e=window.app?.currentSet||"A";window.app.showTab("practice"),await window.app.startPracticeSession("mixed",15)},async openReviewQueue(){let e=window.app?.currentSet||"A",t=this._ensureModal("pl-review-queue-modal","Unified Review Queue",'<div class="ui-skeleton" style="height:100px"></div>');try{let a=(await(await window.app.apiFetch(`/api/v1/review/queue?set=${e}&limit=25`)).json()).data||[];t.querySelector(".pl-dyn-body").innerHTML=a.length?'<p style="font-size:13px;color:var(--ds-text-muted)">Prioritises due spaced-repetition questions, unrevised Mistakes Book items, and starred bookmarks.</p>'+a.map(n=>`
              <div class="ui-card" style="margin-bottom:8px">
                <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:4px">
                  <span class="ui-badge">${n.chapter_code}</span>
                  ${n.is_due?'<span class="ui-badge ui-badge--danger">Due</span>':""}
                  ${n.is_mistake?'<span class="ui-badge">Mistake</span>':""}
                  ${n.is_starred?'<span class="ui-badge">Starred</span>':""}
                  <span class="ui-badge">${n.review_status||"Reviewed"}</span>
                </div>
                <div style="font-size:14px">${String(n.question_text||"").slice(0,180)}</div>
              </div>`).join("")+`<button type="button" class="ui-btn ui-btn--primary" style="width:100%" onclick="plOverlayMgr.closeTop(); app.showTab('practice'); app.startPracticeSession('mistakes', 15)">Start Review Drill</button>`:'<div class="ui-empty">Your review queue is clear. Keep practising to build spaced-repetition items.</div>'}catch{t.querySelector(".pl-dyn-body").innerHTML='<div class="ui-empty">Could not load review queue.</div>'}},async openNotesDrawer(e=""){let t=this._ensureModal("pl-notes-modal","My Private Notes",'<div class="ui-skeleton" style="height:100px"></div>');try{let a=(await(await window.app.apiFetch(`/api/v1/notes?q=${encodeURIComponent(e)}`)).json()).data||[],n=t.querySelector(".pl-dyn-body");n.innerHTML=`
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px">
            <input id="pl-notes-search" type="search" placeholder="Search notes..." value="${e.replace(/"/g,"&quot;")}" style="flex:1;min-height:44px;padding:8px 12px;border:1px solid var(--ds-border);border-radius:var(--rad-md);background:var(--ds-surface);color:var(--ds-text)">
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
          ${a.map(i=>`
            <div class="ui-card" style="margin-bottom:8px">
              <div style="display:flex;justify-content:space-between;align-items:center">
                <strong>${i.title||i.target_id} <span class="ui-badge">${i.target_type}:${i.target_id}</span></strong>
                <button type="button" class="ui-btn ui-btn--ghost" onclick="plFeatures.deleteNoteById(${i.id})">Delete</button>
              </div>
              <p style="margin:6px 0 0;font-size:14px;white-space:pre-wrap">${i.body}</p>
            </div>`).join("")||'<div class="ui-empty">No saved notes yet.</div>'}
        `}catch{t.querySelector(".pl-dyn-body").innerHTML='<div class="ui-empty">Sign in to use private notes.</div>'}},async saveNoteFromDrawer(e){e.preventDefault();let t=document.getElementById("pl-note-type")?.value||"handbook",s=document.getElementById("pl-note-target")?.value||"",o=document.getElementById("pl-note-title")?.value||"",a=document.getElementById("pl-note-body")?.value||"";await window.app.apiFetch("/api/v1/notes",{method:"POST",body:{target_type:t,target_id:s,title:o,body:a}}),this.openNotesDrawer()},async deleteNoteById(e){await window.app.apiFetch(`/api/v1/notes?id=${e}`,{method:"DELETE"}),this.openNotesDrawer()},async exportNotesMd(){let s=((await(await window.app.apiFetch("/api/v1/notes")).json()).data||[]).map(n=>`## ${n.title||n.target_id} (${n.target_type}:${n.target_id})

${n.body}
`).join(`
---

`),o=new Blob([s||`# PrepLedger Notes

No notes yet.
`],{type:"text/markdown"}),a=document.createElement("a");a.href=URL.createObjectURL(o),a.download=`prepledger-notes-${Date.now()}.md`,a.click()},openMethodologyModal(){this._ensureModal("pl-methodology-modal","Methodology, Sources & Scoring",`
        <div style="font-size:14px;line-height:1.6">
          <p><strong>Independent Study Aid:</strong> PrepLedger is an independent CA Final SPOM practice tool and is not affiliated with ICAI or TCS iON.</p>
          <p><strong>Spaced-Repetition Memory Model:</strong> Each question tracks stability, difficulty, and retrievability using a power-law forgetting curve. Confidence (Sure / Unsure / Guess) and response time adjust intervals; items marked <em>Guess</em> or answered incorrectly reset to a 1-day review.</p>
          <p><strong>Readiness Estimate:</strong> Requires at least 10 answered questions and combines 75% accuracy with 25% syllabus coverage. Always labelled as an estimate.</p>
          <p><strong>Sources &amp; Faculty Attribution:</strong> Questions and statutory notes draw on ICAI BoS modules, TCS iON exam recalls, and publicly referenced faculty materials including CA Harsh Gupta, CA Shubham Singhal, and CA Sankalp Kanstiya.</p>
          <p><strong>Review Statuses:</strong> Questions carry <code>Draft</code>, <code>Reviewed</code>, or <code>Verified</code> status plus amendment notices when statutory thresholds change.</p>
        </div>
      `)},async openRevisionSheet(){let e=window.app?.currentSet||"A",t=this._ensureModal("pl-revision-sheet-modal",`One-Page Revision Sheet (Set ${e})`,'<div class="ui-skeleton" style="height:100px"></div>');try{let a=(await(await window.app.apiFetch(`/api/v1/today?set=${e}`)).json()).data||{};t.querySelector(".pl-dyn-body").innerHTML=`
          <div class="pl-print-sheet" style="font-size:13px;line-height:1.5">
            <p><strong>Set ${e} Focus Summary</strong> \xB7 Due reviews: ${d(a.due_now||0)} \xB7 Unseen: ${d(a.unseen||0)}</p>
            <h4>Priority Chapters</h4>
            <ul>${(a.needle_movers||[]).map(n=>`<li><strong>${n.chapter}</strong>: ${n.explanation}</li>`).join("")||"<li>Complete a 10-question diagnostic first.</li>"}</ul>
            <h4>Primary Diagnosis</h4>
            <p>${a.diagnosis?`${a.diagnosis.label}: ${a.diagnosis.evidence} ${a.diagnosis.action}`:"No diagnostic data yet."}</p>
            <button type="button" class="ui-btn ui-btn--primary" onclick="window.print()">Print / Save as PDF</button>
          </div>`}catch{t.querySelector(".pl-dyn-body").innerHTML='<div class="ui-empty">Could not load revision sheet.</div>'}},async openMockAnalytics(e){let t=this._ensureModal("pl-mock-analytics-modal","Mock Deep Analytics",'<div class="ui-skeleton" style="height:120px"></div>');try{let o=await(await window.app.apiFetch(`/api/v1/mock/analytics/${e}`)).json();if(!o.success||!o.data){t.querySelector(".pl-dyn-body").innerHTML='<div class="ui-empty">Analytics unavailable.</div>';return}let a=o.data;t.querySelector(".pl-dyn-body").innerHTML=`
          <div class="pl-dash-grid" style="margin-bottom:12px">
            <div class="ui-card"><strong>Score</strong><div style="font-size:20px">${a.score} / ${a.total_marks}</div></div>
            <div class="ui-card"><strong>Marks Missed Guessing</strong><div style="font-size:20px">${a.marks_missed_guessing}</div></div>
            <div class="ui-card"><strong>Unattempted</strong><div style="font-size:20px">${a.unattempted_count}</div></div>
          </div>
          <h4>Accuracy by Time Spent</h4>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px">
            ${(a.time_curve||[]).map(n=>`<span class="ui-badge">${n.bucket}: ${n.count} Qs (${n.accuracy_pct??"-"}%)</span>`).join("")}
          </div>
          <h4>3-Point Action List</h4>
          <ul>${(a.action_list||[]).map(n=>`<li>${n}</li>`).join("")}</ul>
        `}catch{t.querySelector(".pl-dyn-body").innerHTML='<div class="ui-empty">Could not load mock analytics.</div>'}},openCommandPalette(){let e=[{label:"Start Today's Session",hint:"Practice",fn:()=>{l.closeTop(),this.startTodaySession()}},{label:"Unified Review Queue (Due + Mistakes + Starred)",hint:"Revision",fn:()=>{l.closeTop(),this.openReviewQueue()}},{label:"My Private Notes (Search & Export)",hint:"Notes",fn:()=>{l.closeTop(),this.openNotesDrawer()}},{label:"One-Page Revision Sheet (Print / PDF)",hint:"Print",fn:()=>{l.closeTop(),this.openRevisionSheet()}},{label:"Methodology, Sources & Scoring",hint:"Trust",fn:()=>{l.closeTop(),this.openMethodologyModal()}},{label:"Open Handbook",hint:"Navigate",fn:()=>{l.closeTop(),window.app?.showTab?.("handbook")}},{label:"Open Testing Centre / Mocks",hint:"Navigate",fn:()=>{l.closeTop(),window.app?.showTab?.("mock")}},{label:"Open Settings & Theme (Light / Dark / High Contrast)",hint:"Settings",fn:()=>{l.closeTop(),this.openSettingsPage("prefs")}}],t=this._ensureModal("pl-cmdk-modal","Quick Command Palette",`
        <input id="pl-cmdk-input" type="search" placeholder="Type a command or screen..." style="width:100%;min-height:44px;padding:8px 12px;margin-bottom:10px;border:1px solid var(--ds-border);border-radius:var(--rad-md);background:var(--ds-surface);color:var(--ds-text)">
        <div id="pl-cmdk-list"></div>
      `),s=t.querySelector("#pl-cmdk-list"),o=t.querySelector("#pl-cmdk-input"),a=(n="")=>{let i=n.trim().toLowerCase(),b=e.filter(c=>!i||c.label.toLowerCase().includes(i)||c.hint.toLowerCase().includes(i));s.innerHTML=b.map((c,g)=>`<button type="button" class="pl-cmdk-item" data-idx="${g}"><span>${c.label}</span><span class="ui-badge">${c.hint}</span></button>`).join("")||'<div class="ui-empty">No matching command.</div>',s.querySelectorAll(".pl-cmdk-item").forEach((c,g)=>{c.onclick=()=>b[g].fn()})};a(""),o.addEventListener("input",()=>a(o.value)),setTimeout(()=>o.focus(),30)},openMockPreTest(e="A",t="full_mock_50"){let s=e||window.app?.currentSet||"A",o=t==="quick_blitz",a=this._ensureModal("pl-pretest-modal",`Pre-Test Instructions \xB7 Paper Set ${s}`,`
        <div style="font-size:14px;line-height:1.6">
          <div class="pl-dash-grid" style="margin-bottom:12px">
            <div class="ui-card"><strong>Paper</strong><div>Set ${s}</div></div>
            <div class="ui-card"><strong>Duration</strong><div>${o?"45 Minutes":"180 Minutes"}</div></div>
            <div class="ui-card"><strong>Marking Scheme</strong><div>2 marks per MCQ \xB7 0 Negative Marking \xB7 50% Pass</div></div>
          </div>
          <ul>
            <li>The Paper (Set ${s}) is locked for the duration of this test.</li>
            <li>Answers are scored on the server upon submission.</li>
            <li>System Check: Browser timer &amp; local draft recovery ready.</li>
          </ul>
          <label class="ui-toggle" style="margin:10px 0">
            <input type="checkbox" id="pl-pretest-ack">
            <span>I have read the instructions and am ready to begin.</span>
          </label>
          <button type="button" id="pl-pretest-start-btn" class="ui-btn ui-btn--primary" style="width:100%" disabled>Start Mock Exam</button>
        </div>
      `),n=a.querySelector("#pl-pretest-ack"),i=a.querySelector("#pl-pretest-start-btn");n.onchange=()=>{i.disabled=!n.checked},i.onclick=()=>{l.closeTop(),window.app.startMockTest(s,t)}},async openSettingsPage(e="profile"){if(e==="account"&&(e="profile"),window.app&&window.app.isTestActive&&window.app.isTestActive()){window.app.showToast("Finish or exit this test before opening Settings","warning");return}let t=document.getElementById("pl-settings-page");t||(t=document.createElement("section"),t.id="pl-settings-page",t.style.cssText="position:fixed;inset:0;z-index:9500;background:var(--ds-bg);overflow-y:auto;padding-bottom:40px",document.body.appendChild(t)),t.style.display="block";let[s,o]=await Promise.all([window.app.apiFetch("/api/v1/user/me").then(r=>r.json()).catch(()=>({})),window.app.apiFetch("/api/auth/identities").then(r=>r.json()).catch(()=>({data:[]}))]),a=s.profile||window.app?.userProfile||{},n=s.plan||{name:"Free Plan"},i=s.entitlements||{},b=o.data||[],c=this.prefs||{},g=["owner","admin"].includes((s.role||a.role||"").toLowerCase()),h=[["profile","Profile"],["identities","Sign-in Methods"],["security","Security"],["prefs","Study Preferences"],["data","Data & Privacy"],["plan","Plan & Billing"],["help","Help & Legal"]];t.innerHTML=`
        <div style="display:flex;justify-content:space-between;align-items:center;padding:12px 16px;border-bottom:1px solid var(--ds-border);background:var(--ds-surface)">
          <div style="display:flex;align-items:center;gap:10px">
            <button type="button" class="ui-btn ui-btn--ghost" onclick="document.getElementById('pl-settings-page').style.display='none'">\u2190 Back to App</button>
            <h2 style="margin:0;font-size:18px">Settings</h2>
          </div>
          <span id="pl-set-status" class="ui-badge"></span>
        </div>
        <div class="pl-settings-shell" data-mobile-detail="1">
          <nav class="pl-settings-nav" aria-label="Settings sections">
            ${h.map(([r,m])=>`<button type="button" class="pl-settings-nav-item ${e===r?"active":""}" onclick="plFeatures.openSettingsPage('${r}')">${m}</button>`).join("")}
            ${g?'<a class="pl-settings-nav-item" href="/admin" style="text-decoration:none;border-color:var(--ds-primary)">Admin Console \u2192</a>':""}
          </nav>
          <div class="pl-settings-detail ui-card">
            <button type="button" class="ui-btn ui-btn--ghost pl-settings-back" onclick="document.querySelector('.pl-settings-shell').dataset.mobileDetail='0'">\u2190 All Settings</button>
            <div id="pl-settings-detail-body"></div>
          </div>
        </div>`;let p=t.querySelector("#pl-settings-detail-body"),y=r=>{let m=document.getElementById("pl-set-status");m&&(m.textContent=r)};e==="profile"?(p.innerHTML=`
          <h3>Profile</h3>
          <p><strong>Handle:</strong> @${a.handle||a.user_id} <span class="ui-badge">${a.auth_type||"guest"}</span></p>
          ${a.email?`<p><strong>Email:</strong> ${a.email}</p>`:""}
          <div class="ui-field"><label for="sp-dn">Display Name</label><input id="sp-dn" type="text" value="${(a.display_name||a.name||"").replace(/"/g,"&quot;")}"></div>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <button type="button" class="ui-btn ui-btn--primary" id="sp-save-prof">Save Profile</button>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="document.getElementById('pl-settings-page').style.display='none'; app.openWorkspaceModal()">Account &amp; Sync</button>
            <button type="button" class="ui-btn ui-btn--ghost" onclick="document.getElementById('pl-settings-page').style.display='none'; app.signOutToGuest()">Log out</button>
          </div>`,p.querySelector("#sp-save-prof").onclick=async()=>{y("Saving...");let r=await window.app.apiFetch("/api/user/profile",{method:"POST",body:{display_name:document.getElementById("sp-dn").value}});y(r.ok?"Saved":"Failed")}):e==="identities"?p.innerHTML=`
          <h3>Linked Sign-In Methods</h3>
          ${b.map(r=>`
            <div style="display:flex;justify-content:space-between;align-items:center;padding:10px 0;border-bottom:1px solid var(--ds-border)">
              <div><strong>${r.provider.toUpperCase()}</strong> ${r.is_primary?'<span class="ui-badge ui-badge--success">Primary</span>':""}<br><span style="font-size:12px;color:var(--ds-text-muted)">${r.email||r.provider_subject}</span></div>
              ${b.length>1?`<button type="button" class="ui-btn ui-btn--danger" onclick="plFeatures.unlinkIdentity('${r.provider}')">Unlink</button>`:'<span class="ui-badge">Only method</span>'}
            </div>`).join("")||"<p>No linked identities found.</p>"}
          <div style="margin-top:14px">
            <label for="sp-new-pw">Set / Update Password (Minimum 8 characters)</label>
            <div style="display:flex;gap:8px;margin-top:6px">
              <input id="sp-new-pw" type="password" placeholder="New password (min 8 chars)" style="flex:1;min-height:44px;padding:8px 12px;border:1px solid var(--ds-border);border-radius:var(--rad-md)">
              <button type="button" class="ui-btn ui-btn--primary" onclick="plFeatures.setPasswordIdentity()">Save</button>
            </div>
          </div>`:e==="security"?p.innerHTML=`
          <h3>Security</h3>
          ${g?`<div class="ui-card" style="margin-bottom:12px"><strong>Two-Factor Authentication (TOTP)</strong><p style="font-size:13px">${a.totp_enabled?"Enabled":"Not enabled"}</p><button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.setupTotpFromSettings()">${a.totp_enabled?"Reconfigure 2FA":"Set up 2FA"}</button><div id="sp-totp-box" style="margin-top:8px"></div></div>`:""}
          <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.logoutOtherDevices()">Log out other devices</button>`:e==="prefs"?(p.innerHTML=`
          <h3>Study Preferences</h3>
          <form id="sp-prefs-form">
            <div class="ui-field"><label for="sp-set">Default Paper</label><select id="sp-set"><option value="A">Set A</option><option value="B">Set B</option></select></div>
            <div class="ui-field"><label for="sp-theme">Theme</label><select id="sp-theme"><option value="system">System</option><option value="light">Light</option><option value="dark">Dark</option><option value="high-contrast">High Contrast (AAA)</option></select></div>
            <div class="ui-field"><label for="sp-exam">Target Exam Date</label><input id="sp-exam" type="date" value="${c.exam_date||""}"></div>
            <div class="ui-field"><label for="sp-goal">Daily Question Target</label><input id="sp-goal" type="number" min="5" max="200" value="${c.daily_goal||20}"></div>
            <button type="submit" class="ui-btn ui-btn--primary">Save Preferences</button>
          </form>`,p.querySelector("#sp-set").value=c.preferred_set||"A",p.querySelector("#sp-theme").value=c.theme||"system",p.querySelector("#sp-prefs-form").onsubmit=async r=>{r.preventDefault(),y("Saving...");let m={preferred_set:document.getElementById("sp-set").value,theme:document.getElementById("sp-theme").value,exam_date:document.getElementById("sp-exam").value,daily_goal:Number(document.getElementById("sp-goal").value||20)},x=await window.app.apiFetch("/api/user/preferences",{method:"POST",body:m});this.applyPreferences(m),y(x.ok?"Saved":"Failed")}):e==="data"?p.innerHTML=`
          <h3>Data &amp; Privacy</h3>
          <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.exportUserJson()">Export All My Data (JSON)</button>
          <hr style="margin:16px 0;border-color:var(--ds-border)">
          <p style="color:var(--ds-danger)"><strong>Delete Account:</strong> Type your handle (<code>${a.handle||a.user_id}</code>) to permanently delete all data.</p>
          <input id="sp-del-handle" type="text" placeholder="Type your handle" style="min-height:44px;padding:8px 12px;border:1px solid var(--ds-border);border-radius:var(--rad-md);margin-right:8px">
          <button type="button" class="ui-btn ui-btn--danger" onclick="plFeatures.deleteAccountFromSettings()">Delete Account</button>`:e==="plan"?p.innerHTML=`
          <h3>Plan &amp; Billing</h3>
          <div class="ui-card"><strong>${n.name||"Free Plan"}</strong><p style="font-size:13px;color:var(--ds-text-muted)">All SPOM practice, mocks, spaced repetition, and revision sheets are free.</p>
          <ul>${Object.entries(i).map(([r,m])=>`<li><code>${r}</code>: ${m.enabled?"Included":"Locked"}</li>`).join("")}</ul></div>`:p.innerHTML=`
          <h3>Help &amp; Legal</h3>
          <p>PrepLedger v3.0.0 \xB7 Independent CA Final SPOM study tool.</p>
          <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.openMethodologyModal()">Methodology &amp; Sources</button>`},async ensureStepUp(){let e=prompt("Confirm your password to continue:");return e?(await window.app.apiFetch("/api/auth/step-up",{method:"POST",body:{password:e}})).ok:!1},async setPasswordIdentity(){let e=document.getElementById("sp-new-pw")?.value||"";if(e.length<8){window.app.showToast("Password must be at least 8 characters","error");return}let t=await window.app.apiFetch("/api/auth/identities/set-password",{method:"POST",body:{password:e}});t.status===403&&await this.ensureStepUp()&&(t=await window.app.apiFetch("/api/auth/identities/set-password",{method:"POST",body:{password:e}}));let s=await t.json();window.app.showToast(s.message||(s.success?"Password updated":"Failed"),s.success?"success":"error"),s.success&&this.openSettingsPage("identities")},async unlinkIdentity(e){let t=await window.app.apiFetch("/api/auth/identities/unlink",{method:"POST",body:{provider:e}});t.status===403&&await this.ensureStepUp()&&(t=await window.app.apiFetch("/api/auth/identities/unlink",{method:"POST",body:{provider:e}}));let s=await t.json();window.app.showToast(s.message||(s.success?"Unlinked":"Failed"),s.success?"success":"error"),s.success&&this.openSettingsPage("identities")},async setupTotpFromSettings(){let t=await(await window.app.apiFetch("/api/auth/totp/setup",{method:"POST",body:{}})).json();if(!t.success)return;let s=document.getElementById("sp-totp-box");s&&(s.innerHTML=`<p style="font-size:12px">Secret: <code>${t.data.secret}</code></p><p style="font-size:12px;word-break:break-all">URI: <code>${t.data.otpauth_uri}</code></p><p style="font-size:12px">Backup codes: <code>${t.data.backup_codes.join(", ")}</code></p><input id="sp-totp-code" type="text" placeholder="6-digit code"><button type="button" class="ui-btn ui-btn--primary" onclick="plFeatures.enableTotpFromSettings()">Verify &amp; Enable</button>`)},async enableTotpFromSettings(){let e=document.getElementById("sp-totp-code")?.value||"",s=await(await window.app.apiFetch("/api/auth/totp/enable",{method:"POST",body:{code:e}})).json();window.app.showToast(s.message||(s.success?"2FA Enabled":"Invalid code"),s.success?"success":"error")},async logoutOtherDevices(){await window.app.apiFetch("/api/auth/logout-all",{method:"POST",body:{}}),location.reload()},async deleteAccountFromSettings(){let e=document.getElementById("sp-del-handle")?.value||"",t=await window.app.apiFetch("/api/user/delete",{method:"POST",body:{confirm_handle:e}});t.status===403&&await this.ensureStepUp()&&(t=await window.app.apiFetch("/api/user/delete",{method:"POST",body:{confirm_handle:e}}));let s=await t.json();s.success?location.reload():window.app.showToast(s.error||"Could not delete account","error")}};document.addEventListener("keydown",e=>{(e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"&&(e.preventDefault(),f.openCommandPalette())}),window.plFeatures=f})();})();
