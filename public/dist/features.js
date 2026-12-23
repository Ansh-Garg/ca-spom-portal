(()=>{(function(){let y=e=>{try{return Number(e).toLocaleString("en-IN")}catch{return String(e)}},m={stack:[],lastFocused:null,open(e,t){if(!e)return;this.lastFocused=document.activeElement,this.stack.includes(e)||this.stack.push(e),e._onCloseCb=t,e.classList.add("active","open"),document.body.classList.add("modal-open");try{history.pushState({plOverlay:!0},"")}catch{}let a=e.querySelector('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])');a&&setTimeout(()=>{try{a.focus({preventScroll:!0})}catch{a.focus()}},30)},closeTop(){let e=this.stack.pop();if(!e)return!1;if(e.classList.remove("active","open"),typeof e._onCloseCb=="function"&&e._onCloseCb(),this.stack.length===0&&(document.body.classList.remove("modal-open"),this.lastFocused&&typeof this.lastFocused.focus=="function"))try{this.lastFocused.focus()}catch{}return!0}};window.plOverlayMgr=m,window.addEventListener("keydown",e=>{e.key==="Escape"&&m.stack.length>0?(e.preventDefault(),m.closeTop()):e.key==="?"&&!["INPUT","TEXTAREA","SELECT"].includes(document.activeElement?.tagName)&&window.app&&window.app.isAuthenticated&&window.plFeatures.openShortcutsModal()}),window.addEventListener("popstate",()=>{m.stack.length>0&&m.closeTop()}),window.visualViewport&&window.visualViewport.addEventListener("resize",()=>{let e=window.visualViewport,t=Math.max(0,window.innerHeight-e.height);document.documentElement.style.setProperty("--kb-offset",`${t}px`)}),"serviceWorker"in navigator&&window.addEventListener("load",()=>{navigator.serviceWorker.register("/sw.js").catch(()=>{})}),document.addEventListener("click",e=>{let t=e.target.closest("[data-pl-tooltip]");if(document.querySelectorAll(".ui-tooltip-pop.open").forEach(o=>o.remove()),!t)return;e.stopPropagation();let a=document.createElement("div");a.className="ui-tooltip-pop open",a.textContent=t.getAttribute("data-pl-tooltip"),document.body.appendChild(a);let s=t.getBoundingClientRect(),n=Math.min(window.innerHeight-a.offsetHeight-12,s.bottom+8),i=Math.max(12,Math.min(window.innerWidth-a.offsetWidth-12,s.left));a.style.top=`${Math.max(12,n)}px`,a.style.left=`${i}px`});let E={prefs:{theme:"system",density:"comfortable",font_size:"md",daily_goal:20,preferred_set:"A",exam_date:"",prefs:{}},_lastUndoMistakes:null,async initAfterAuth(){if(!window.app||!window.app.isAuthenticated)return;if(document.body.classList.contains("sr-workspace-active")?this.prefs&&this.applyPreferences(this.prefs):await this.loadDashboardSummary(),(window.app.userProfile||{}).auth_type==="guest"&&window.app.authConfig?.google_enabled){let t=Number(localStorage.getItem("pl_guest_sessions")||"0")+1;localStorage.setItem("pl_guest_sessions",String(t));let a=Number(localStorage.getItem("pl_google_nudge_dismissed_until")||"0");t>=3&&Date.now()>a&&this.showGoogleNudgeBanner()}this.renderAdminNavIfAllowed(),this.setupMockTabSwitchGuard()},can(e){let t=window.app?.entitlements||{};return!t||Object.keys(t).length===0?!0:!!(t[e]&&t[e].enabled)},applyPreferences(e){let t=e.theme||"system";try{localStorage.setItem("spom_theme",t)}catch{}let a=t==="system"?window.matchMedia&&window.matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light":t;document.documentElement.setAttribute("data-theme",a),window.app&&typeof window.app._syncThemeIcon=="function"&&window.app._syncThemeIcon(a),window.app&&typeof window.app.renderAuthGoogleButton=="function"&&(window.app.renderAuthGoogleButton(),window.app.renderGoogleSignInButton());let s=e.prefs||{};document.body.setAttribute("data-density",s.density||"comfortable"),document.body.setAttribute("data-font",s.font_size||"md")},renderAdminNavIfAllowed(){let e=["owner","admin"].includes((window.app?.userProfile?.role||"").toLowerCase()),t=document.getElementById("nav-admin-btn");t&&(t.style.display=e?"inline-flex":"none");let a=document.getElementById("nav-studio");a&&(a.style.display=e?"inline-flex":"none")},showGoogleNudgeBanner(){if(window.app?.practiceState?.active||window.app?.mockExam?.active)return;let e=document.getElementById("google-nudge-banner");e&&(e.style.display="flex")},handleMobilePracticePrimary(){if(!window.app)return;(window.app.practiceState||{}).isAnswerChecked?window.app.nextPracticeQuestion():window.app.checkPracticeAnswer(),this.syncMobilePracticeButton()},syncMobilePracticeButton(){let e=document.getElementById("btn-practice-primary-mobile");if(!e||!window.app)return;let t=window.app.practiceState||{},a=t.questions||[],s=t.currentIndex>=a.length-1;t.isAnswerChecked?(e.textContent=s?"Finish":"Next \u2192",e.disabled=!1):(e.textContent="Check Answer",e.disabled=!t.selectedOption)},async loadDashboardSummary(){let e=document.getElementById("pl-dashboard-enhanced");if(!(!e||!window.app?.isAuthenticated)){e.children.length||(e.innerHTML=`<div class="pl-dash-grid">${'<div class="ui-card"><div class="ui-skeleton" style="height:90px"></div></div>'.repeat(4)}</div>`);try{let t=window.plSubjectCtx?window.plSubjectCtx.getSubjectId():window.app.currentSet==="B"?2:1,a=window.plSubjectCtx?window.plSubjectCtx.getSubject().name:`Set ${window.app.currentSet||"A"}`,s=window.app.currentSet||"A",i=await(await window.app.apiFetch(`/api/v1/dashboard?subject_id=${encodeURIComponent(t)}`)).json();if(!i.success||!i.data)return;let o=i.data,l=o.today_plan||null;o.preferences&&(this.prefs=o.preferences,this.applyPreferences(o.preferences),!o.preferences.onboarding_done&&!this._onboardingShown&&!document.body.classList.contains("sr-workspace-active")&&(this._onboardingShown=!0,this.openOnboardingWizard())),o.counts&&document.getElementById("stat-total-q")&&(document.getElementById("stat-total-q").textContent=o.counts.total_mcqs);let d=o.study_plan||{},b=o.readiness_estimate||{},v=o.cohorts||{},r="Set exam date in Settings";d.days_left!==null&&d.days_left!==void 0&&(r=d.days_left<0?"Exam passed / set next attempt":`${y(d.days_left)} days left \xB7 ${y(d.recommended_daily)} Qs/day`);let g=Math.min(100,Math.round((o.today_count||0)/Math.max(1,o.daily_goal||20)*100)),p=o.heatmap_view||{mode:"onboarding",window_days:0,label:"Set your exam date to track consistency",show_heatmap:!1},u="";if(p.mode==="countdown")u=`
            <div class="ui-card" id="pl-heatmap-card" data-heatmap-mode="countdown">
              <div style="font-size:12px;color:var(--ds-text-muted)">Exam Countdown \xB7 Set ${s}</div>
              <div style="font-size:24px;font-weight:800;margin:6px 0">${y(d.days_left)} days left</div>
              <p style="font-size:13px;color:var(--ds-text-muted);margin:0 0 10px">Final stretch \u2014 focus on full mocks and due reviews.</p>
              <button type="button" class="ui-btn ui-btn--primary" onclick="plFeatures.openMockPreTest('${s}', 'full_mock_50')">Start Mock</button>
            </div>`;else if(p.mode==="passed")u=`
            <div class="ui-card" id="pl-heatmap-card" data-heatmap-mode="passed">
              <div style="font-size:12px;color:var(--ds-text-muted)">Study Consistency</div>
              <div style="font-size:16px;font-weight:700;margin:6px 0">${p.label}</div>
              <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.openSettingsPage('prefs')">Update Exam Date</button>
            </div>`;else if(!p.show_heatmap)u=`
            <div class="ui-card" id="pl-heatmap-card" data-heatmap-mode="onboarding">
              <div style="font-size:12px;color:var(--ds-text-muted)">Study Consistency</div>
              <div style="font-size:15px;font-weight:600;margin:6px 0">${p.label}</div>
              <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.openSettingsPage('prefs')">Set Exam Date</button>
            </div>`;else{let c=Math.max(1,Math.min(90,Number(p.window_days||90))),$=[],C=new Date;for(let T=c-1;T>=0;T--){let j=new Date(C.getTime()-T*864e5).toISOString().slice(0,10),P=o.heatmap?.[j]||0,B=P===0?0:P<5?1:P<15?2:3;$.push(`<div class="pl-heat-cell" data-lvl="${B}" title="${j}: ${P} Qs"></div>`)}u=`
            <div class="ui-card" id="pl-heatmap-card" data-heatmap-mode="${p.mode}">
              <div style="font-size:12px;color:var(--ds-text-muted);margin-bottom:6px">Study Consistency \xB7 ${p.label}</div>
              <div class="pl-heatmap">${$.join("")}</div>
            </div>`}let f=(o.weak_chapters||[]).length?o.weak_chapters.slice(0,3).map(c=>`
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:6px 0;border-bottom:1px solid var(--ds-border)">
                <span style="font-size:13px">${c.name} (${c.accuracy}%)</span>
                <button type="button" class="ui-btn ui-btn--secondary" style="min-height:44px;padding:0 12px" onclick="app.showTab('practice'); app.startPracticeSession('chapter', 10, '${c.code}')">Drill these 10</button>
              </div>`).join(""):'<div class="empty-state" style="padding:12px">No weak chapters yet \u2014 keep practicing!</div>',S=o.resume_practice?`<button type="button" class="ui-btn ui-btn--primary" onclick="plFeatures.resumePracticeSession()">Resume Practice (Q${(o.resume_practice.current_index||0)+1})</button>`:o.resume_mock?'<button type="button" class="ui-btn ui-btn--primary" onclick="plFeatures.resumeMockSession()">Resume Active Mock</button>':`<button type="button" class="ui-btn ui-btn--primary" onclick="app.showTab('practice'); app.startPracticeSession('mixed', 10)">Quick 10Q Drill</button>`,_=o.preferences?.prefs?.achievements!==!1?`
          <div class="ui-card">
            <h4 style="margin:0 0 8px">Achievements</h4>
            <div style="display:flex;gap:8px;flex-wrap:wrap">
              ${(o.achievements||[]).map(c=>`<span class="ui-badge ${c.unlocked?"ui-badge--success":""}" title="${c.desc}">${c.unlocked?"\u2713":"\u25CB"} ${c.title}</span>`).join("")}
            </div>
          </div>`:"",h=l?`
          <div class="ui-card pl-today-card" style="margin-bottom:16px">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px">
              <div>
                <div class="pl-kicker">Today's Focus &middot; ${a} <span data-pl-tooltip="Built from your due spaced-repetition items, Mistakes Book, and highest-weight unseen chapters." style="cursor:help">\u24D8</span></div>
                <div style="font-size:20px;font-weight:800;letter-spacing:-0.01em;margin-top:2px;font-variant-numeric:tabular-nums">${y(l.done_today)} / ${y(l.daily_target)} questions completed</div>
              </div>
              <button type="button" class="ui-btn ui-btn--primary" onclick="plFeatures.startTodaySession()">Start Today's Session &rarr;</button>
            </div>
            ${(l.blocks||[]).length?`<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:12px">${l.blocks.map(c=>`<span class="ui-badge">${c.label}: ${y(c.count)} (~${y(c.est_minutes)}m)</span>`).join("")}</div>`:""}
            ${l.diagnosis&&l.diagnosis.sample_size>0?`<div style="margin-top:10px;font-size:13px;color:var(--ds-text-muted);line-height:1.5"><strong>Diagnosis:</strong> ${l.diagnosis.label} \u2014 ${l.diagnosis.evidence} <em>${l.diagnosis.action}</em></div>`:""}
            ${(l.needle_movers||[]).length?`<div style="margin-top:10px;font-size:13px;display:flex;gap:6px;flex-wrap:wrap;align-items:center"><strong>High-yield next:</strong> ${l.needle_movers.map(c=>`<span class="ui-badge">${c.chapter} (+~${c.expected_marks_gain}m / ${c.est_hours}h)</span>`).join("")}</div>`:""}
            ${l.exam_day_mode&&l.exam_day_plan?`<div style="margin-top:10px;padding:10px 12px;border-radius:var(--rad-md);background:var(--ds-warning-bg);font-size:13px"><strong>Exam-Day Mode (${y(l.exam_day_plan.days_left??0)}d left):</strong> ${l.exam_day_plan.focus}</div>`:""}
          </div>`:"",w=window.plSubjectCtx?window.plSubjectCtx.getSubject():{id:1,name:a,paper_number:101};if(window.plReact&&window.plReact.renderDashboard){window.plReact.renderDashboard(e,o,w);let c=document.getElementById("study-today-box");c&&l&&(c.style.display="none");return}let x=`
          <div class="card syllabus-track-bar" style="margin-bottom:var(--ds-space-4)">
            <div class="card-body" style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px">
              <div>
                <span class="badge badge-info">${Number(w.paper_number||101)>=100?"Stage 1 \xB7 SPOM Qualification":Number(w.paper_number)<=3?"Stage 2 \xB7 CA Final Group I":"Stage 3 \xB7 CA Final Group II"}</span>
                <strong style="margin-left:8px;font-size:15px">${a}</strong>
              </div>
              <button type="button" class="btn btn-secondary btn-sm" onclick="window.plSubjectCtx && window.plSubjectCtx.openSyllabusModal()">Browse All 8 Papers</button>
            </div>
          </div>`;e.innerHTML=`
          ${x}
          ${h}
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
              <div class="pl-kicker">Study Plan &amp; Readiness <span data-pl-tooltip="${b.method||"Estimated from accuracy and coverage."}" style="cursor:help">\u24D8</span></div>
              <div style="font-size:19px;font-weight:800;margin:6px 0 4px;font-variant-numeric:tabular-nums">${r}</div>
              <div style="font-size:13px;color:var(--ds-text-muted);margin-bottom:10px">Readiness: <strong style="color:var(--ds-text)">${b.label||"Not enough data yet"}</strong></div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:auto">
                <span class="ui-badge ui-badge--success">${y(o.streak_days)}d streak${o.grace_used?" (grace)":""}</span>
                <span class="ui-badge">Unseen ${y(v.unseen||0)}</span>
                <span class="ui-badge">Mastered ${y(v.mastered||0)}</span>
                <span class="ui-badge">Due ${y(o.revision_due_count)}</span>
              </div>
            </div>
            <div class="ui-card pl-dash-card">
              <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px">
                <div>
                  <div class="pl-kicker">Daily Goal</div>
                  <div style="font-size:22px;font-weight:800;margin-top:4px;font-variant-numeric:tabular-nums">${y(o.today_count)} / ${y(o.daily_goal)} Qs</div>
                </div>
                <span class="ui-badge ${g>=100?"ui-badge--success":""}">${g}%</span>
              </div>
              <div class="ui-progress" style="margin:12px 0"><div class="ui-progress__fill" style="width:${g}%"></div></div>
              <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:auto">${S}</div>
            </div>
            ${u}
            <div class="ui-card pl-dash-card">
              <div class="pl-kicker" style="margin-bottom:6px">Weak Chapters &middot; One-Click Drill</div>
              ${f}
            </div>
          </div>
          ${_}
        `;let I=document.getElementById("study-today-box");I&&l&&(I.style.display="none")}catch{e.innerHTML=""}}},async openSettingsModal(e="profile"){return this.openSettingsPage(e)},async _openLegacySettingsModal(e="profile"){let t=document.getElementById("pl-settings-modal");t&&(m.open(t),this.switchSettingsTab(e),await this.loadSettingsData())},switchSettingsTab(e){document.querySelectorAll("#pl-settings-tabs .ui-tab").forEach(t=>t.classList.toggle("active",t.dataset.tab===e)),document.querySelectorAll(".pl-settings-pane").forEach(t=>{t.style.display=t.dataset.pane===e?"block":"none"})},updateCaFinalDateHint(e){let t=document.getElementById(`${e}-attempt`),a=document.getElementById(`${e}-ca-group`),s=document.getElementById(`${e}-ca-date-hint`);if(!s||!t)return;let n=t.value||"May 2027",i=a?.value||"both";if(n==="May 2027"){let o=i==="group_2"?"09/05/2027":"03/05/2027",l=i==="group_2"?"Paper 4 DT":"Paper 1 FR";s.textContent=`Starts ${o} at 2:00 PM IST (${l}, fixed by ICAI).`}else s.textContent=`Official ${n} dates awaited from icai.org (CA Final: May & November only).`},async loadSettingsData(){let e=window.app?.userProfile||{},t=document.getElementById("set-prof-handle");t&&(t.textContent=`@${e.handle||e.user_id||"guest"}`);let a=document.getElementById("set-prof-type");a&&(a.textContent=e.auth_type==="google"?"Google Account":"Guest Account");let s=document.getElementById("set-display-name");s&&(s.value=e.display_name||e.name||"");let n=this.prefs||{},i=n.icai_schedule||{},o=i.ca_final||{},l=i.spom_dates||{},d=document.getElementById("pref-set");d&&(d.value=String(n.preferred_subject_id||(window.plSubjectCtx?window.plSubjectCtx.getSubjectId():1)));let b=document.getElementById("pref-attempt");b&&(b.value=o.attempt||(["May 2027","Nov 2027","May 2028","Nov 2028"].includes(n.target_attempt)?n.target_attempt:"May 2027"));let v=document.getElementById("pref-ca-group");v&&(v.value=o.group||"both");let r=document.getElementById("pref-spom-a-date");r&&(r.value=l.LAW_SPOM||"");let g=document.getElementById("pref-spom-b-date");g&&(g.value=l.SCPM_SPOM||""),this.updateCaFinalDateHint("pref");let p=document.getElementById("pref-theme");p&&(p.value=n.theme||"system");let u=document.getElementById("pref-goal");u&&(u.value=n.daily_goal_questions||n.daily_goal||20);let f=document.getElementById("pref-goal-minutes");f&&(f.value=n.daily_goal_minutes||30);let S=document.getElementById("pref-density");S&&(S.value=n.prefs?.density||"comfortable");let M=document.getElementById("pref-font");M&&(M.value=n.prefs?.font_size||"md");let _=document.getElementById("pref-default-landing");_&&(_.value=n.prefs?.study_room_settings?.default_landing||"home");try{let w=await(await window.app.apiFetch("/api/user/sessions")).json(),k=document.getElementById("set-sessions-list");k&&w.success&&(k.innerHTML=(w.sessions||[]).map(x=>`
            <div style="display:flex;justify-content:space-between;align-items:center;padding:8px 0;border-bottom:1px solid var(--ds-border)">
              <div style="font-size:13px"><strong>${(x.user_agent||"Browser").slice(0,40)}</strong><br><span style="color:var(--ds-text-muted)">IP: ${x.ip_address||"-"} \xB7 Expires: ${String(x.expires_at).slice(0,10)}</span></div>
              <button type="button" class="ui-btn ui-btn--danger" style="min-height:36px" onclick="plFeatures.revokeSession(${x.id})">Revoke</button>
            </div>`).join("")||'<div class="ui-empty">No active sessions found.</div>')}catch{}},async savePreferencesForm(e){e.preventDefault();let t=Number(document.getElementById("pref-set")?.value||(window.plSubjectCtx?window.plSubjectCtx.getSubjectId():1)),a=Number(document.getElementById("pref-goal")?.value||20),s=Number(document.getElementById("pref-goal-minutes")?.value||30),n=document.getElementById("pref-attempt")?.value||"May 2027",i=document.getElementById("pref-ca-group")?.value||"both",o={preferred_subject_id:t,target_attempt:n,ca_final_attempt:n,ca_final_group:i,sync_attempt_date:!0,spom_dates:{LAW_SPOM:document.getElementById("pref-spom-a-date")?.value||"",SCPM_SPOM:document.getElementById("pref-spom-b-date")?.value||""},theme:document.getElementById("pref-theme")?.value||"system",daily_goal:a,daily_goal_questions:a,daily_goal_minutes:s,onboarding_done:1,default_landing:document.getElementById("pref-default-landing")?.value||"home",prefs:{density:document.getElementById("pref-density")?.value||"comfortable",font_size:document.getElementById("pref-font")?.value||"md",achievements:document.getElementById("pref-achievements")?.checked!==!1}},d=await(await window.app.apiFetch("/api/user/preferences",{method:"POST",body:o})).json();d.success&&(this.prefs=d.data,this.applyPreferences(d.data),window.app?.switchSubject&&await window.app.switchSubject(t,{showToastMessage:!1,persist:!1}),window.app.showToast("Preferences saved!","success"),this.loadDashboardSummary())},async revokeSession(e){await window.app.apiFetch("/api/user/sessions/revoke",{method:"POST",body:{session_id:e}}),this.loadSettingsData()},async exportUserJson(){let t=await(await window.app.apiFetch("/api/user/export")).json(),a=new Blob([JSON.stringify(t.data||t,null,2)],{type:"application/json"}),s=document.createElement("a");s.href=URL.createObjectURL(a),s.download=`prepledger-export-${Date.now()}.json`,s.click()},async confirmDeleteAccount(){let e=(document.getElementById("set-delete-confirm")?.value||"").trim(),a=await(await window.app.apiFetch("/api/user/delete",{method:"POST",body:{confirm_handle:e}})).json();a.success?location.reload():window.app.showToast(a.error||"Handle confirmation mismatch","error")},_onbStep:1,openOnboardingWizard(){this._onbStep=1;let e=document.getElementById("onb-subjects-list");if(e){let a=window.plSubjectCtx&&window.plSubjectCtx.getSubjects().length?window.plSubjectCtx.getSubjects():[{id:1,code:"LAW_SPOM",name:"Corporate & Economic Laws (SPOM Set A)",paper_number:101,is_published:!0,is_enrolled:!0},{id:2,code:"SCPM_SPOM",name:"Strategic Cost & Performance Management (SPOM Set B)",paper_number:102,is_published:!0,is_enrolled:!0}];e.innerHTML=a.map(s=>s.is_published?`<label style="display:flex;align-items:center;justify-content:space-between;gap:10px;padding:10px 12px;border:1px solid var(--ds-border);border-radius:var(--rad-md);cursor:pointer">
              <span style="display:flex;align-items:center;gap:8px"><input type="checkbox" class="onb-subj-chk" value="${s.id}" ${s.is_enrolled?"checked":""}> <strong>${s.name}</strong></span>
              <span class="badge badge-success">Live</span>
            </label>`:`<label style="display:flex;align-items:center;justify-content:space-between;gap:10px;padding:10px 12px;border:1px solid var(--ds-border);border-radius:var(--rad-md);opacity:0.75">
            <span>Paper ${s.paper_number}: ${s.name}</span>
            <span style="display:flex;align-items:center;gap:6px"><input type="checkbox" class="onb-notify-chk" value="${s.id}" ${s.notify_on_launch?"checked":""}><span class="badge badge-neutral">Coming soon \xB7 Notify</span></span>
          </label>`).join("")}this._renderOnboardingStep();let t=document.getElementById("pl-onboarding-modal");t&&m.open(t)},_renderOnboardingStep(){let e=this._onbStep||1;[1,2,3].forEach(i=>{let o=document.getElementById(`onb-step-${i}`);o&&(o.style.display=i===e?"block":"none")});let t=document.getElementById("onb-step-badge");t&&(t.textContent=`Step ${e} of 3`);let a=document.getElementById("onb-back-btn"),s=document.getElementById("onb-next-btn"),n=document.getElementById("onb-save-btn");a&&(a.style.display=e>1?"inline-flex":"none"),s&&(s.style.display=e<3?"inline-flex":"none"),n&&(n.style.display=e===3?"inline-flex":"none")},onboardingStep(e){this._onbStep=Math.max(1,Math.min(3,(this._onbStep||1)+e)),this._renderOnboardingStep()},async finishOnboarding(e=!1){let t=1,a=window.plSubjectCtx?window.plSubjectCtx.getSubjects():[];if(e)a.length&&(t=Number((a.find(d=>d.is_published)||a[0]).id));else{let d=Array.from(document.querySelectorAll(".onb-subj-chk:checked")).map(r=>Number(r.value)),b=Array.from(document.querySelectorAll(".onb-subj-chk")).map(r=>Number(r.value)),v=Array.from(document.querySelectorAll(".onb-notify-chk:checked")).map(r=>Number(r.value));d.length?t=d[0]:a.length&&(t=Number((a.find(r=>r.is_published)||a[0]).id));for(let r of b){let g=d.length?d.includes(r):r===t;await window.app.apiFetch(`/api/v1/subjects/${r}/${g?"enroll":"unsubscribe"}`,{method:"POST",body:{}}).catch(()=>{})}for(let r of v)await window.app.apiFetch(`/api/v1/subjects/${r}/enroll`,{method:"POST",body:{notify_on_launch:!0}}).catch(()=>{})}let s=e?20:Number(document.getElementById("onb-goal")?.value||20),n=e?30:Number(document.getElementById("onb-goal-minutes")?.value||30),i=document.getElementById("onb-attempt")?.value||"May 2027",o=document.getElementById("onb-ca-group")?.value||"both",l=e?{preferred_subject_id:t,daily_goal:20,daily_goal_questions:20,daily_goal_minutes:30,onboarding_done:1}:{preferred_subject_id:t,target_attempt:i,ca_final_attempt:i,ca_final_group:o,sync_attempt_date:!0,spom_dates:{LAW_SPOM:document.getElementById("onb-spom-a-date")?.value||"",SCPM_SPOM:document.getElementById("onb-spom-b-date")?.value||""},daily_goal:s,daily_goal_questions:s,daily_goal_minutes:n,theme:document.getElementById("onb-theme")?.value||"system",onboarding_done:1};await window.app.apiFetch("/api/user/preferences",{method:"POST",body:l}).catch(()=>{}),this.applyPreferences(l),window.plSubjectCtx&&await window.plSubjectCtx.loadSubjects(t),window.app?.switchSubject&&await window.app.switchSubject(t,{showToastMessage:!1,persist:!1}),m.closeTop(),this.loadDashboardSummary()},openReportModal(e){this._reportMcqId=e;let t=document.getElementById("pl-report-modal");t&&m.open(t)},async submitQuestionReport(e){if(e.preventDefault(),!this._reportMcqId)return;let t=document.getElementById("rep-reason")?.value||"wrong_key",a=document.getElementById("rep-details")?.value||"";(await(await window.app.apiFetch("/api/practice/report",{method:"POST",body:{mcq_id:this._reportMcqId,reason:t,details:a}})).json()).success&&(m.closeTop(),window.app.showToast("Report submitted to admin queue. Thank you!","success"))},async resumePracticeSession(){let t=await(await window.app.apiFetch("/api/practice/session")).json();t.success&&t.data&&window.app&&(window.app.showToast("Resuming saved practice session...","info"),window.app.showTab("practice"),window.app.startPracticeSession(t.data.mode||"mixed",(t.data.question_ids||[]).length||10))},setupMockTabSwitchGuard(){document.addEventListener("visibilitychange",()=>{document.hidden&&window.app?.mockExam?.active&&(window.app.mockExam.tabSwitches=(window.app.mockExam.tabSwitches||0)+1)}),window.addEventListener("beforeunload",e=>{window.app?.mockExam?.active&&(e.preventDefault(),e.returnValue="")})},openCalculatorModal(){let e=document.getElementById("pl-calc-modal");e&&m.open(e)},openShortcutsModal(){let e=document.getElementById("pl-shortcuts-modal");e&&m.open(e)},toggleMobileMockPalette(){let e=document.querySelector("#mock-exam-view .palette-panel, #mock-palette-panel");e&&(e.classList.add("mock-palette-drawer"),e.classList.toggle("open"))},async loadAdminOverview(){let e=document.getElementById("pl-admin-panel-body");if(e){e.innerHTML='<div class="ui-skeleton" style="height:120px"></div>';try{let a=await(await window.app.apiFetch("/api/admin/overview")).json();if(!a.success){e.innerHTML=`<div class="ui-empty">${a.error||"Admin access required"}</div>`;return}let s=a.data;e.innerHTML=`
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:14px">
            <span style="font-size:13px;color:var(--ds-text-muted)">Quick moderation &amp; health overview</span>
            <a class="ui-btn ui-btn--primary" href="/admin">Open Full Admin Console &rarr;</a>
          </div>
          <div class="pl-dash-grid">
            <div class="ui-card"><strong>Total Users</strong><div style="font-size:24px">${y(s.total_users)}</div></div>
            <div class="ui-card"><strong>Active Today</strong><div style="font-size:24px">${y(s.active_today)}</div></div>
            <div class="ui-card"><strong>Failed-Login Spikes</strong><div style="font-size:24px">${y(s.failed_login_spikes)}</div></div>
            <div class="ui-card"><strong>Open Question Reports</strong><div style="font-size:24px">${y((s.open_reports||[]).length)}</div></div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:16px">
            <a class="ui-btn ui-btn--secondary" href="/api/admin/backup" target="_blank">Download DB Backup</a>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.clearServerCache()">Clear Server Cache</button>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.loadSystemHealth()">System Health (24h)</button>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.loadItemAnalysis()">Item Analysis (n&ge;20)</button>
          </div>
          <div id="pl-admin-health-box" style="margin-bottom:14px"></div>
          <h4>Pending User MCQs (${(s.pending_mcqs||[]).length})</h4>
          ${(s.pending_mcqs||[]).map(n=>`
            <div class="ui-card" style="margin-bottom:8px">
              <div><strong>#${n.id} (${n.set_name}/${n.chapter_code})</strong>: ${n.question}</div>
              <div style="display:flex;gap:8px;margin-top:8px">
                <button type="button" class="ui-btn ui-btn--primary" onclick="plFeatures.moderateMcq(${n.id}, true)">Approve</button>
                <button type="button" class="ui-btn ui-btn--danger" onclick="plFeatures.moderateMcq(${n.id}, false)">Reject</button>
              </div>
            </div>`).join("")||"<p>No pending MCQs.</p>"}
          <h4>Question Reports (${(s.open_reports||[]).length})</h4>
          ${(s.open_reports||[]).map(n=>`
            <div class="ui-card" style="margin-bottom:8px">
              <div><strong>MCQ #${n.mcq_id}</strong> (${n.reason}) by @${n.handle||"user"}: ${n.details||n.mcq_question}</div>
              <button type="button" class="ui-btn ui-btn--secondary" style="margin-top:8px" onclick="plFeatures.resolveReport(${n.id})">Mark Resolved</button>
            </div>`).join("")||"<p>No open reports.</p>"}
          <h4>Potential Duplicate Questions (${(s.duplicate_mcqs||[]).length})</h4>
          <div class="table-scroll-wrap"><table style="width:100%;font-size:13px"><tr><th>Orig ID</th><th>Dup ID</th><th>Set/Chap</th><th>Snippet</th></tr>
            ${(s.duplicate_mcqs||[]).slice(0,15).map(n=>`<tr><td>#${n.original_id}</td><td>#${n.duplicate_id}</td><td>${n.set_name}/${n.chapter_code}</td><td>${n.snippet}</td></tr>`).join("")}
          </table></div>
        `}catch{e.innerHTML='<div class="ui-empty">Failed to load admin overview.</div>'}}},async moderateMcq(e,t){let a=t?"":prompt("Reason for rejection (optional):")||"Needs revision";await window.app.apiFetch("/api/admin/mcq/approve",{method:"POST",body:{mcq_id:e,approve:t,reject_reason:a}}),this.loadAdminOverview()},async resolveReport(e){await window.app.apiFetch("/api/admin/report/resolve",{method:"POST",body:{report_id:e,status:"resolved"}}),this.loadAdminOverview()},async clearServerCache(){let t=await(await window.app.apiFetch("/api/admin/cache/clear",{method:"POST",body:{}})).json();window.app.showToast(t.message||"Cache cleared","success")},async loadSystemHealth(){let e=document.getElementById("pl-admin-health-box");if(!e)return;let a=await(await window.app.apiFetch("/api/admin/system-health?hours=24")).json();if(!a.success)return;let s=a.data;e.innerHTML=`<div class="ui-card"><strong>System Health (24h):</strong> ${y(s.total_requests)} reqs \xB7 p50 ${s.p50_ms}ms \xB7 p95 ${s.p95_ms}ms \xB7 p99 ${s.p99_ms}ms \xB7 Errors ${(s.error_rate*100).toFixed(2)}% \xB7 Cache hit ${(s.cache_hit_rate*100).toFixed(1)}%</div>`},async loadItemAnalysis(){let e=document.getElementById("pl-admin-health-box");if(!e)return;let t=window.plSubjectCtx?window.plSubjectCtx.getSubjectId():1,a=window.app?.currentSet||"A",n=await(await window.app.apiFetch(`/api/v1/admin/item-analysis?subject_id=${encodeURIComponent(t)}`)).json();if(!n.success)return;let i=n.data||[];e.innerHTML=`<div class="ui-card"><strong>Item Analysis (Set ${a}, n&ge;20 flagged first):</strong>${i.length?i.slice(0,10).map(o=>`<div style="padding:6px 0;border-bottom:1px solid var(--ds-border);font-size:13px"><strong>#${o.question_id} (${o.chapter_code})</strong> \xB7 n=${o.n} \xB7 p=${o.difficulty_index??"-"} ${o.flagged?`<span class="ui-badge ui-badge--danger">${(o.reasons||[]).join("; ")}</span>`:'<span class="ui-badge ui-badge--success">OK</span>'}</div>`).join(""):'<p style="margin:6px 0 0">Not enough attempts yet (requires n&ge;5 to preview, n&ge;20 to flag).</p>'}</div>`},_ensureModal(e,t,a){let s=document.getElementById(e);return s||(s=document.createElement("div"),s.id=e,s.className="ui-modal-backdrop",s.setAttribute("role","dialog"),s.setAttribute("aria-modal","true"),s.innerHTML=`
          <div class="ui-modal" style="max-width:720px;width:95vw;max-height:88vh;overflow-y:auto">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">
              <h3 class="pl-dyn-title" style="margin:0"></h3>
              <button type="button" class="ui-btn ui-btn--ghost" onclick="plOverlayMgr.closeTop()" aria-label="Close">\u2715</button>
            </div>
            <div class="pl-dyn-body"></div>
          </div>`,s.addEventListener("click",n=>{n.target===s&&m.closeTop()}),document.body.appendChild(s)),s.querySelector(".pl-dyn-title").textContent=t,s.querySelector(".pl-dyn-body").innerHTML=a,m.open(s),s},async startTodaySession(){let e=window.app?.currentSet||"A";window.app.showTab("practice"),await window.app.startPracticeSession("mixed",15)},async openReviewQueue(){let e=window.plSubjectCtx?window.plSubjectCtx.getSubjectId():1,t=this._ensureModal("pl-review-queue-modal","Unified Review Queue",'<div class="ui-skeleton" style="height:100px"></div>');try{let n=(await(await window.app.apiFetch(`/api/v1/review/queue?subject_id=${encodeURIComponent(e)}&limit=25`)).json()).data||[];t.querySelector(".pl-dyn-body").innerHTML=n.length?'<p style="font-size:13px;color:var(--ds-text-muted)">Prioritises due spaced-repetition questions, unrevised Mistakes Book items, and starred bookmarks.</p>'+n.map(i=>`
              <div class="ui-card" style="margin-bottom:8px">
                <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:4px">
                  <span class="ui-badge">${i.chapter_code}</span>
                  ${i.is_due?'<span class="ui-badge ui-badge--danger">Due</span>':""}
                  ${i.is_mistake?'<span class="ui-badge">Mistake</span>':""}
                  ${i.is_starred?'<span class="ui-badge">Starred</span>':""}
                  <span class="ui-badge">${i.review_status||"Reviewed"}</span>
                </div>
                <div style="font-size:14px">${String(i.question_text||"").slice(0,180)}</div>
              </div>`).join("")+`<button type="button" class="ui-btn ui-btn--primary" style="width:100%" onclick="plOverlayMgr.closeTop(); app.showTab('practice'); app.startPracticeSession('mistakes', 15)">Start Review Drill</button>`:'<div class="ui-empty">Your review queue is clear. Keep practising to build spaced-repetition items.</div>'}catch{t.querySelector(".pl-dyn-body").innerHTML='<div class="ui-empty">Could not load review queue.</div>'}},async openNotesDrawer(e=""){let t=this._ensureModal("pl-notes-modal","My Private Notes",'<div class="ui-skeleton" style="height:100px"></div>');try{let n=(await(await window.app.apiFetch(`/api/v1/notes?q=${encodeURIComponent(e)}`)).json()).data||[],i=t.querySelector(".pl-dyn-body");i.innerHTML=`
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
          ${n.map(o=>`
            <div class="ui-card" style="margin-bottom:8px">
              <div style="display:flex;justify-content:space-between;align-items:center">
                <strong>${o.title||o.target_id} <span class="ui-badge">${o.target_type}:${o.target_id}</span></strong>
                <button type="button" class="ui-btn ui-btn--ghost" onclick="plFeatures.deleteNoteById(${o.id})">Delete</button>
              </div>
              <p style="margin:6px 0 0;font-size:14px;white-space:pre-wrap">${o.body}</p>
            </div>`).join("")||'<div class="ui-empty">No saved notes yet.</div>'}
        `}catch{t.querySelector(".pl-dyn-body").innerHTML='<div class="ui-empty">Sign in to use private notes.</div>'}},async saveNoteFromDrawer(e){e.preventDefault();let t=document.getElementById("pl-note-type")?.value||"handbook",a=document.getElementById("pl-note-target")?.value||"",s=document.getElementById("pl-note-title")?.value||"",n=document.getElementById("pl-note-body")?.value||"";await window.app.apiFetch("/api/v1/notes",{method:"POST",body:{target_type:t,target_id:a,title:s,body:n}}),this.openNotesDrawer()},async deleteNoteById(e){await window.app.apiFetch(`/api/v1/notes?id=${e}`,{method:"DELETE"}),this.openNotesDrawer()},async exportNotesMd(){let a=((await(await window.app.apiFetch("/api/v1/notes")).json()).data||[]).map(i=>`## ${i.title||i.target_id} (${i.target_type}:${i.target_id})

${i.body}
`).join(`
---

`),s=new Blob([a||`# PrepLedger Notes

No notes yet.
`],{type:"text/markdown"}),n=document.createElement("a");n.href=URL.createObjectURL(s),n.download=`prepledger-notes-${Date.now()}.md`,n.click()},openMethodologyModal(){this._ensureModal("pl-methodology-modal","Methodology, Sources & Scoring",`
        <div style="font-size:14px;line-height:1.6">
          <p><strong>Independent Study Aid:</strong> PrepLedger is an independent CA Final SPOM practice tool and is not affiliated with ICAI or TCS iON.</p>
          <p><strong>Spaced-Repetition Memory Model:</strong> Each question tracks stability, difficulty, and retrievability using a power-law forgetting curve. Confidence (Sure / Unsure / Guess) and response time adjust intervals; items marked <em>Guess</em> or answered incorrectly reset to a 1-day review.</p>
          <p><strong>Readiness Estimate:</strong> Requires at least 10 answered questions and combines 75% accuracy with 25% syllabus coverage. Always labelled as an estimate.</p>
          <p><strong>Sources &amp; Faculty Attribution:</strong> Questions and statutory notes draw on ICAI BoS modules, TCS iON exam recalls, and publicly referenced faculty materials including CA Harsh Gupta, CA Shubham Singhal, and CA Sankalp Kanstiya.</p>
          <p><strong>Review Statuses:</strong> Questions carry <code>Draft</code>, <code>Reviewed</code>, or <code>Verified</code> status plus amendment notices when statutory thresholds change.</p>
        </div>
      `)},async openRevisionSheet(){let e=window.plSubjectCtx?window.plSubjectCtx.getSubjectId():1,t=window.plSubjectCtx?window.plSubjectCtx.getSubject().name:"Active Subject",a=this._ensureModal("pl-revision-sheet-modal",`One-Page Revision Sheet \xB7 ${t}`,'<div class="ui-skeleton" style="height:100px"></div>');try{let i=(await(await window.app.apiFetch(`/api/v1/today?subject_id=${encodeURIComponent(e)}`)).json()).data||{};a.querySelector(".pl-dyn-body").innerHTML=`
          <div class="pl-print-sheet" style="font-size:13px;line-height:1.5">
            <p><strong>${t} Focus Summary</strong> \xB7 Due reviews: ${y(i.due_now||0)} \xB7 Unseen: ${y(i.unseen||0)}</p>
            <h4>Priority Chapters</h4>
            <ul>${(i.needle_movers||[]).map(o=>`<li><strong>${o.chapter}</strong>: ${o.explanation}</li>`).join("")||"<li>Complete a 10-question diagnostic first.</li>"}</ul>
            <h4>Primary Diagnosis</h4>
            <p>${i.diagnosis?`${i.diagnosis.label}: ${i.diagnosis.evidence} ${i.diagnosis.action}`:"No diagnostic data yet."}</p>
            <button type="button" class="ui-btn ui-btn--primary" onclick="window.print()">Print / Save as PDF</button>
          </div>`}catch{a.querySelector(".pl-dyn-body").innerHTML='<div class="ui-empty">Could not load revision sheet.</div>'}},async openMockAnalytics(e){let t=this._ensureModal("pl-mock-analytics-modal","Mock Deep Analytics",'<div class="ui-skeleton" style="height:120px"></div>');try{let s=await(await window.app.apiFetch(`/api/v1/mock/analytics/${e}`)).json();if(!s.success||!s.data){t.querySelector(".pl-dyn-body").innerHTML='<div class="ui-empty">Analytics unavailable.</div>';return}let n=s.data;t.querySelector(".pl-dyn-body").innerHTML=`
          <div class="pl-dash-grid" style="margin-bottom:12px">
            <div class="ui-card"><strong>Score</strong><div style="font-size:20px">${n.score} / ${n.total_marks}</div></div>
            <div class="ui-card"><strong>Marks Missed Guessing</strong><div style="font-size:20px">${n.marks_missed_guessing}</div></div>
            <div class="ui-card"><strong>Unattempted</strong><div style="font-size:20px">${n.unattempted_count}</div></div>
          </div>
          <h4>Accuracy by Time Spent</h4>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px">
            ${(n.time_curve||[]).map(i=>`<span class="ui-badge">${i.bucket}: ${i.count} Qs (${i.accuracy_pct??"-"}%)</span>`).join("")}
          </div>
          <h4>3-Point Action List</h4>
          <ul>${(n.action_list||[]).map(i=>`<li>${i}</li>`).join("")}</ul>
        `}catch{t.querySelector(".pl-dyn-body").innerHTML='<div class="ui-empty">Could not load mock analytics.</div>'}},openCommandPalette(){if(window.plReact&&window.plReact.openCommandPalette){window.plReact.openCommandPalette();return}let e=[{label:"Start Today's Session",hint:"Practice",fn:()=>{m.closeTop(),this.startTodaySession()}},{label:"Unified Review Queue (Due + Mistakes + Starred)",hint:"Revision",fn:()=>{m.closeTop(),this.openReviewQueue()}},{label:"My Private Notes (Search & Export)",hint:"Notes",fn:()=>{m.closeTop(),this.openNotesDrawer()}},{label:"One-Page Revision Sheet (Print / PDF)",hint:"Print",fn:()=>{m.closeTop(),this.openRevisionSheet()}},{label:"Methodology, Sources & Scoring",hint:"Trust",fn:()=>{m.closeTop(),this.openMethodologyModal()}},{label:"Open Handbook",hint:"Navigate",fn:()=>{m.closeTop(),window.app?.showTab?.("handbook")}},{label:"Open Testing Centre / Mocks",hint:"Navigate",fn:()=>{m.closeTop(),window.app?.showTab?.("mock")}},{label:"Open Settings & Theme (Light / Dark / High Contrast)",hint:"Settings",fn:()=>{m.closeTop(),this.openSettingsPage("prefs")}}],t=this._ensureModal("pl-cmdk-modal","Quick Command Palette",`
        <input id="pl-cmdk-input" type="search" placeholder="Type a command or screen..." style="width:100%;min-height:44px;padding:8px 12px;margin-bottom:10px;border:1px solid var(--ds-border);border-radius:var(--rad-md);background:var(--ds-surface);color:var(--ds-text)">
        <div id="pl-cmdk-list"></div>
      `),a=t.querySelector("#pl-cmdk-list"),s=t.querySelector("#pl-cmdk-input"),n=(i="")=>{let o=i.trim().toLowerCase(),l=e.filter(d=>!o||d.label.toLowerCase().includes(o)||d.hint.toLowerCase().includes(o));a.innerHTML=l.map((d,b)=>`<button type="button" class="pl-cmdk-item" data-idx="${b}"><span>${d.label}</span><span class="ui-badge">${d.hint}</span></button>`).join("")||'<div class="ui-empty">No matching command.</div>',a.querySelectorAll(".pl-cmdk-item").forEach((d,b)=>{d.onclick=()=>l[b].fn()})};n(""),s.addEventListener("input",()=>n(s.value)),setTimeout(()=>s.focus(),30)},openMockPreTest(e="A",t="full_mock_50"){let a=e||window.app?.currentSet||"A",s=window.app?._lockedPaperName?.(a)||`Set ${a}`,n=t==="quick_blitz"?{title:"Quick 25-Question Blitz",q:25,marks:50,dur:"45 minutes"}:t==="full_mock_70"?{title:"Extended 70-Question Mock exam",q:70,marks:140,dur:"126 minutes"}:{title:"Full 100-Mark Mock exam",q:50,marks:100,dur:"90 minutes"},i=this._ensureModal("pl-pretest-modal",`Pre-Test Instructions \xB7 ${n.title}`,`
        <div style="font-size:14px;line-height:1.6">
          <div class="pl-dash-grid" style="margin-bottom:12px">
            <div class="ui-card"><strong>Paper</strong><div>${s}</div></div>
            <div class="ui-card"><strong>Marks &amp; Duration</strong><div>${n.marks} marks (${n.q} Qs) &middot; ${n.dur}</div></div>
            <div class="ui-card"><strong>Marking Scheme</strong><div>2 marks per MCQ &middot; Negative marking: none &middot; 50% Pass</div></div>
          </div>
          <div class="palette-legend" style="margin-bottom:12px">
            <div class="legend-item"><div class="legend-dot" style="background: var(--cbt-answered, #16a34a);"></div><span>Answered</span></div>
            <div class="legend-item"><div class="legend-dot" style="background: var(--cbt-not-answered, #dc2626);"></div><span>Not Answered</span></div>
            <div class="legend-item"><div class="legend-dot" style="background: var(--cbt-review, #7c3aed);"></div><span>Marked Review</span></div>
            <div class="legend-item"><div class="legend-dot" style="background: var(--cbt-not-visited, #94a3b8);"></div><span>Not Visited</span></div>
          </div>
          <ul>
            <li>The Paper (${s}) is locked for the duration of this Mock exam.</li>
            <li>Answers are scored on the server upon submission.</li>
          </ul>
          <label class="ui-toggle" style="margin:10px 0">
            <input type="checkbox" id="pl-pretest-ack">
            <span>I have read the instructions</span>
          </label>
          <button type="button" id="pl-pretest-start-btn" class="ui-btn ui-btn--primary" style="width:100%" disabled>Start Mock exam</button>
        </div>
      `),o=i.querySelector("#pl-pretest-ack"),l=i.querySelector("#pl-pretest-start-btn");o.onchange=()=>{l.disabled=!o.checked},l.onclick=()=>{m.closeTop(),window.app.startMockTest(a,t)}},async openSettingsPage(e="profile"){if(e==="account"&&(e="profile"),window.app&&window.app.isTestActive&&window.app.isTestActive()){window.app.showToast("Finish or exit this test before opening Settings","warning");return}let t=document.getElementById("pl-settings-page");t||(t=document.createElement("section"),t.id="pl-settings-page",t.style.cssText="position:fixed;inset:0;z-index:9500;background:var(--ds-bg);overflow-y:auto;padding-bottom:40px",document.body.appendChild(t)),t.style.display="block";let[a,s]=await Promise.all([window.app.apiFetch("/api/v1/user/me").then(p=>p.json()).catch(()=>({})),window.app.apiFetch("/api/auth/identities").then(p=>p.json()).catch(()=>({data:[]}))]),n=a.profile||window.app?.userProfile||{},i=a.plan||{name:"Free Plan"},o=a.entitlements||{},l=s.data||[],d=this.prefs||{},b=["owner","admin"].includes((a.role||n.role||"").toLowerCase()),v=[["profile","Profile"],["identities","Sign-in Methods"],["security","Security"],["prefs","Study Preferences"],["data","Data & Privacy"],["plan","Plan & Billing"],["help","Help & Legal"]];t.innerHTML=`
        <div style="display:flex;justify-content:space-between;align-items:center;padding:12px 16px;border-bottom:1px solid var(--ds-border);background:var(--ds-surface)">
          <div style="display:flex;align-items:center;gap:10px">
            <button type="button" class="ui-btn ui-btn--ghost" onclick="document.getElementById('pl-settings-page').style.display='none'">\u2190 Back to App</button>
            <h2 style="margin:0;font-size:18px">Settings</h2>
          </div>
          <span id="pl-set-status" class="ui-badge"></span>
        </div>
        <div class="pl-settings-shell" data-mobile-detail="1">
          <nav class="pl-settings-nav" aria-label="Settings sections">
            ${v.map(([p,u])=>`<button type="button" class="pl-settings-nav-item ${e===p?"active":""}" onclick="plFeatures.openSettingsPage('${p}')">${u}</button>`).join("")}
            ${b?'<a class="pl-settings-nav-item" href="/admin" style="text-decoration:none;border-color:var(--ds-primary)">Admin Console \u2192</a>':""}
          </nav>
          <div class="pl-settings-detail ui-card">
            <button type="button" class="ui-btn ui-btn--ghost pl-settings-back" onclick="document.querySelector('.pl-settings-shell').dataset.mobileDetail='0'">\u2190 All Settings</button>
            <div id="pl-settings-detail-body"></div>
          </div>
        </div>`;let r=t.querySelector("#pl-settings-detail-body"),g=p=>{let u=document.getElementById("pl-set-status");u&&(u.textContent=p)};if(e==="profile")r.innerHTML=`
          <h3>Profile</h3>
          <p><strong>Handle:</strong> @${n.handle||n.user_id} <span class="ui-badge">${n.auth_type||"guest"}</span></p>
          ${n.email?`<p><strong>Email:</strong> ${n.email}</p>`:""}
          <div class="ui-field"><label for="sp-dn">Display Name</label><input id="sp-dn" type="text" value="${(n.display_name||n.name||"").replace(/"/g,"&quot;")}"></div>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <button type="button" class="ui-btn ui-btn--primary" id="sp-save-prof">Save Profile</button>
            <button type="button" class="ui-btn ui-btn--secondary" onclick="document.getElementById('pl-settings-page').style.display='none'; app.openWorkspaceModal()">Account &amp; Sync</button>
            <button type="button" class="ui-btn ui-btn--ghost" onclick="document.getElementById('pl-settings-page').style.display='none'; app.signOutToGuest()">Log out</button>
          </div>`,r.querySelector("#sp-save-prof").onclick=async()=>{g("Saving...");let p=await window.app.apiFetch("/api/user/profile",{method:"POST",body:{display_name:document.getElementById("sp-dn").value}}),u={};try{u=await p.json()}catch{}p.ok&&u.success&&u.user?(window.app.userProfile=u.user,window.app.updateWorkspaceUI(),g("Saved")):g(u.error||"Failed")};else if(e==="identities")r.innerHTML=`
          <h3>Linked Sign-In Methods</h3>
          ${l.map(p=>`
            <div style="display:flex;justify-content:space-between;align-items:center;padding:10px 0;border-bottom:1px solid var(--ds-border)">
              <div><strong>${p.provider.toUpperCase()}</strong> ${p.is_primary?'<span class="ui-badge ui-badge--success">Primary</span>':""}<br><span style="font-size:12px;color:var(--ds-text-muted)">${p.email||p.provider_subject}</span></div>
              ${l.length>1?`<button type="button" class="ui-btn ui-btn--danger" onclick="plFeatures.unlinkIdentity('${p.provider}')">Unlink</button>`:'<span class="ui-badge">Only method</span>'}
            </div>`).join("")||"<p>No linked identities found.</p>"}
          <div style="margin-top:14px">
            <label for="sp-new-pw">Set / Update Password (Minimum 8 characters)</label>
            <div style="display:flex;gap:8px;margin-top:6px">
              <input id="sp-new-pw" type="password" placeholder="New password (min 8 chars)" style="flex:1;min-height:44px;padding:8px 12px;border:1px solid var(--ds-border);border-radius:var(--rad-md)">
              <button type="button" class="ui-btn ui-btn--primary" onclick="plFeatures.setPasswordIdentity()">Save</button>
            </div>
          </div>`;else if(e==="security")r.innerHTML=`
          <h3>Security</h3>
          ${b?`<div class="ui-card" style="margin-bottom:12px"><strong>Two-Factor Authentication (TOTP)</strong><p style="font-size:13px">${n.totp_enabled?"Enabled":"Not enabled"}</p><button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.setupTotpFromSettings()">${n.totp_enabled?"Reconfigure 2FA":"Set up 2FA"}</button><div id="sp-totp-box" style="margin-top:8px"></div></div>`:""}
          <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.logoutOtherDevices()">Log out other devices</button>`;else if(e==="prefs"){let p=d.icai_schedule||{},u=p.ca_final||{},f=p.spom_dates||{},S=u.attempt||(["May 2027","Nov 2027","May 2028","Nov 2028"].includes(d.target_attempt)?d.target_attempt:"May 2027"),M=u.group||"both",_=d.prefs?.study_room_settings?.default_landing||"home";r.innerHTML=`
          <h3>Study Preferences</h3>
          <form id="sp-prefs-form">
            <div class="ui-field"><label for="sp-default-landing">Default Landing Page</label><select id="sp-default-landing"><option value="home">Dashboard (Default)</option><option value="study-room">Study Room</option></select></div>
            <div class="ui-field"><label for="sp-set">Default Subject</label><select id="sp-set">${(window.plSubjectCtx?window.plSubjectCtx.getSubjects().filter(h=>h.is_published):[{id:1,name:"Corporate & Economic Laws (SPOM Set A)"},{id:2,name:"Strategic Cost & Performance Management (SPOM Set B)"}]).map(h=>`<option value="${h.id}">${h.name}</option>`).join("")}</select></div>
            <div class="ui-field"><label for="sp-attempt">CA Final Attempt (May / November only)</label><select id="sp-attempt"><option value="May 2027">May 2027 \xB7 Official ICAI timetable</option><option value="Nov 2027">Nov 2027 \xB7 Tentative (dates awaited)</option><option value="May 2028">May 2028 \xB7 Tentative (dates awaited)</option><option value="Nov 2028">Nov 2028 \xB7 Tentative (dates awaited)</option></select></div>
            <div class="ui-field"><label for="sp-ca-group">CA Final Target Group</label><select id="sp-ca-group"><option value="both">Both Groups (I &amp; II)</option><option value="group_1">Group I (Papers 1\u20133)</option><option value="group_2">Group II (Papers 4\u20136)</option></select><div id="sp-ca-date-hint" class="sr-meta-note" style="margin-top:4px"></div></div>
            <div class="ui-field"><label for="sp-spom-a-date">SPOM Set A Booked Date (dd/mm/yyyy, any date)</label><input id="sp-spom-a-date" type="date" lang="en-IN" value="${f.LAW_SPOM||""}"></div>
            <div class="ui-field"><label for="sp-spom-b-date">SPOM Set B Booked Date (dd/mm/yyyy, any date)</label><input id="sp-spom-b-date" type="date" lang="en-IN" value="${f.SCPM_SPOM||""}"></div>
            <div class="ui-field"><label for="sp-theme">Theme</label><select id="sp-theme"><option value="system">System</option><option value="light">Light</option><option value="dark">Dark</option><option value="high-contrast">High Contrast (AAA)</option></select></div>
            <div class="ui-field"><label for="sp-goal">Daily Question Target</label><input id="sp-goal" type="number" min="5" max="200" value="${d.daily_goal_questions||d.daily_goal||20}"></div>
            <button type="submit" class="ui-btn ui-btn--primary">Save Preferences</button>
          </form>`,r.querySelector("#sp-default-landing").value=_,r.querySelector("#sp-set").value=String(d.preferred_subject_id||(window.plSubjectCtx?window.plSubjectCtx.getSubjectId():1)),r.querySelector("#sp-attempt").value=S,r.querySelector("#sp-ca-group").value=M,r.querySelector("#sp-theme").value=d.theme||"system",this.updateCaFinalDateHint("sp"),r.querySelector("#sp-attempt").onchange=()=>this.updateCaFinalDateHint("sp"),r.querySelector("#sp-ca-group").onchange=()=>this.updateCaFinalDateHint("sp"),r.querySelector("#sp-prefs-form").onsubmit=async h=>{h.preventDefault(),g("Saving...");let w=Number(document.getElementById("sp-set").value||1),k=document.getElementById("sp-attempt").value||"May 2027",x=document.getElementById("sp-ca-group").value||"both",I={preferred_subject_id:w,target_attempt:k,ca_final_attempt:k,ca_final_group:x,sync_attempt_date:!0,spom_dates:{LAW_SPOM:document.getElementById("sp-spom-a-date").value||"",SCPM_SPOM:document.getElementById("sp-spom-b-date").value||""},theme:document.getElementById("sp-theme").value,default_landing:document.getElementById("sp-default-landing").value||"home",daily_goal:Number(document.getElementById("sp-goal").value||20),daily_goal_questions:Number(document.getElementById("sp-goal").value||20)},c=await window.app.apiFetch("/api/user/preferences",{method:"POST",body:I}),$=await c.json().catch(()=>({}));c.ok&&$.data&&(this.prefs=$.data),this.applyPreferences($.data||I),window.app?.switchSubject&&await window.app.switchSubject(w,{showToastMessage:!1,persist:!1}),g(c.ok?"Saved":"Failed")}}else e==="data"?r.innerHTML=`
          <h3>Data &amp; Privacy</h3>
          <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.exportUserJson()">Export All My Data (JSON)</button>
          <hr style="margin:16px 0;border-color:var(--ds-border)">
          <p style="color:var(--ds-danger)"><strong>Delete Account:</strong> Type your handle (<code>${n.handle||n.user_id}</code>) to permanently delete all data.</p>
          <input id="sp-del-handle" type="text" placeholder="Type your handle" style="min-height:44px;padding:8px 12px;border:1px solid var(--ds-border);border-radius:var(--rad-md);margin-right:8px">
          <button type="button" class="ui-btn ui-btn--danger" onclick="plFeatures.deleteAccountFromSettings()">Delete Account</button>`:e==="plan"?r.innerHTML=`
          <h3>Plan &amp; Billing</h3>
          <div class="ui-card"><strong>${i.name||"Free Plan"}</strong><p style="font-size:13px;color:var(--ds-text-muted)">All SPOM practice, mocks, spaced repetition, and revision sheets are free.</p>
          <ul>${Object.entries(o).map(([p,u])=>`<li><code>${p}</code>: ${u.enabled?"Included":"Locked"}</li>`).join("")}</ul></div>`:r.innerHTML=`
          <h3>Help &amp; Legal</h3>
          <p>PrepLedger v3.0.0 \xB7 Independent CA Final SPOM study tool.</p>
          <button type="button" class="ui-btn ui-btn--secondary" onclick="plFeatures.openMethodologyModal()">Methodology &amp; Sources</button>`},async ensureStepUp(){let e=prompt("Confirm your password to continue:");return e?(await window.app.apiFetch("/api/auth/step-up",{method:"POST",body:{password:e}})).ok:!1},async setPasswordIdentity(){let e=document.getElementById("sp-new-pw")?.value||"";if(e.length<8){window.app.showToast("Password must be at least 8 characters","error");return}let t=await window.app.apiFetch("/api/auth/identities/set-password",{method:"POST",body:{password:e}});t.status===403&&await this.ensureStepUp()&&(t=await window.app.apiFetch("/api/auth/identities/set-password",{method:"POST",body:{password:e}}));let a=await t.json();window.app.showToast(a.message||(a.success?"Password updated":"Failed"),a.success?"success":"error"),a.success&&this.openSettingsPage("identities")},async unlinkIdentity(e){let t=await window.app.apiFetch("/api/auth/identities/unlink",{method:"POST",body:{provider:e}});t.status===403&&await this.ensureStepUp()&&(t=await window.app.apiFetch("/api/auth/identities/unlink",{method:"POST",body:{provider:e}}));let a=await t.json();window.app.showToast(a.message||(a.success?"Unlinked":"Failed"),a.success?"success":"error"),a.success&&this.openSettingsPage("identities")},async setupTotpFromSettings(){let t=await(await window.app.apiFetch("/api/auth/totp/setup",{method:"POST",body:{}})).json();if(!t.success)return;let a=document.getElementById("sp-totp-box");a&&(a.innerHTML=`<p style="font-size:12px">Secret: <code>${t.data.secret}</code></p><p style="font-size:12px;word-break:break-all">URI: <code>${t.data.otpauth_uri}</code></p><p style="font-size:12px">Backup codes: <code>${t.data.backup_codes.join(", ")}</code></p><input id="sp-totp-code" type="text" placeholder="6-digit code"><button type="button" class="ui-btn ui-btn--primary" onclick="plFeatures.enableTotpFromSettings()">Verify &amp; Enable</button>`)},async enableTotpFromSettings(){let e=document.getElementById("sp-totp-code")?.value||"",a=await(await window.app.apiFetch("/api/auth/totp/enable",{method:"POST",body:{code:e}})).json();window.app.showToast(a.message||(a.success?"2FA Enabled":"Invalid code"),a.success?"success":"error")},async logoutOtherDevices(){await window.app.apiFetch("/api/auth/logout-all",{method:"POST",body:{}}),location.reload()},async deleteAccountFromSettings(){let e=document.getElementById("sp-del-handle")?.value||"",t=await window.app.apiFetch("/api/user/delete",{method:"POST",body:{confirm_handle:e}});t.status===403&&await this.ensureStepUp()&&(t=await window.app.apiFetch("/api/user/delete",{method:"POST",body:{confirm_handle:e}}));let a=await t.json();a.success?location.reload():window.app.showToast(a.error||"Could not delete account","error")}};document.addEventListener("keydown",e=>{(e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"&&(e.preventDefault(),E.openCommandPalette())}),window.plFeatures=E})();})();
