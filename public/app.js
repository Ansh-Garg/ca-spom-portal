/**
 * CA Final SPOM Intelligence Portal - Frontend Application Controller
 * High-Stakes Exam Testing Engine & Pedagogical Revision Platform
 *
 * Minimalist Luxury Aesthetic (Light Theme Default)
 * Strict Evaluation Across TOTAL Questions Perspective (100 Marks Benchmark)
 * 100% Option Shuffling Preservation from Test to Evaluation Sheet
 */

import {
  formatAcademicContent,
  formatMCQInline,
  stripLeadingLabel,
  getPaletteAriaLabel,
  summarizePalette,
  renderPaletteButtonHtml,
} from './src/mcq/format.js';

/**
 * Global Subject Context (Single Source of Truth for active CA Final / SPOM subject)
 */
window.plSubjectCtx = (() => {
  let _subjects = [];
  let _currentSubjectId = 1;
  let _enabled = false;
  const _listeners = new Set();

  function _findSubject(idOrCode) {
    if (!idOrCode) return null;
    const raw = String(idOrCode).trim();
    return _subjects.find(s => String(s.id) === raw || String(s.code).toUpperCase() === raw.toUpperCase() || String(s.legacy_set || '').toUpperCase() === raw.toUpperCase()) || null;
  }

  function getSubjects() {
    return _subjects.slice();
  }

  function getSubject() {
    return _subjects.find(s => Number(s.id) === Number(_currentSubjectId)) || _subjects[0] || {
      id: 1, code: 'LAW_SPOM', name: 'Corporate & Economic Laws (SPOM Set A)', paper_number: 101, is_published: true, legacy_set: 'A'
    };
  }

  function getSubjectId() {
    return Number(getSubject().id || 1);
  }

  function getLegacySet() {
    const s = getSubject();
    if (s.legacy_set) return s.legacy_set;
    const c = String(s.code || '').trim().toUpperCase();
    if (c === 'LAW_SPOM') return 'A';
    if (c === 'SCPM_SPOM') return 'B';
    return c || 'A';
  }

  function subscribe(fn) {
    if (typeof fn === 'function') _listeners.add(fn);
    return () => _listeners.delete(fn);
  }

  function _notify() {
    const subj = getSubject();
    _listeners.forEach(fn => {
      try { fn(subj); } catch (e) { console.warn('plSubjectCtx listener error:', e); }
    });
  }

  function _stageLabel(subj) {
    const p = Number(subj?.paper_number || 0);
    if (p >= 100) return 'SPOM';
    if (p >= 1 && p <= 3) return 'Group I';
    if (p >= 4 && p <= 6) return 'Group II';
    return 'CA Final';
  }

  function renderSwitcher() {
    const pills = document.getElementById('legacy-set-pills');
    const useInlineReact = _enabled && _subjects.length > 0 && window.plReact?.refreshPaperBar;
    if (pills) pills.style.display = useInlineReact ? 'none' : 'flex';
    if (window.plReact?.refreshPaperBar) {
      window.plReact.refreshPaperBar();
    }

    const prefSet = document.getElementById('pref-set');
    if (prefSet && _subjects.length) {
      prefSet.innerHTML = _subjects.filter(s => s.is_published).map(s => `<option value="${s.id}">${s.name}</option>`).join('');
      prefSet.value = String(getSubjectId());
    }
  }

  async function toggleNotifySubject(sid) {
    try {
      const subj = _findSubject(sid);
      const next = !(subj && subj.notify_on_launch);
      const res = await window.app.apiFetch(`/api/v1/subjects/${sid}/enroll`, {
        method: 'POST',
        body: { notify_on_launch: next }
      });
      const d = await res.json();
      if (d && d.success && Array.isArray(d.data)) {
        _subjects = d.data;
        openSyllabusModal();
        if (window.app?.showToast) {
          window.app.showToast(next ? `We'll notify you when ${subj?.name || 'this paper'} launches.` : 'Launch notification removed.', 'info');
        }
      }
    } catch (e) {}
  }

  function openSyllabusModal() {
    if (window.plReact && window.plReact.openSyllabusHub) {
      window.plReact.openSyllabusHub();
      return;
    }
    const groups = [
      {
        title: 'Stage 1 · Self-Paced Online Modules (SPOM)',
        subtitle: 'Mandatory pre-exam qualification (50% pass in 100M CBT, zero negative marking)',
        items: _subjects.filter(s => Number(s.paper_number || 0) >= 100),
      },
      {
        title: 'Stage 2 · CA Final Group I',
        subtitle: 'Core Financial Reporting, Valuation & Assurance (Papers 1–3)',
        items: _subjects.filter(s => Number(s.paper_number || 0) >= 1 && Number(s.paper_number || 0) <= 3),
      },
      {
        title: 'Stage 3 · CA Final Group II',
        subtitle: 'Taxation & Multidisciplinary Case Studies (Papers 4–6)',
        items: _subjects.filter(s => Number(s.paper_number || 0) >= 4 && Number(s.paper_number || 0) <= 6),
      },
    ];
    const activeId = getSubjectId();
    const html = groups.map(g => `
      <div class="syllabus-stage-group">
        <div class="syllabus-stage-head">
          <h4>${g.title}</h4>
          <p>${g.subtitle}</p>
        </div>
        <div class="syllabus-paper-grid">
          ${g.items.map(s => {
            const isActive = Number(s.id) === Number(activeId);
            const paperTag = Number(s.paper_number) >= 100
              ? (s.code === 'LAW_SPOM' ? 'Set A' : 'Set B')
              : `Paper ${s.paper_number}`;
            if (s.is_published) {
              return `<div class="syllabus-paper-card ${isActive ? 'is-active' : ''}">
                <div class="syllabus-paper-top">
                  <span class="badge badge-info">${paperTag}</span>
                  <span class="badge badge-success">${isActive ? 'Active' : 'Live'}</span>
                </div>
                <strong>${s.name}</strong>
                <span class="syllabus-paper-meta">${s.chapter_count || 0} chapters &middot; ${s.mcq_count || 0} MCQs</span>
                <button type="button" class="btn ${isActive ? 'btn-secondary' : 'btn-primary'} btn-sm" onclick="app.switchSubject(${s.id}); window.plOverlayMgr && window.plOverlayMgr.closeTop();">${isActive ? 'Selected' : 'Switch to Paper'}</button>
              </div>`;
            }
            return `<div class="syllabus-paper-card is-upcoming">
              <div class="syllabus-paper-top">
                <span class="badge badge-neutral">${paperTag}</span>
                <span class="badge badge-neutral">Coming Soon</span>
              </div>
              <strong>${s.name}</strong>
              <span class="syllabus-paper-meta">ICAI New Scheme syllabus</span>
              <button type="button" class="btn btn-secondary btn-sm" onclick="window.plSubjectCtx.toggleNotifySubject(${s.id})">${s.notify_on_launch ? '✓ Notifying on Launch' : 'Notify Me'}</button>
            </div>`;
          }).join('')}
        </div>
      </div>`).join('');
    if (window.plFeatures && window.plFeatures._ensureModal) {
      window.plFeatures._ensureModal('pl-syllabus-modal', 'CA Final & SPOM Syllabus Hub', html);
    }
  }

  async function loadSubjects(preferredSubjectId = null) {
    try {
      const res = await window.app.apiFetch('/api/v1/subjects');
      const d = await res.json();
      if (d && d.success && Array.isArray(d.data)) {
        _subjects = d.data;
        _enabled = Boolean(d.enable_subject_model);
        const target = _findSubject(preferredSubjectId)
          || _subjects.find(s => s.is_published && s.is_enrolled)
          || _subjects.find(s => s.is_published)
          || _subjects[0];
        if (target) {
          _currentSubjectId = Number(target.id);
        }
        renderSwitcher();
      }
    } catch (e) {
      console.warn('loadSubjects failed:', e);
    }
    return getSubject();
  }

  async function setSubject(idOrCode, { persist = true, silent = false } = {}) {
    const target = _findSubject(idOrCode);
    if (!target) return getSubject();
    if (!target.is_published) {
      if (window.app?.showToast) window.app.showToast(`${target.name} syllabus is coming soon.`, 'info');
      renderSwitcher();
      return getSubject();
    }
    _currentSubjectId = Number(target.id);
    if (window.app) {
      window.app.currentSet = getLegacySet();
    }
    renderSwitcher();
    if (persist && window.app?.userProfile) {
      window.app.apiFetch('/api/user/preferences', {
        method: 'POST',
        body: { preferred_subject_id: _currentSubjectId, preferred_set: getLegacySet() }
      }).catch(() => {});
    }
    if (!silent) _notify();
    return target;
  }

  return {
    getSubjects,
    getSubject,
    getSubjectId,
    getLegacySet,
    isEnabled: () => _enabled,
    subscribe,
    loadSubjects,
    renderSwitcher,
    setSubject,
    openSyllabusModal,
    toggleNotifySubject,
  };
})();

const app = {
  // Global State
  currentSet: 'A', // Legacy alias synced from plSubjectCtx
  activeTab: 'home',
  currentMockMode: 'full_mock_50', // 'full_mock_50', 'full_mock_70', 'quick_blitz'
  currentHandbookCategory: 'summary', // 'summary', 'limits', 'confused', 'traps', 'intelligence'
  currentHandbookChapter: null,
  currentMistakeFilter: 'all', // 'all', 'unrevised', 'reviewed', 'mastered', 'starred'
  currentQBFilter: {
    set: 'all',
    chapter: 'all',
    source: 'all',
    section: 'all',
    search: ''
  },

  // Cached Data Repositories
  chapters: [],
  intelligenceDashboard: null,
  bookmarkedList: [],
  mistakesList: [],
  qbQuestions: [],

  // Intelligent Practice Engine State (10 Targeted Modes)
  // Chapter Selection Studio State
  selectedChapters: [],

  practiceState: {
    active: false,
    mode: 'mixed',
    chapterCode: null,
    count: 10,
    questions: [],
    currentIndex: 0,
    selectedOption: null,
    isAnswerChecked: false,
    score: 0,
    correctCount: 0,
    incorrectCount: 0,
    startTime: null
  },

  // Question Bank Coverage & Mastery Hub State
  coverageState: {
    data: null,
    selectedCohort: 'never_attempted', // 'never_attempted', 'wrong_many_times', 'correct_many_times', 'attempted'
    selectedChapter: 'all',
    activeSubtab: 'coverage'
  },

  // CBT Mock Simulator State (TCS iON Emulation)
  mockExam: {
    active: false,
    questions: [],
    currentIndex: 0,
    userResponses: {}, // q_id -> 'A', 'B', 'C', 'D'
    correctKeysMap: {}, // q_id -> shuffled_correct_key
    statuses: [],      // 'not-visited', 'not-answered', 'answered', 'marked-review', 'answered-marked'
    timeRemaining: 10800, // in seconds (180 mins)
    timerInterval: null,
    startTime: null,
    totalQuestions: 50,
    maxMarks: 100,
    currentSectionFilter: 'all' // 'all', 'Part I', 'Part II'
  },

  // Last Test Evaluation Record
  lastResult: null,

  // =========================================================================
  // Multi-Tenant Personal Workspace & Local Caching Engine
  // =========================================================================

  getUserId() {
    if (this.isAuthenticated && this.userProfile && this.userProfile.user_id) {
      return this.userProfile.user_id;
    }
    let uid = null;
    try {
      uid = localStorage.getItem('spom_uid');
    } catch (e) {}

    if (!uid) {
      const match = document.cookie.match(/(?:^|;\s*)spom_uid\s*=\s*([^;]+)/);
      if (match && match[1]) {
        uid = match[1].trim();
      }
    }

    if (!uid) {
      const num = Math.floor(10000 + Math.random() * 90000);
      uid = `guest${num}`;
    }

    try {
      localStorage.setItem('spom_uid', uid);
    } catch (e) {}

    try {
      document.cookie = `spom_uid=${uid}; Path=/; Max-Age=315360000; SameSite=Lax`;
    } catch (e) {}

    return uid;
  },

  clearGuestIdentity() {
    try { localStorage.removeItem('spom_uid'); } catch (e) {}
    try { document.cookie = 'spom_uid=; Path=/; Max-Age=0; SameSite=Lax'; } catch (e) {}
  },

  getCache(key) {
    try {
      const fullKey = `spom_cache_${this.getUserId()}_${key}`;
      const raw = localStorage.getItem(fullKey);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return parsed.data;
    } catch (e) {
      return null;
    }
  },

  setCache(key, data) {
    try {
      const fullKey = `spom_cache_${this.getUserId()}_${key}`;
      const item = {
        timestamp: Date.now(),
        data: data
      };
      localStorage.setItem(fullKey, JSON.stringify(item));
    } catch (e) {}
  },

  clearUserCache() {
    try {
      const prefix = `spom_cache_${this.getUserId()}_`;
      const toRemove = [];
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i);
        if (k && k.startsWith(prefix)) {
          toRemove.push(k);
        }
      }
      toRemove.forEach(k => localStorage.removeItem(k));
    } catch (e) {}
  },

  getCsrfToken() {
    if (this.csrfToken) return this.csrfToken;
    const m = document.cookie.match(/(?:^|;\s*)pl_csrf\s*=\s*([^;]+)/);
    return m ? m[1].trim() : '';
  },

  async apiFetch(url, options = {}) {
    const method = (options.method || 'GET').toUpperCase();
    const headers = Object.assign({}, options.headers || {});
    const csrf = this.getCsrfToken();
    if (csrf) {
      headers['X-CSRF-Token'] = csrf;
    }

    if (options.body && typeof options.body === 'object' && !(options.body instanceof FormData)) {
      headers['Content-Type'] = headers['Content-Type'] || 'application/json';
      options.body = JSON.stringify(options.body);
    }

    if (method === 'GET' && !options.noCoalesce) {
      this._inFlightGets = this._inFlightGets || new Map();
      const existing = this._inFlightGets.get(url);
      if (existing) {
        const res = await existing;
        return res.clone();
      }
      const reqPromise = fetch(url, { ...options, headers, credentials: 'same-origin' })
        .finally(() => { this._inFlightGets.delete(url); });
      this._inFlightGets.set(url, reqPromise);
      const res = await reqPromise;
      if (res.status === 401 && this.isAuthenticated && !url.startsWith('/api/auth/')) {
        this.isAuthenticated = false;
        this.clearGuestIdentity();
        this.showLandingOrApp(false);
        this.openAuthScreen('login');
        this.showToast("Session expired. Please log in again.", 'warning');
      }
      return res.clone();
    }

    const res = await fetch(url, {
      ...options,
      headers,
      credentials: 'same-origin'
    });

    if (res.status === 401 && this.isAuthenticated && !url.startsWith('/api/auth/')) {
      this.isAuthenticated = false;
      this.clearGuestIdentity();
      this.showLandingOrApp(false);
      this.openAuthScreen('login');
      this.showToast("Session expired. Please log in again.", 'warning');
    } else if (res.status === 403 && !url.startsWith('/api/auth/')) {
      res.clone().json().then(d => {
        if (d && d.error === 'password_reset_required') this.openForceResetModal();
      }).catch(() => {});
    }
    return res;
  },

  setActiveUserId(uid) {
    if (!uid) return;
    try {
      const prev = localStorage.getItem('spom_uid');
      if (prev !== uid) {
        localStorage.removeItem('pl_study_room_cache_v1');
        localStorage.removeItem('pl_sr_pomodoro_run_v2');
      }
      localStorage.setItem('spom_uid', uid);
    } catch (e) {}
    try {
      document.cookie = `spom_uid=${uid}; Path=/; Max-Age=315360000; SameSite=Lax`;
    } catch (e) {}
  },

  updateWorkspaceUI() {
    const uid = this.getUserId();
    const profile = this.userProfile || {
      user_id: uid,
      username: uid,
      auth_type: uid.startsWith('g_') ? 'google' : 'guest',
      name: uid.startsWith('g_') ? 'Google User' : 'Guest Student',
      email: null,
      picture: null,
      has_password: false
    };
    const isGoogle = (profile.auth_type === 'google' || profile.auth_type === 'both' || Boolean(profile.google_sub));
    const handle = profile.username || uid;
    const formattedHandle = isGoogle ? `@${handle}` : handle;

    // Top navbar pill
    const dispEl = document.getElementById('user-id-display');
    const navAvatar = document.getElementById('nav-user-avatar');
    const navDot = document.getElementById('nav-user-dot');
    if (dispEl) {
      // Show the student's first name when they have one; the full name and handle stay in the tooltip.
      const realName = profile.name && !['Guest Student', 'Google User'].includes(profile.name) ? profile.name : '';
      dispEl.textContent = realName ? realName.split(' ')[0].slice(0, 14) : formattedHandle;
      dispEl.title = realName ? `${realName} (${formattedHandle})` : formattedHandle;
    }
    if (navAvatar && navDot) {
      if (isGoogle && profile.picture) {
        navAvatar.src = profile.picture;
        navAvatar.style.display = 'inline-block';
        navDot.style.display = 'none';
      } else {
        navAvatar.style.display = 'none';
        navDot.style.display = 'inline-block';
      }
    }

    // Modal fields
    const fullEl = document.getElementById('workspace-id-full');
    if (fullEl) fullEl.textContent = formattedHandle;

    const handleLabel = document.getElementById('active-handle-label');
    if (handleLabel) {
      handleLabel.textContent = isGoogle ? 'Your Unique @Username' : 'Your Unique Guest ID';
    }

    const mName = document.getElementById('modal-user-name');
    const mEmail = document.getElementById('modal-user-email');
    const mBadge = document.getElementById('modal-auth-badge');
    const mAvatar = document.getElementById('modal-user-avatar');
    const mFallback = document.getElementById('modal-user-fallback-avatar');
    const googleSection = document.getElementById('google-signin-section');
    const signedInActions = document.getElementById('google-signedin-actions');
    const usernameSection = document.getElementById('username-customize-section');
    const customUsernameInput = document.getElementById('custom-username-input');
    const pwStatusBadge = document.getElementById('password-status-badge');
    const pwTitle = document.getElementById('password-section-title');

    if (mName) mName.textContent = profile.name || (isGoogle ? 'Google User' : 'Guest Student');
    if (mEmail) {
      mEmail.textContent = isGoogle
        ? (profile.email || `Handle: @${handle}`)
        : (profile.has_password ? `ID: ${handle} · Password Protected` : `ID: ${handle} · Set a password below`);
    }
    if (mBadge) {
      mBadge.textContent = isGoogle ? 'Google' : (profile.has_password ? 'Guest · Secured' : 'Guest');
      mBadge.className = isGoogle ? 'badge success' : (profile.has_password ? 'badge success' : 'badge primary');
    }
    if (mAvatar && mFallback) {
      if (isGoogle && profile.picture) {
        mAvatar.src = profile.picture;
        mAvatar.style.display = 'block';
        mFallback.style.display = 'none';
      } else {
        mAvatar.style.display = 'none';
        mFallback.style.display = 'flex';
        mFallback.textContent = (profile.name || handle || 'G').charAt(0).toUpperCase();
      }
    }

    if (pwStatusBadge) {
      pwStatusBadge.textContent = profile.has_password ? 'Password Set ✓' : 'Not Set';
      pwStatusBadge.className = profile.has_password ? 'badge success' : 'badge warning';
    }
    if (pwTitle) {
      pwTitle.textContent = profile.has_password
        ? 'Update Account Password'
        : 'Set a Password to Save & Protect Progress';
    }

    if (usernameSection) usernameSection.style.display = isGoogle ? 'block' : 'none';
    if (customUsernameInput && isGoogle && document.activeElement !== customUsernameInput) {
      customUsernameInput.value = handle;
    }

    if (googleSection) googleSection.style.display = isGoogle ? 'none' : 'block';
    if (signedInActions) signedInActions.style.display = isGoogle ? 'block' : 'none';
  },

  async initAuth() {
    try {
      const sig = typeof AbortSignal !== 'undefined' && AbortSignal.timeout ? AbortSignal.timeout(20000) : undefined;
      const [cfgRes, meRes] = await Promise.all([
        fetch('/api/config/public', { credentials: 'same-origin', signal: sig }),
        fetch('/api/user/me', { credentials: 'same-origin', signal: sig })
      ]);
      const cfg = cfgRes.ok ? await cfgRes.json() : {};
      const me = meRes.ok ? await meRes.json() : { success: false, authenticated: false };

      if (cfg.success) {
        this.authConfig = cfg;
        this.applyBrandConfig(cfg);
      }

      if (!meRes.ok && meRes.status >= 500) {
        this.showToast("Server is waking up — please wait a moment and retry.", 'warning');
      }

      if (me.success && me.authenticated && me.profile) {
        this.isAuthenticated = true;
        this.userProfile = me.profile;
        this.entitlements = me.entitlements || {};
        this.csrfToken = me.csrf_token || '';
        this.setActiveUserId(me.user_id);

        if (me.profile.needs_handle) {
          this.clearGuestIdentity();
      this.showLandingOrApp(false);
          this.openAuthScreen('choose-id');
          return false;
        }

        const legacyBanner = document.getElementById('legacy-claim-banner');
        if (legacyBanner) {
          legacyBanner.style.display = me.legacy_pending ? 'flex' : 'none';
        }
        this.showLandingOrApp(true);
        this.updateWorkspaceUI();
        if (me.profile.must_reset_password) {
          this.openForceResetModal();
        }
        return true;
      } else {
        this.isAuthenticated = false;
        this.userProfile = null;
        this.clearGuestIdentity();
      this.showLandingOrApp(false);
        this.loadLandingStats();
        this.handleInitialPublicRoute();
        return false;
      }
    } catch (e) {
      console.warn("Auth init error:", e);
      this.clearGuestIdentity();
      this.showLandingOrApp(false);
      return false;
    } finally {
      const overlay = document.getElementById('cold-start-overlay');
      if (overlay) overlay.style.display = 'none';
    }
  },

  applyBrandConfig(cfg) {
    document.querySelectorAll('[data-brand-name]').forEach(el => {
      el.textContent = cfg.brand_name || 'PrepLedger';
    });
    document.querySelectorAll('[data-brand-descriptor]').forEach(el => {
      el.textContent = cfg.brand_descriptor || 'CA Final SPOM practice and mocks';
    });
    const contactLink = document.getElementById('landing-contact-link');
    if (contactLink) {
      if (cfg.contact_configured && cfg.support_email) {
        contactLink.href = `mailto:${cfg.support_email}`;
        contactLink.style.display = 'inline';
      } else {
        contactLink.style.display = 'none';
      }
    }
    document.title = `${cfg.brand_name || 'PrepLedger'} · ${cfg.brand_descriptor || 'CA Final SPOM practice and mocks'}`;
  },

  showLandingOrApp(authenticated) {
    const landing = document.getElementById('landing-view');
    const shell = document.getElementById('app-shell');
    const inStudyRoom = Boolean(authenticated) && this.activeTab === 'study-room';
    document.body.classList.toggle('sr-workspace-active', inStudyRoom);
    if (!authenticated) {
      document.body.classList.remove('sr-workspace-active');
      this._userPickedTab = false;
    }
    if (landing) landing.style.display = authenticated ? 'none' : 'block';
    if (shell) shell.style.display = authenticated ? 'flex' : 'none';
  },

  async loadLandingStats() {
    try {
      const res = await fetch('/api/landing/stats');
      const d = await res.json();
      if (d.success && d.data) {
        const s = d.data;
        const map = {
          'landing-set-a-mcqs': s.set_a_mcqs,
          'landing-set-a-ch': s.set_a_chapters,
          'landing-set-b-mcqs': s.set_b_mcqs,
          'landing-set-b-ch': s.set_b_chapters
        };
        Object.entries(map).forEach(([id, val]) => {
          const el = document.getElementById(id);
          if (el && val !== undefined) el.textContent = val;
        });
        const spEl = document.getElementById('landing-social-proof');
        if (spEl && (s.total_mcqs || s.total_learners || s.total_mocks)) {
          const parts = [];
          if (s.total_mcqs) parts.push(`${Number(s.total_mcqs).toLocaleString('en-IN')} MCQs`);
          if (s.total_papers) parts.push(`${Number(s.total_papers)} papers`);
          if (s.total_learners) parts.push(`${Number(s.total_learners).toLocaleString('en-IN')} ${Number(s.total_learners) === 1 ? 'learner' : 'learners'}`);
          if (s.total_mocks) parts.push(`${Number(s.total_mocks).toLocaleString('en-IN')} ${Number(s.total_mocks) === 1 ? 'mock' : 'mocks'} completed`);
          if (parts.length) {
            spEl.textContent = parts.join(' · ');
            spEl.style.display = 'block';
          }
        }
      }
    } catch (e) {}
  },

  handleInitialPublicRoute() {
    const p = window.location.pathname;
    if (p === '/login') this.openAuthScreen('login');
    else if (p === '/signup') this.openAuthScreen('signup');
    else if (p === '/recover') this.openAuthScreen('recover');
    else if (p === '/privacy') this.openLegalModal('privacy');
    else if (p === '/terms') this.openLegalModal('terms');
    else if (p === '/disclaimer') this.openLegalModal('disclaimer');
    else if (p === '/contact') this.openLegalModal('contact');
  },

  navigateRoute(route) {
    try { history.pushState({}, '', route); } catch (e) {}
  },

  _ensureGsiLoaded() {
    if (window.google?.accounts?.id || document.getElementById('pl-gsi-script')) return;
    if (!this.googleClientId && !this.authConfig?.google_client_id) return;
    const s = document.createElement('script');
    s.id = 'pl-gsi-script';
    s.src = 'https://accounts.google.com/gsi/client';
    s.async = true;
    s.defer = true;
    s.onload = () => { try { this.renderAuthGoogleButton(); } catch (e) {} };
    document.head.appendChild(s);
  },

  _loadScriptOnce(src, id, isModule = false) {
    if (document.getElementById(id)) return Promise.resolve();
    return new Promise((resolve) => {
      const s = document.createElement('script');
      s.id = id;
      if (isModule) s.type = 'module';
      s.src = src;
      s.defer = true;
      s.onload = () => resolve();
      s.onerror = () => resolve();
      document.body.appendChild(s);
    });
  },

  async _ensureAppBundlesLoaded() {
    await Promise.all([
      this._loadScriptOnce('dist/src/react-app.js?v=20261230b', 'pl-react-bundle', true),
      this._loadScriptOnce('dist/features.js?v=20261230b', 'pl-features-bundle', false)
    ]);
  },

  async _ensureStudyRoomLoaded() {
    if (window.plStudyRoom && window.plStudyRoom.render) return;
    await this._loadScriptOnce('dist/src/study-room-entry.js?v=20261230b', 'pl-study-room-bundle', true);
    // Allow ESM module graph to finish evaluating before resolving
    for (let i = 0; i < 40 && !(window.plStudyRoom && window.plStudyRoom.render); i++) {
      await new Promise((r) => setTimeout(r, 25));
    }
  },

  openAuthScreen(mode = 'login', preferred = null) {
    const modal = document.getElementById('auth-screen-modal');
    if (!modal) return;
    this._ensureGsiLoaded();
    this.switchAuthScreen(mode);
    modal.classList.add('active');
    if (mode === 'login' && preferred === 'google') {
      this.renderAuthGoogleButton();
    }
  },

  closeAuthScreen() {
    const modal = document.getElementById('auth-screen-modal');
    if (modal) modal.classList.remove('active');
  },

  switchAuthScreen(mode) {
    const panes = ['login', 'signup', 'choose-id', 'recover'];
    panes.forEach(p => {
      const el = document.getElementById(`auth-pane-${p}`);
      if (el) el.style.display = p === mode ? 'block' : 'none';
      const tab = document.getElementById(`auth-tab-${p}`);
      if (tab) tab.classList.toggle('active', p === mode);
    });

    const tabsBar = document.getElementById('auth-screen-tabs');
    const closeBtn = document.getElementById('auth-modal-close-btn');
    const titleEl = document.getElementById('auth-modal-title');
    if (tabsBar) tabsBar.style.display = mode === 'choose-id' ? 'none' : 'flex';
    if (closeBtn) closeBtn.style.display = mode === 'choose-id' ? 'none' : 'block';

    if (titleEl) {
      const titles = {
        login: `Log in to ${this.authConfig?.brand_name || 'PrepLedger'}`,
        signup: 'Create Guest Account',
        'choose-id': 'Choose Your Unique @Handle',
        recover: 'Recover Account via Google'
      };
      titleEl.textContent = titles[mode] || 'Sign in';
    }

    if (mode === 'login') {
      this.renderAuthGoogleButton(0, 'auth-google-btn');
      const inp = document.getElementById('auth-login-id');
      if (inp) setTimeout(() => inp.focus(), 50);
    } else if (mode === 'recover') {
      this.renderAuthGoogleButton(0, 'auth-recover-google-btn');
    } else if (mode === 'signup') {
      const sfs = document.getElementById('signup-form-step');
      if (sfs) sfs.style.display = 'block';
      this.regenerateSignupGuestId();
    }
  },

  _gisButtonTheme() {
    const t = document.documentElement.getAttribute('data-theme') || 'light';
    return (t === 'dark' || t === 'high-contrast' || (t === 'system' && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches))
      ? 'filled_black'
      : 'outline';
  },

  renderAuthGoogleButton(retries = 0, targetId = 'auth-google-btn') {
    const btnBox = document.getElementById(targetId);
    const fbBox = targetId === 'auth-google-btn' ? document.getElementById('auth-google-fallback') : null;
    if (!btnBox) return;
    const cfg = this.authConfig;
    if (cfg && cfg.google_enabled && cfg.google_client_id) {
      if (window.google?.accounts?.id) {
        try {
          if (fbBox) fbBox.style.display = 'none';
          btnBox.style.display = 'flex';
          btnBox.innerHTML = '';
          if (!this._gisInitialized) {
            window.google.accounts.id.initialize({
              client_id: cfg.google_client_id,
              callback: (resp) => this.handleGoogleCredentialResponse(resp)
            });
            this._gisInitialized = true;
          }
          window.google.accounts.id.renderButton(btnBox, {
            theme: this._gisButtonTheme(),
            size: 'large',
            width: 300,
            text: 'continue_with'
          });
          return;
        } catch (err) {
          console.warn('GIS renderAuthGoogleButton fallback:', err);
        }
      } else if (retries < 24) {
        setTimeout(() => this.renderAuthGoogleButton(retries + 1, targetId), 250);
        return;
      }
    }
    btnBox.style.display = 'none';
    if (fbBox) fbBox.style.display = 'block';
  },

  regenerateSignupGuestId() {
    const inp = document.getElementById('signup-guest-id');
    if (inp) {
      const num = Math.floor(10000 + Math.random() * 90000);
      inp.value = `guest${num}`;
    }
  },

  copyTextValue(val) {
    if (!val) return;
    if (navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(val).then(() => this.showToast(`Copied ${val}`, 'success'));
    } else {
      this.showToast(`ID: ${val}`, 'info');
    }
  },

  togglePwVisibility(inputId, btn) {
    const inp = document.getElementById(inputId);
    if (!inp) return;
    const show = inp.type === 'password';
    inp.type = show ? 'text' : 'password';
    if (btn) btn.textContent = show ? 'Hide' : 'Show';
  },

  checkCapsLock(ev, warnId) {
    const el = document.getElementById(warnId);
    if (el && ev.getModifierState) {
      el.style.display = ev.getModifierState('CapsLock') ? 'block' : 'none';
    }
  },

  updateStrengthMeter(pw) {
    const fill = document.getElementById('signup-strength-fill');
    const txt = document.getElementById('signup-strength-text');
    if (!fill || !txt) return;
    let score = 0;
    if (pw.length >= 8) score++;
    if (pw.length >= 12) score++;
    if (/[A-Z]/.test(pw) && /[a-z]/.test(pw)) score++;
    if (/\d/.test(pw) || /[^A-Za-z0-9]/.test(pw)) score++;
    const pct = [0, 25, 50, 75, 100][score];
    const colors = ['var(--ds-danger)', 'var(--ds-danger)', '#f59e0b', '#10b981', '#059669'];
    const labels = ['', 'Weak', 'Fair', 'Good', 'Strong'];
    fill.style.width = `${pct}%`;
    fill.style.background = colors[score];
    txt.textContent = pw ? `Strength: ${labels[score]}` : '';
  },

  async submitLoginForm(e) {
    e.preventDefault();
    const idEl = document.getElementById('auth-login-id');
    const pwEl = document.getElementById('auth-login-pw');
    const totpWrap = document.getElementById('auth-login-totp-wrap');
    const totpEl = document.getElementById('auth-login-totp');
    const remEl = document.getElementById('auth-login-remember');
    const errEl = document.getElementById('auth-login-error');
    const btn = document.getElementById('auth-login-submit');
    if (errEl) errEl.style.display = 'none';
    if (btn) btn.disabled = true;

    try {
      const payload = {
        identifier: (idEl?.value || '').trim(),
        password: (pwEl?.value || '').trim(),
        remember_me: Boolean(remEl?.checked)
      };
      const totpVal = (totpEl?.value || '').trim();
      if (totpVal) payload.totp_code = totpVal;

      const res = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (data.success && data.user) {
        if (totpWrap) totpWrap.style.display = 'none';
        if (totpEl) totpEl.value = '';
        this.csrfToken = data.csrf_token || '';
        this.userProfile = data.user;
        this.isAuthenticated = true;
        this.setActiveUserId(data.user_id);
        this.closeAuthScreen();
        this.showLandingOrApp(true);
        await this.bootstrapAuthenticatedApp();
        if (data.user.must_reset_password) {
          this.openForceResetModal();
        } else {
          this.showToast(`Welcome back, @${data.user.handle || data.user.user_id}`, 'success');
        }
      } else if (data.totp_required) {
        if (totpWrap) totpWrap.style.display = 'block';
        if (totpEl) totpEl.focus();
        if (errEl) {
          errEl.textContent = data.error || 'Enter your 6-digit 2FA code.';
          errEl.style.display = 'block';
        }
      } else {
        if (errEl) {
          errEl.textContent = data.message || data.error || 'Incorrect ID or password';
          errEl.style.display = 'block';
        }
      }
    } catch (err) {
      if (errEl) {
        errEl.textContent = 'Network error. Please try again.';
        errEl.style.display = 'block';
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  },

  async submitGuestSignup(e) {
    e.preventDefault();
    const guestId = (document.getElementById('signup-guest-id')?.value || '').trim();
    const fullName = (document.getElementById('signup-name')?.value || '').replace(/\s+/g, ' ').trim();
    const pw = (document.getElementById('signup-pw')?.value || '').trim();
    const hp = (document.getElementById('signup-hp')?.value || '').trim();
    const errEl = document.getElementById('auth-signup-error');
    const btn = document.getElementById('auth-signup-submit');
    if (errEl) errEl.style.display = 'none';
    if (fullName.length < 2 || fullName.length > 50) {
      if (errEl) {
        errEl.textContent = 'Please enter your full name (2-50 characters).';
        errEl.style.display = 'block';
      }
      document.getElementById('signup-name')?.focus();
      return;
    }
    if (btn) btn.disabled = true;

    try {
      const res = await fetch('/api/auth/guest/signup', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({ sync_id: guestId, name: fullName, password: pw, hp_field: hp, remember_me: true })
      });
      const data = await res.json();
      if (data.success && data.user) {
        this.csrfToken = data.csrf_token || '';
        this.userProfile = data.user;
        this.isAuthenticated = true;
        this.setActiveUserId(data.user_id);
        this.showToast('Account created. Link Google anytime in Settings for recovery.', 'success');
        await this.finishGuestSignupFlow();
      } else {
        if (errEl) {
          errEl.textContent = data.error || 'Could not create account.';
          errEl.style.display = 'block';
        }
      }
    } catch (err) {
      if (errEl) {
        errEl.textContent = 'Network error creating account.';
        errEl.style.display = 'block';
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  },

  async finishGuestSignupFlow() {
    this.closeAuthScreen();
    this.showLandingOrApp(true);
    await this.bootstrapAuthenticatedApp();
    this.showToast(`Welcome, ${this.userProfile?.handle || 'Guest'}!`, 'success');
  },

  debouncedHandleCheck(val) {
    clearTimeout(this._handleTimer);
    const statusEl = document.getElementById('choose-id-status');
    const sugEl = document.getElementById('choose-id-suggestions');
    if (statusEl) statusEl.textContent = 'Checking availability...';
    if (sugEl) sugEl.innerHTML = '';

    this._handleTimer = setTimeout(async () => {
      try {
        const res = await fetch(`/api/handles/check?handle=${encodeURIComponent(val.trim())}`, { credentials: 'same-origin' });
        const d = await res.json();
        if (statusEl) {
          statusEl.textContent = d.status === 'available' ? `✓ @${val.trim()} is available` : `✕ ${d.reason}`;
          statusEl.style.color = d.status === 'available' ? 'var(--ds-success)' : 'var(--ds-danger)';
        }
        if (sugEl && d.suggestions && d.suggestions.length) {
          sugEl.innerHTML = d.suggestions.map(s => `<button type="button" class="handle-chip" onclick="document.getElementById('choose-id-input').value='${s}'; app.debouncedHandleCheck('${s}')">@${s}</button>`).join('');
        }
      } catch (e) {}
    }, 400);
  },

  async submitChooseId() {
    const val = (document.getElementById('choose-id-input')?.value || '').trim();
    const statusEl = document.getElementById('choose-id-status');
    try {
      const res = await this.apiFetch('/api/auth/choose-id', {
        method: 'POST',
        body: { handle: val }
      });
      const d = await res.json();
      if (d.success && d.user) {
        this.userProfile = d.user;
        this.closeAuthScreen();
        this.showLandingOrApp(true);
        await this.bootstrapAuthenticatedApp();
        this.showToast(`Handle @${d.user.handle} claimed!`, 'success');
      } else if (statusEl) {
        statusEl.textContent = `✕ ${d.error || 'Could not claim handle'}`;
        statusEl.style.color = 'var(--ds-danger)';
      }
    } catch (e) {}
  },

  answerLandingDemo(btn, isCorrect) {
    const fb = document.getElementById('landing-demo-feedback');
    document.querySelectorAll('.landing-demo-opt').forEach(b => b.classList.remove('demo-correct', 'demo-wrong'));
    btn.classList.add(isCorrect ? 'demo-correct' : 'demo-wrong');
    if (fb) {
      fb.style.display = 'block';
      const msg = isCorrect
        ? 'Right — Section 149(1) & Rule 3 require every listed company, and public companies with paid-up capital ≥ ₹100 cr or turnover ≥ ₹300 cr, to appoint at least one woman director.'
        : 'Wrong — Section 149(1) & Rule 3 apply to every listed company, and public companies with paid-up capital ≥ ₹100 cr or turnover ≥ ₹300 cr.';
      fb.innerHTML = `<div style="margin-bottom:10px">${msg}</div><button type="button" class="btn btn-primary btn-sm" onclick="app.openAuthScreen('signup')">Create your free account</button>`;
    }
  },

  openLegalModal(kind = 'privacy') {
    const modal = document.getElementById('legal-modal');
    const title = document.getElementById('legal-modal-title');
    const body = document.getElementById('legal-modal-body');
    const brand = this.authConfig?.brand_name || 'PrepLedger';
    const email = this.authConfig?.support_email || '';
    const contactDisplay = email && !email.includes('[') ? email : 'Available via in-app Settings → Help & Support';
    if (!modal || !title || !body) return;

    document.querySelectorAll('#legal-modal-tabs .ui-tab').forEach(b => {
      b.classList.toggle('active', b.dataset.legal === kind);
    });

    if (kind === 'privacy') {
      title.textContent = 'Privacy Policy';
      body.innerHTML = `
        <p><strong>${brand}</strong> respects your privacy and collects only the minimum data needed to run your CA Final SPOM study workspace.</p>
        <h4 style="margin:1rem 0 0.35rem">1. Information We Collect</h4>
        <ul style="padding-left:1.25rem;margin:0 0 0.75rem">
          <li><strong>Account Details:</strong> Display name, Guest ID / @handle, and salted PBKDF2-hashed password when signing up as a Guest.</li>
          <li><strong>Google Sign-In:</strong> Only your basic OpenID profile (name, verified email, and profile picture). We never access your Gmail, Drive, or Google password.</li>
          <li><strong>Study Activity:</strong> Practice attempts, CBT mock scores, bookmarks, Mistakes Book notes, and study preferences (exam date, daily goal, theme).</li>
          <li><strong>Security &amp; Session Cookies:</strong> Essential HttpOnly session and CSRF cookies used strictly for authentication and account protection.</li>
        </ul>
        <h4 style="margin:1rem 0 0.35rem">2. How We Use Your Data</h4>
        <p>Your data is used solely to sync your progress across devices, power spaced-repetition revision, and keep the platform secure. We <strong>never</strong> sell your personal data or display third-party behavioral advertising.</p>
        <h4 style="margin:1rem 0 0.35rem">3. Your Rights &amp; Data Deletion</h4>
        <p>You can export your study data or permanently delete your account (and all associated records) at any time from <strong>Settings → Data &amp; Privacy</strong>.</p>`;
    } else if (kind === 'terms') {
      title.textContent = 'Terms of Use';
      body.innerHTML = `
        <p>By accessing or using <strong>${brand}</strong>, you agree to these Terms of Use.</p>
        <h4 style="margin:1rem 0 0.35rem">1. Account Responsibility</h4>
        <p>You are responsible for providing an accurate display name, safeguarding your password and one-time recovery codes, and all activity under your account.</p>
        <h4 style="margin:1rem 0 0.35rem">2. Acceptable Use</h4>
        <ul style="padding-left:1.25rem;margin:0 0 0.75rem">
          <li>Use the platform solely for personal CA Final SPOM preparation and educational practice.</li>
          <li>Do not submit spam, abusive content, or unauthorized confidential exam material, and do not attempt to scrape, disrupt, or bypass platform security controls.</li>
        </ul>
        <h4 style="margin:1rem 0 0.35rem">3. Intellectual Property &amp; Governing Law</h4>
        <p>Original platform design, code, and study tools belong to <strong>${brand}</strong>. These terms are governed by the laws of India.</p>`;
    } else if (kind === 'disclaimer') {
      title.textContent = 'Independent Study Aid Disclaimer';
      body.innerHTML = `
        <p><strong>${brand}</strong> is an independent educational practice and mock-test platform for CA Final SPOM (Set A &amp; Set B).</p>
        <ul style="padding-left:1.25rem;margin:0.5rem 0">
          <li><strong>No ICAI Affiliation:</strong> ${brand} is not affiliated with, endorsed by, or connected to the Institute of Chartered Accountants of India (ICAI) or any examination body.</li>
          <li><strong>Reference Purpose Only:</strong> Questions, summaries, and explanations are provided strictly as a supplementary study aid and do not replace official ICAI BoS study material.</li>
          <li><strong>Verify Official Updates:</strong> Always cross-check syllabus amendments, exam dates, and official announcements directly with ICAI.</li>
        </ul>`;
    } else {
      title.textContent = 'Contact & Support';
      body.innerHTML = `
        <p>Need help with your account, data export, or reporting a question issue?</p>
        <ul style="padding-left:1.25rem;margin:0.5rem 0">
          <li><strong>Support Contact:</strong> ${email && !email.includes('[') ? `<a href="mailto:${email}">${email}</a>` : contactDisplay}</li>
          <li><strong>Question Corrections:</strong> Use the <em>Report Issue</em> button inside any practice question or mock review to flag it directly to the moderation queue.</li>
          <li><strong>Account &amp; Privacy Requests:</strong> Use <strong>Settings → Data &amp; Privacy</strong> for instant JSON export or full account deletion.</li>
        </ul>`;
    }
    modal.classList.add('active');
  },

  closeLegalModal() {
    const modal = document.getElementById('legal-modal');
    if (modal) modal.classList.remove('active');
  },

  async resolveLegacyClaim(claim) {
    try {
      await this.apiFetch('/api/user/claim-legacy', {
        method: 'POST',
        body: { claim }
      });
      const banner = document.getElementById('legacy-claim-banner');
      if (banner) banner.style.display = 'none';
      await this.refreshAllUserData();
      this.showToast(claim ? 'Previous progress claimed into your account!' : 'Previous progress kept archived.', 'success');
    } catch (e) {}
  },

  async bootstrapAuthenticatedApp() {
    this.clearGuestIdentity();
    this.updateWorkspaceUI();
    await this._ensureAppBundlesLoaded();
    try {
      let prefSubId = null;
      const prefPromise = this.apiFetch('/api/user/preferences').then(r => r.json()).catch(() => null);
      const subjPromise = window.plSubjectCtx ? window.plSubjectCtx.loadSubjects(null).catch(() => null) : Promise.resolve(null);
      const [pd] = await Promise.all([prefPromise, subjPromise]);
      if (pd && pd.success && pd.data) {
        prefSubId = pd.data.preferred_subject_id || pd.data.preferred_set || null;
        if (window.plFeatures) window.plFeatures.prefs = pd.data;
      }
      if (window.plSubjectCtx) {
        const activeSubj = prefSubId ? await window.plSubjectCtx.setSubject(prefSubId, { persist: false, silent: true }) : window.plSubjectCtx.getSubject();
        if (activeSubj) {
          this.currentSet = window.plSubjectCtx.getLegacySet();
          await this.switchSubject(activeSubj.id, { showToastMessage: false, skipDashboardFetches: true, persist: false });
        }
      } else {
        await this.switchSet(this.currentSet || 'A', false, true);
      }
    } catch (e) {
      console.warn("switchSet error:", e);
    }
    this.flushSaveQueue();
    // Respect user's saved default landing page (Dashboard by default; Study Room optional in Settings)
    const srPrefs = (window.plFeatures?.prefs?.prefs?.study_room_settings) || {};
    const landing = srPrefs.default_landing === 'study-room' ? 'study-room' : 'home';
    if (!this._userPickedTab) {
      this.showTab(landing, { auto: true });
    }
    if (window.plFeatures) {
      await window.plFeatures.initAfterAuth();
    }
    // Prefetch Study Room chunk on idle so reminders fire without blocking Dashboard LCP
    if (landing !== 'study-room') {
      const idleLoad = () => { if (this.isAuthenticated) this._ensureStudyRoomLoaded().catch(() => {}); };
      if (typeof window.requestIdleCallback === 'function') {
        window.requestIdleCallback(idleLoad, { timeout: 4000 });
      } else {
        setTimeout(idleLoad, 3500);
      }
    }
  },

  _genClientEventId() {
    return `pl_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`;
  },

  setSaveStatus(state, text) {
    const pill = document.getElementById('save-status-pill');
    if (!pill) return;
    clearTimeout(this._savePillTimer);
    if (state === 'idle') {
      pill.style.display = 'none';
      return;
    }
    const colors = {
      saving: ['#1e293b', '#f8fafc'],
      saved: ['#14532d', '#dcfce7'],
      retrying: ['#7c2d12', '#ffedd5']
    };
    const [bg, fg] = colors[state] || colors.saving;
    pill.style.background = bg;
    pill.style.color = fg;
    pill.textContent = text;
    pill.style.display = 'block';
    if (state === 'saved') {
      this._savePillTimer = setTimeout(() => { pill.style.display = 'none'; }, 2200);
    }
  },

  _getSaveQueue() {
    try {
      return JSON.parse(localStorage.getItem('pl_save_queue_v1') || '[]');
    } catch (e) {
      return [];
    }
  },

  _setSaveQueue(items) {
    try {
      localStorage.setItem('pl_save_queue_v1', JSON.stringify(items.slice(-50)));
    } catch (e) {}
  },

  async flushSaveQueue() {
    if (this._flushingQueue || !this.isAuthenticated) return;
    const queue = this._getSaveQueue();
    if (!queue.length) return;
    this._flushingQueue = true;
    const now = Date.now();
    const remaining = [];
    for (const item of queue) {
      if (!item || !item.url || (now - (item.ts || now)) > 86400000 || (item.retries || 0) >= 5) {
        continue; // Drop expired (>24h) or exhausted items
      }
      try {
        const res = await this.apiFetch(item.url, { method: 'POST', body: item.body });
        const data = await res.json().catch(() => null);
        if (res.ok && data && data.success) {
          continue; // Confirmed saved
        }
        // Drop permanent 4xx errors (e.g. session already submitted / not found) except 401/429
        if (res.status >= 400 && res.status < 500 && res.status !== 401 && res.status !== 429) {
          continue;
        }
        item.retries = (item.retries || 0) + 1;
        remaining.push(item);
      } catch (e) {
        item.retries = (item.retries || 0) + 1;
        remaining.push(item);
      }
    }
    this._setSaveQueue(remaining);
    this._flushingQueue = false;
    if (remaining.length === 0) {
      this.setSaveStatus('saved', 'Saved ✓');
      this.fetchQuestionBankCoverage();
      this.fetchStats();
    } else {
      this.setSaveStatus('retrying', `Failed (${remaining.length} pending) — retrying`);
      setTimeout(() => this.flushSaveQueue(), 10000);
    }
  },

  saveMockDraft() {
    if (!this.mockExam || !this.mockExam.active) return;
    try {
      localStorage.setItem('pl_mock_draft_v1', JSON.stringify({
        setName: this.currentSet,
        mode: this.mockExam.mode,
        currentIndex: this.mockExam.currentIndex,
        userResponses: this.mockExam.userResponses,
        statuses: this.mockExam.statuses,
        savedAt: Date.now()
      }));
    } catch (e) {}
  },

  renderGoogleSignInButton(retries = 0) {
    const container = document.getElementById('google-btn-container');
    const fallbackBox = document.getElementById('google-not-configured-box');
    if (!container || !fallbackBox) return;

    const cfg = this.authConfig;
    if (cfg && cfg.google_enabled && cfg.google_client_id) {
      if (window.google?.accounts?.id) {
        try {
          fallbackBox.style.display = 'none';
          container.style.display = 'flex';
          container.innerHTML = '';
          if (!this._gisInitialized) {
            window.google.accounts.id.initialize({
              client_id: cfg.google_client_id,
              callback: (resp) => this.handleGoogleCredentialResponse(resp)
            });
            this._gisInitialized = true;
          }
          window.google.accounts.id.renderButton(container, {
            theme: this._gisButtonTheme(),
            size: 'large',
            width: 280,
            text: 'signin_with',
            shape: 'rectangular'
          });
          return;
        } catch (err) {
          console.warn('GIS renderGoogleSignInButton fallback:', err);
        }
      } else if (retries < 24) {
        setTimeout(() => this.renderGoogleSignInButton(retries + 1), 250);
        return;
      }
    }
    container.style.display = 'none';
    fallbackBox.style.display = 'block';
  },

  showGoogleSetupInfo() {
    if (this.authConfig?.google_enabled) {
      window.location.href = '/auth/google/start';
      return;
    }
    const hint = document.getElementById('google-setup-hint');
    if (hint) {
      hint.style.display = hint.style.display === 'none' ? 'block' : 'none';
    }
    this.showToast("Google OAuth Client ID is not configured on this server yet. Use Guest Sync ID below for cross-device sync.", 'info');
  },

  async handleGoogleCredentialResponse(response) {
    if (!response || !response.credential) return;
    if (this._googleAuthInFlight) return;
    this._googleAuthInFlight = true;
    const currentGuestId = this.getUserId();
    const mergeEl = document.getElementById('merge-guest-checkbox');
    const mergeGuest = mergeEl ? mergeEl.checked : true;

    try {
      this.showToast("Signing in with Google...", 'info');
      const res = await this.apiFetch('/api/auth/google', {
        method: 'POST',
        body: {
          credential: response.credential,
          guest_user_id: currentGuestId,
          merge_guest: mergeGuest
        }
      });
      const data = await res.json();
      if (data.success && data.user_id) {
        this.csrfToken = data.csrf_token || '';
        this.setActiveUserId(data.user_id);
        this.userProfile = data.user;
        this.isAuthenticated = true;
        this.closeWorkspaceModal();

        if (data.needs_handle) {
          const inp = document.getElementById('choose-id-input');
          if (inp && data.suggested_handle) {
            inp.value = data.suggested_handle;
            this.debouncedHandleCheck(data.suggested_handle);
          }
          this.openAuthScreen('choose-id');
          return;
        }

        this.closeAuthScreen();
        await this.initAuth();
        this.showLandingOrApp(true);
        await this.bootstrapAuthenticatedApp();
        this.showToast(
          data.merged
            ? `Signed in as ${data.user.name || 'Google User'} — guest progress merged!`
            : `Signed in as ${data.user.name || 'Google User'}`,
          'success'
        );
      } else {
        console.error("[Google Sign-In] Backend rejected login:", {
          status: res.status,
          code: data.code || "unknown",
          stage: data.stage || "unknown",
          reason: data.reason || "",
          error: data.error || "Google Sign-In failed"
        });
        this.showToast(data.error || "Google Sign-In failed. Please retry.", 'error');
        this.renderAuthGoogleButton();
        this.renderGoogleSignInButton();
      }
    } catch (err) {
      console.error("[Google Sign-In] Network/parse error:", err);
      this.showToast("Network error during Google Sign-In. Please retry.", 'error');
      this.renderAuthGoogleButton();
      this.renderGoogleSignInButton();
    } finally {
      this._googleAuthInFlight = false;
    }
  },

  async signOutToGuest() {
    try {
      if (window.google && window.google.accounts && window.google.accounts.id) {
        window.google.accounts.id.disableAutoSelect();
      }
      await fetch('/api/auth/logout', { method: 'POST', credentials: 'same-origin' });
      try {
        localStorage.removeItem('pl_study_room_cache_v1');
        localStorage.removeItem('pl_sr_pomodoro_run_v2');
      } catch (e) {}
      this.isAuthenticated = false;
      this.userProfile = null;
      this.csrfToken = '';
      this.closeWorkspaceModal();
      this.clearGuestIdentity();
      this.showLandingOrApp(false);
      this.loadLandingStats();
      this.showToast("Logged out safely.", 'info');
    } catch (err) {
      console.error("Sign out error:", err);
      this.showToast("Failed to sign out", 'error');
    }
  },

  openForceResetModal() {
    const modal = document.getElementById('force-reset-modal');
    const errEl = document.getElementById('force-reset-error');
    const p1 = document.getElementById('force-reset-pw');
    const p2 = document.getElementById('force-reset-pw2');
    if (errEl) errEl.style.display = 'none';
    if (p1) p1.value = '';
    if (p2) p2.value = '';
    if (modal) modal.classList.add('active');
    if (p1) setTimeout(() => p1.focus(), 50);
  },

  async submitForcePasswordReset(e) {
    e.preventDefault();
    const p1 = (document.getElementById('force-reset-pw')?.value || '').trim();
    const p2 = (document.getElementById('force-reset-pw2')?.value || '').trim();
    const errEl = document.getElementById('force-reset-error');
    const btn = document.getElementById('force-reset-submit');
    if (errEl) errEl.style.display = 'none';
    if (p1.length < 8) {
      if (errEl) { errEl.textContent = 'Password must be at least 8 characters.'; errEl.style.display = 'block'; }
      return;
    }
    if (p1 !== p2) {
      if (errEl) { errEl.textContent = 'Passwords do not match.'; errEl.style.display = 'block'; }
      return;
    }
    if (btn) btn.disabled = true;
    try {
      const res = await this.apiFetch('/api/auth/set-password', {
        method: 'POST',
        body: { password: p1 }
      });
      const data = await res.json();
      if (res.ok && data.success && data.user) {
        if (data.csrf_token) this.csrfToken = data.csrf_token;
        this.userProfile = data.user;
        document.getElementById('force-reset-modal')?.classList.remove('active');
        this.updateWorkspaceUI();
        this.showToast('Password updated. You can now continue.', 'success');
      } else if (errEl) {
        errEl.textContent = data.error || 'Could not update password.';
        errEl.style.display = 'block';
      }
    } catch (err) {
      if (errEl) { errEl.textContent = 'Network error. Please retry.'; errEl.style.display = 'block'; }
    } finally {
      if (btn) btn.disabled = false;
    }
  },

  async saveAccountPassword() {
    const pwInput = document.getElementById('account-password-input');
    const password = (pwInput ? pwInput.value : '').trim();
    if (password.length < 4) {
      this.showToast("Password must be at least 4 characters.", 'warning');
      return;
    }
    try {
      const res = await this.apiFetch('/api/auth/set-password', {
        method: 'POST',
        body: { password }
      });
      const data = await res.json();
      if (data.success && data.user) {
        if (data.csrf_token) this.csrfToken = data.csrf_token;
        this.userProfile = data.user;
        if (pwInput) pwInput.value = '';
        this.updateWorkspaceUI();
        this.showToast("Password saved! Your account is now protected across devices.", 'success');
      } else {
        this.showToast(data.error || "Failed to save password", 'error');
      }
    } catch (err) {
      console.error("Set password error:", err);
      this.showToast("Network error saving password", 'error');
    }
  },

  async updateCustomUsername() {
    const input = document.getElementById('custom-username-input');
    const username = (input ? input.value : '').trim();
    if (!username) {
      this.showToast("Please enter a username", 'warning');
      return;
    }
    try {
      const res = await this.apiFetch('/api/auth/username', {
        method: 'POST',
        body: { username }
      });
      const data = await res.json();
      if (data.success && data.user) {
        this.userProfile = data.user;
        this.updateWorkspaceUI();
        this.showToast(`Username updated to @${data.user.username}!`, 'success');
      } else {
        this.showToast(data.error || "Could not update username", 'error');
      }
    } catch (err) {
      console.error("Username update error:", err);
      this.showToast("Network error updating username", 'error');
    }
  },

  async loginWithCredentials() {
    const idInput = document.getElementById('guest-sync-input');
    const pwInput = document.getElementById('login-password-input');
    const identifier = (idInput ? idInput.value : '').trim();
    const password = (pwInput ? pwInput.value : '').trim();

    if (!identifier || identifier.length < 3) {
      this.showToast("Please enter a valid Guest ID (e.g. guest48291) or @username", 'warning');
      return;
    }
    try {
      const res = await this.apiFetch('/api/auth/login', {
        method: 'POST',
        body: { identifier, password }
      });
      const data = await res.json();
      if (data.success && data.user_id) {
        this.setActiveUserId(data.user_id);
        this.userProfile = data.user;
        if (idInput) idInput.value = '';
        if (pwInput) pwInput.value = '';
        this.updateWorkspaceUI();
        await this.refreshAllUserData();
        this.closeWorkspaceModal();
        const label = data.user.auth_type === 'google' ? `@${data.user.username}` : data.user.user_id;
        this.showToast(`Logged in as ${label}! Progress synced.`, 'success');
      } else {
        this.showToast(data.error || "Login failed. Check your ID and password.", 'error');
      }
    } catch (err) {
      console.error("Login error:", err);
      this.showToast("Network error during login", 'error');
    }
  },

  async startNewGuestSession() {
    const pwInput = document.getElementById('new-guest-password-input');
    const password = (pwInput ? pwInput.value : '').trim();
    if (password && password.length < 4) {
      this.showToast("Password must be at least 4 characters (or leave blank to set later).", 'warning');
      return;
    }
    if (!confirm("Create a brand new Guest ID (guest#####)? Your previous account can still be accessed anytime using its ID and password.")) {
      return;
    }
    try {
      const res = await this.apiFetch('/api/auth/guest', {
        method: 'POST',
        body: password ? { password } : {}
      });
      const data = await res.json();
      if (data.success && data.user_id) {
        this.setActiveUserId(data.user_id);
        this.userProfile = data.user;
        if (pwInput) pwInput.value = '';
        this.updateWorkspaceUI();
        await this.refreshAllUserData();
        this.showToast(
          password
            ? `Created ${data.user_id} with password protection!`
            : `Created ${data.user_id}! Set a password above to save across devices.`,
          'success'
        );
      } else {
        this.showToast(data.error || "Failed to create guest session", 'error');
      }
    } catch (err) {
      console.error(err);
      this.showToast("Failed to create new guest session", 'error');
    }
  },

  copyWorkspaceId() {
    const profile = this.userProfile;
    const val = (profile && profile.auth_type === 'google' && profile.username)
      ? `@${profile.username}`
      : this.getUserId();
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(val).then(() => {
        this.showToast(`Copied ${val} to clipboard`, 'success');
      }).catch(() => {
        this.showToast(`ID: ${val}`, 'info');
      });
    } else {
      this.showToast(`ID: ${val}`, 'info');
    }
  },

  async refreshAllUserData() {
    await Promise.all([
      this.fetchQuestionBankCoverage(),
      this.fetchStats(),
      this.fetchReadiness(),
      this.fetchBookmarks(),
      this.fetchMistakes ? this.fetchMistakes() : Promise.resolve()
    ]);
    if (this.activeTab === 'mistakes') {
      this.filterMistakes(this.currentMistakeFilter);
    }
  },

  openWorkspaceModal() {
    const modal = document.getElementById('workspace-modal');
    if (modal) {
      this.updateWorkspaceUI();
      this.renderGoogleSignInButton();
      modal.classList.add('active');
    }
  },

  closeWorkspaceModal() {
    const modal = document.getElementById('workspace-modal');
    if (modal) {
      modal.classList.remove('active');
    }
  },

  async resetUserWorkspace() {
    const confirmed = confirm(
      "Reset Workspace Progress?\n\nThis will clear your 100 Marks mock exam attempts, Mistakes Book records, and Question Bank coverage history.\n\nOther students' progress will NOT be affected. Are you sure you want to proceed?"
    );
    if (!confirmed) return;

    try {
      this.showToast("Resetting your personal workspace...", 'info');
      const res = await this.apiFetch('/api/user/reset', { method: 'POST' });
      const data = await res.json();
      if (data.success) {
        this.clearUserCache();
        await this.fetchQuestionBankCoverage();
        await this.fetchStats();
        await this.fetchBookmarks();
        await this.fetchMistakes();
        this.closeWorkspaceModal();
        this.showToast("Your workspace progress has been cleanly reset.", 'success');
      } else {
        this.showToast(data.error || "Failed to reset workspace", 'error');
      }
    } catch (err) {
      console.error("Error resetting workspace:", err);
      this.showToast("Network error resetting workspace", 'error');
    }
  },

  // =========================================================================
  // Lifecycle & Initialization
  // =========================================================================

  async init() {
    this.initTheme();
    this.initKeyboardShortcuts();
    window.addEventListener('online', () => this.flushSaveQueue());
    const ok = await this.initAuth();
    if (ok) {
      await this.bootstrapAuthenticatedApp();
    }
  },

  // Keyboard Shortcuts for Rapid Exam Navigation
  initKeyboardShortcuts() {
    window.addEventListener('keydown', (e) => {
      if (this.mockExam.active && this.activeTab === 'mock') {
        if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)) return;
        const key = e.key.toUpperCase();
        if (['A', '1'].includes(key)) {
          this.selectMockOption('A');
        } else if (['B', '2'].includes(key)) {
          this.selectMockOption('B');
        } else if (['C', '3'].includes(key)) {
          this.selectMockOption('C');
        } else if (['D', '4'].includes(key)) {
          this.selectMockOption('D');
        } else if (key === 'ENTER' || key === 'ARROWRIGHT') {
          this.saveAndNext();
        } else if (key === 'ARROWLEFT') {
          this.prevQuestion();
        }
      } else if (this.practiceState.active && this.activeTab === 'practice') {
        if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)) return;
        const key = e.key.toUpperCase();
        if (['A', '1'].includes(key)) {
          this.selectPracticeOption('A');
        } else if (['B', '2'].includes(key)) {
          this.selectPracticeOption('B');
        } else if (['C', '3'].includes(key)) {
          this.selectPracticeOption('C');
        } else if (['D', '4'].includes(key)) {
          this.selectPracticeOption('D');
        } else if (key === 'ENTER' || key === 'ARROWRIGHT') {
          this.nextPracticeQuestion();
        } else if (key === 'ARROWLEFT') {
          this.prevPracticeQuestion();
        }
      }
    });
  },

  // Theme Management (Default: Light luxury brand aesthetic)
  _resolveTheme(theme) {
    if (theme === 'system') {
      return (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) ? 'dark' : 'light';
    }
    return theme || 'light';
  },

  _syncThemeIcon(resolved) {
    const icon = document.getElementById('theme-icon');
    if (icon) {
      icon.innerHTML = resolved === 'dark'
        ? '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>'
        : '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/></svg>';
    }
  },

  initTheme() {
    const savedTheme = localStorage.getItem('spom_theme') || 'system';
    const resolved = this._resolveTheme(savedTheme);
    document.documentElement.setAttribute('data-theme', resolved);
    this._syncThemeIcon(resolved);
  },

  toggleTheme() {
    const current = document.documentElement.getAttribute('data-theme') || 'light';
    const next = current === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    localStorage.setItem('spom_theme', next);
    if (window.plFeatures && window.plFeatures.prefs) window.plFeatures.prefs.theme = next;
    this._syncThemeIcon(next);
    if (this.isAuthenticated) {
      this.apiFetch('/api/user/preferences', { method: 'POST', body: { theme: next } }).catch(() => {});
    }
    this.renderAuthGoogleButton();
    this.renderGoogleSignInButton();
  },

  // Switch Active Module: Set A vs Set B
  isTestActive() {
    const pqv = document.getElementById('practice-quiz-view');
    const practiceOpen = !!(this.activeTab === 'practice' && this.practiceState && this.practiceState.active && pqv && pqv.style.display === 'block' && this.practiceState.questions && this.practiceState.questions.length > 0);
    return Boolean((this.activeTab === 'mock' && this.mockExam && this.mockExam.active) || practiceOpen);
  },

  _lockedPaperName(lockedSet, currQ = null) {
    const raw = String((currQ && currQ.set_name) || lockedSet || '').trim().toUpperCase();
    const map = {
      A: 'Corporate & Economic Laws (SPOM Set A)',
      LAW_SPOM: 'Corporate & Economic Laws (SPOM Set A)',
      B: 'Strategic Cost & Performance Mgmt (SPOM Set B)',
      SCPM_SPOM: 'Strategic Cost & Performance Mgmt (SPOM Set B)',
      FR: 'Financial Reporting',
      AFM: 'Advanced Financial Management',
      AUDIT: 'Advanced Auditing & Ethics',
      DT: 'Direct Tax Laws & Intl Tax',
      IDT: 'Indirect Tax Laws',
      IBS: 'Integrated Business Solutions',
    };
    if (window.plSubjectCtx) {
      const s = window.plSubjectCtx.getSubjects().find(x => {
        const xc = String(x.code || '').toUpperCase();
        return xc === raw
          || (raw === 'A' && xc === 'LAW_SPOM')
          || (raw === 'B' && xc === 'SCPM_SPOM')
          || (x.legacy_set && String(x.legacy_set).toUpperCase() === raw)
          || (Number.isFinite(Number(lockedSet)) && Number(x.id) === Number(lockedSet));
      });
      if (s && s.name) return s.name;
    }
    return map[raw] || (currQ && currQ.set_name) || lockedSet || 'Practice';
  },

  toggleActiveExamStar() {
    const q = (this.mockExam && this.mockExam.active)
      ? this.mockExam.questions?.[this.mockExam.currentIndex]
      : this.practiceState?.questions?.[this.practiceState.currentIndex];
    if (q && q.id) {
      this.toggleBookmark(q.id).then(() => this.syncExamSetLock()).catch(() => {});
    }
  },

  reportActiveExamQuestion() {
    const q = (this.mockExam && this.mockExam.active)
      ? this.mockExam.questions?.[this.mockExam.currentIndex]
      : this.practiceState?.questions?.[this.practiceState.currentIndex];
    if (q && q.id && window.plFeatures?.openReportModal) {
      window.plFeatures.openReportModal(q.id);
    }
  },

  syncExamSetLock() {
    const active = this.isTestActive();
    const isMock = Boolean(this.mockExam && this.mockExam.active);
    const lockedSet = isMock
      ? (this.mockExam.set || this.currentSet)
      : (this.practiceState && this.practiceState.set) || this.currentSet;
    try {
      if (active) sessionStorage.setItem('pl_active_test_set', lockedSet);
      else sessionStorage.removeItem('pl_active_test_set');
    } catch (e) {}

    document.body.classList.toggle('exam-locked', active);

    let lockEl = document.getElementById('pl-locked-set-banner');
    if (active) {
      if (!lockEl) {
        lockEl = document.createElement('div');
        lockEl.id = 'pl-locked-set-banner';
        lockEl.className = 'exam-lock-bar';
        const navContainer = document.querySelector('#app-shell .navbar');
        if (navContainer) navContainer.appendChild(lockEl);
      }
      const qIdx = isMock ? (this.mockExam.currentIndex || 0) : (this.practiceState.currentIndex || 0);
      const qTot = isMock ? (this.mockExam.questions?.length || 0) : (this.practiceState.questions?.length || 0);
      const currQ = isMock ? this.mockExam.questions?.[qIdx] : this.practiceState.questions?.[qIdx];
      const isBm = Boolean(currQ && this.bookmarkedList?.some(b => b.id === currQ.id));
      const timerTxt = isMock ? (document.getElementById('mock-timer-display')?.textContent || '') : '';
      const paperTitle = (!isMock && this.practiceState?.scope === 'all')
        ? `All 8 Papers · ${this._lockedPaperName(lockedSet, currQ)}`
        : this._lockedPaperName(lockedSet, currQ);

      lockEl.style.display = 'flex';
      lockEl.innerHTML = `
        <div class="exam-lock-left">
          <button type="button" class="btn btn-ghost btn-sm" onclick="app.exitActiveTestFromLock()" aria-label="Exit test">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M19 12H5M12 19l-7-7 7-7"/></svg>
            <span>Exit</span>
          </button>
          <span class="exam-lock-paper" aria-label="Locked Paper">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>
            <span class="exam-lock-paper-name">${paperTitle}</span>
          </span>
        </div>
        <div class="exam-lock-right">
          <span class="badge badge-neutral" id="exam-lock-progress">Q ${qIdx + 1} / ${qTot}</span>
          ${isMock && timerTxt ? `<span class="badge badge-info" id="exam-lock-timer">${timerTxt}</span>` : ''}
          <button type="button" class="btn btn-ghost btn-sm" id="exam-lock-star-btn" aria-label="${isBm ? 'Remove star' : 'Star question'}" onclick="app.toggleActiveExamStar()">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="${isBm ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="2" aria-hidden="true"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>
          </button>
          <button type="button" class="btn btn-ghost btn-sm" id="exam-lock-menu-btn" aria-label="Question options" onclick="app.reportActiveExamQuestion()">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="12" cy="5" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="12" cy="19" r="2"/></svg>
          </button>
        </div>`;
    } else if (lockEl) {
      lockEl.style.display = 'none';
    }
  },

  exitActiveTestFromLock() {
    if (this.mockExam && this.mockExam.active) {
      if (!confirm('Leave this running mock exam? Your current responses will remain paused until submitted.')) return;
      this.mockExam.active = false;
      clearInterval(this.mockExam.timerInterval);
      this.syncExamSetLock();
      this.showTab('mocks');
    } else {
      this.exitPracticeSession();
    }
  },

  getChapterName(chapterCode, fallback = '') {
    const chObj = (this.chapters || []).find(ch => ch.code === chapterCode);
    return (chObj && chObj.name) || fallback || '';
  },

  subjectQueryParam() {
    const sid = window.plSubjectCtx ? window.plSubjectCtx.getSubjectId() : (this.currentSet === 'B' ? 2 : 1);
    return `subject_id=${encodeURIComponent(sid)}`;
  },

  async switchSubject(subjectIdOrCode, opts = {}) {
    const { showToastMessage = true, skipDashboardFetches = false, persist = true } = opts;
    if (this.isTestActive()) {
      this.showToast("Finish or exit this test to change subject", 'warning');
      if (window.plSubjectCtx) window.plSubjectCtx.renderSwitcher();
      return;
    }
    const subj = window.plSubjectCtx
      ? await window.plSubjectCtx.setSubject(subjectIdOrCode, { persist, silent: false })
      : { id: 1, name: `Set ${this.currentSet}`, legacy_set: this.currentSet };
    this.currentSet = window.plSubjectCtx ? window.plSubjectCtx.getLegacySet() : (this.currentSet || 'A');
    return this._applySubjectUIUpdate(subj, showToastMessage, skipDashboardFetches);
  },

  async switchSet(setName, showToastMessage = true, skipDashboardFetches = false) {
    if (this.isTestActive()) {
      this.showToast("Finish or exit this test to change set", 'warning');
      return;
    }
    const codeOrSet = String(setName || 'A').toUpperCase();
    const subj = window.plSubjectCtx && window.plSubjectCtx.getSubjects().length
      ? await window.plSubjectCtx.setSubject(codeOrSet, { persist: true, silent: false })
      : { id: codeOrSet === 'B' ? 2 : 1, name: codeOrSet === 'A' ? 'Corporate & Economic Laws (SPOM Set A)' : 'Strategic Cost & Performance Management (SPOM Set B)', legacy_set: codeOrSet };
    this.currentSet = codeOrSet;
    return this._applySubjectUIUpdate(subj, showToastMessage, skipDashboardFetches);
  },

  async _applySubjectUIUpdate(subj, showToastMessage = true, skipDashboardFetches = false) {
    const btnA = document.getElementById('set-a-btn');
    const btnB = document.getElementById('set-b-btn');
    if (btnA && btnB) {
      btnA.classList.toggle('active', this.currentSet === 'A');
      btnB.classList.toggle('active', this.currentSet === 'B');
    }

    const heroTitle = document.getElementById('hero-set-title');
    if (heroTitle) {
      heroTitle.textContent = subj?.name || (this.currentSet === 'A'
        ? "Corporate and Economic Laws"
        : "Strategic Cost & Performance Mgmt");
    }

    const weightageBadge = document.getElementById('stat-weightage-badge');
    if (weightageBadge) {
      weightageBadge.textContent = this.currentSet === 'A'
        ? "Part I: 70M | Part II: 30M"
        : (this.currentSet === 'B' ? "Part I: 50M | Part II: 50M" : "100 Marks · ICAI New Scheme");
    }

    const splitBadge = document.getElementById('section-split-badge');
    if (splitBadge) {
      splitBadge.textContent = this.currentSet === 'A'
        ? "Part I: 70 Marks | Part II: 30 Marks"
        : (this.currentSet === 'B' ? "Part I: 50 Marks | Part II: 50 Marks" : "CA Final Syllabus · Concept Traps & Scenarios");
    }

    if (showToastMessage) {
      this.showToast(`Switched to ${subj?.name || ('Set ' + this.currentSet)}`, 'info');
    }

    this.selectedChapters = [];
    this.chapters = [];
    if (this.coverageState) {
      const nextSid = window.plSubjectCtx ? window.plSubjectCtx.getSubjectId() : (subj?.id || 1);
      this.coverageState.data = this.getCache(`coverage_sid_${nextSid}`) || null;
      if (this.coverageState.data) {
        this.renderCoverageHub();
      } else {
        const setBadge = document.getElementById('coverage-set-badge');
        if (setBadge && subj?.name) setBadge.textContent = subj.name;
        const totalBankEl = document.getElementById('coverage-total-bank');
        if (totalBankEl) totalBankEl.textContent = 'Loading MCQs...';
      }
    }
    this._homeDirty = true;
    this._lastHomeSync = 0;

    if (!skipDashboardFetches) {
      await this.fetchChapters(this.currentSet);
      if (window.plFeatures) await window.plFeatures.loadDashboardSummary();
      this.fetchIntelligenceDashboard();
      this.fetchReadiness();
      this.renderHomeChapters();
      this.renderChapterSelectionGrid();
      this.updateChapterDropdowns();
      this.updateChapterDropdownForForm();
    }

    if (this.activeTab === 'handbook') {
      this.loadHandbookContent();
    } else if (this.activeTab === 'mistakes') {
      this.filterMistakes(this.currentMistakeFilter);
    } else if (this.activeTab === 'studio') {
      this.loadQBQuestions();
    } else if (this.activeTab === 'practice') {
      await this.fetchQuestionBankCoverage();
    } else if (this.activeTab === 'progress') {
      this.loadProgressTab(true);
    } else if (this.activeTab === 'plan') {
      this.loadPlanTab(true);
    } else if (this.activeTab === 'mocks') {
      this.loadMocksTab();
    }
  },

  // Tab View Routing
  showTab(tabName, opts = {}) {
    if (!opts || !opts.auto) this._userPickedTab = true;
    if (this.mockExam.active && tabName !== 'mock') {
      if (!confirm("Leave this running mock exam? Your current responses will remain paused until submitted.")) {
        return;
      }
      this.mockExam.active = false;
      clearInterval(this.mockExam.timerInterval);
      this.syncExamSetLock();
    } else if (this.practiceState?.active && tabName !== 'practice') {
      if (!confirm("Exit your active practice drill?")) {
        return;
      }
      this.practiceState.active = false;
      const pqv = document.getElementById('practice-quiz-view');
      const psv = document.getElementById('practice-selector-view');
      if (pqv) pqv.style.display = 'none';
      if (psv) psv.style.display = 'block';
      this.syncExamSetLock();
    }

    this.activeTab = tabName;
    document.body.classList.toggle('sr-workspace-active', tabName === 'study-room');
    if (tabName !== 'mock' && tabName !== 'practice') {
      if (this.mockExam) this.mockExam.active = false;
      if (this.practiceState) this.practiceState.active = false;
    }
    if (typeof this.syncExamSetLock === 'function') this.syncExamSetLock();
    document.body.classList.remove('modal-open');
    document.body.style.overflow = '';
    try { window.scrollTo({ top: 0, behavior: 'instant' }); } catch (e) {}

    // Update Top & Mobile Bottom Navigation Buttons (5 calm destinations)
    const activeParent = tabName === 'conceptual'
      ? 'practice'
      : (tabName === 'progress' || tabName === 'plan') ? 'mistakes' : tabName;
    const navItems = ['home', 'handbook', 'practice', 'conceptual', 'mocks', 'mistakes', 'progress', 'plan', 'study-room', 'studio'];
    navItems.forEach(item => {
      const btn = document.getElementById(`nav-${item}`);
      if (btn) btn.classList.toggle('active', item === activeParent || item === tabName);
      const bBtn = document.getElementById(`bottom-nav-${item}`);
      if (bBtn) bBtn.classList.toggle('active', item === activeParent || item === tabName);
    });

    // Toggle Pane Displays
    const allPanes = document.querySelectorAll('.tab-pane');
    allPanes.forEach(pane => pane.classList.remove('active'));

    const activePane = document.getElementById(`tab-${tabName}`);
    if (activePane) activePane.classList.add('active');

    // Tab-Specific Data Refresh (throttled to avoid sluggish duplicate bursts)
    if (tabName === 'home') {
      const now = Date.now();
      if (this._homeDirty || !this._lastHomeSync || (now - this._lastHomeSync > 15000)) {
        this._homeDirty = false;
        this._lastHomeSync = now;
        this.fetchStats();
        this.fetchIntelligenceDashboard();
        this.fetchReadiness();
        if (window.plFeatures) window.plFeatures.loadDashboardSummary();
      }
    } else if (tabName === 'handbook') {
      this.loadHandbookContent();
    } else if (tabName === 'mistakes') {
      this.filterMistakes(this.currentMistakeFilter);
    } else if (tabName === 'studio') {
      this.loadQBQuestions();
    } else if (tabName === 'practice') {
      this.fetchQuestionBankCoverage();
      this.renderChapterSelectionGrid();
    } else if (tabName === 'mocks') {
      this.loadMocksTab();
    } else if (tabName === 'progress') {
      this.loadProgressTab();
    } else if (tabName === 'plan') {
      this.loadPlanTab();
    } else if (tabName === 'conceptual') {
      this.loadConceptualTab();
    } else if (tabName === 'study-room') {
      this.loadStudyRoomTab();
    }
  },

  async loadConceptualTab() {
    const host = document.getElementById('conceptual-host');
    if (!host) return;
    host.innerHTML = '<div style="display:flex;flex-direction:column;gap:14px"><div class="skeleton" style="height:92px;border-radius:12px"></div><div class="skeleton" style="height:240px;border-radius:12px"></div></div>';
    try {
      const res = await this.apiFetch('/api/conceptual/summary');
      const d = await res.json();
      if (!d || !d.success || !d.data) throw new Error('Invalid response');
      const subj = window.plSubjectCtx ? window.plSubjectCtx.getSubject() : null;
      if (window.plReact && window.plReact.renderConceptual) {
        window.plReact.renderConceptual(host, d.data, subj);
      } else {
        host.innerHTML = '<div class="empty-state"><p>Conceptual view is still loading.</p><button type="button" class="btn btn-secondary btn-sm" onclick="app.loadConceptualTab()">Retry</button></div>';
      }
    } catch (e) {
      host.innerHTML = '<div class="empty-state"><p>Could not load Conceptual Framework bank. Retry?</p><button type="button" class="btn btn-primary btn-sm" onclick="app.loadConceptualTab()">Retry</button></div>';
    }
  },

  async loadStudyRoomTab() {
    const host = document.getElementById('study-room-host');
    if (!host) return;
    if (!(window.plStudyRoom && window.plStudyRoom.render)) {
      host.innerHTML = '<div style="padding:24px"><div class="skeleton" style="height:260px;border-radius:12px"></div></div>';
      await this._ensureStudyRoomLoaded();
    }
    if (window.plStudyRoom && window.plStudyRoom.render) {
      window.plStudyRoom.render(host);
    } else if (window.plReact && window.plReact.renderStudyRoom) {
      window.plReact.renderStudyRoom(host);
    } else {
      host.innerHTML = '<div class="empty-state"><p>Could not load Study Room.</p><button type="button" class="btn btn-secondary btn-sm" onclick="app.loadStudyRoomTab()">Retry</button></div>';
    }
  },

  async loadMocksTab() {
    const subj = window.plSubjectCtx ? window.plSubjectCtx.getSubject() : { id: 1, name: 'Active Subject' };
    const mt = document.getElementById('mocks-subject-title');
    if (mt) mt.textContent = `Mock exams · ${subj.name}`;
    const host = document.getElementById('mocks-dynamic-section');
    if (!host) return;
    host.innerHTML = '<div class="skeleton" style="height:100px"></div>';
    try {
      const res = await this.apiFetch(`/api/v1/dashboard?${this.subjectQueryParam()}`);
      const d = await res.json();
      const s = (d && d.data) || {};
      const recent = s.recent_attempts || [];
      const listHtml = recent.length
        ? `<div class="card"><div class="card-header"><strong>Recent Mock Exams</strong></div><div class="card-body">${recent.map(a => `
            <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;padding:8px 0;border-bottom:1px solid var(--ds-border)">
              <div>
                <strong>${a.mode === 'quick_blitz' ? 'Quick 25Q Blitz' : 'Timed Mock Exam'}</strong>
                <span class="badge ${a.passed ? 'badge-success' : 'badge-neutral'}">${a.score}/${a.max_marks} (${a.percentage}%)</span>
                <div style="font-size:12px;color:var(--ds-text-muted)">${String(a.attempted_at || '').slice(0, 10)}</div>
              </div>
              <button type="button" class="btn btn-secondary btn-sm" onclick="plFeatures.openMockAnalytics(${a.id})">Review</button>
            </div>`).join('')}</div></div>`
        : `<div class="empty-state" style="margin-top:16px"><p style="margin:0 0 10px">No mock exams completed yet for ${subj.name}.</p><button type="button" class="btn btn-secondary btn-sm" onclick="plFeatures.openMockPreTest(app.currentSet || 'A', 'quick_blitz')">Try a 25Q Blitz</button></div>`;
      host.innerHTML = listHtml;
    } catch (e) {
      host.innerHTML = '<div class="empty-state"><p>Could not load recent mocks.</p></div>';
    }
  },

  async loadProgressTab(force = false) {
    const body = document.getElementById('progress-pane-body');
    if (!body) return;
    const subj = window.plSubjectCtx ? window.plSubjectCtx.getSubject() : { id: 1, name: 'Active Subject' };
    const titleEl = document.getElementById('progress-subject-title');
    if (titleEl) titleEl.textContent = `Progress & Mastery · ${subj.name}`;
    const cacheKey = `progress_${subj.id}`;
    const cached = !force ? this.getCache(cacheKey) : null;
    if (cached) {
      if (window.plReact?.renderProgress) { window.plReact.renderProgress(body, cached, subj); return; }
    } else {
      body.innerHTML = '<div class="skeleton" style="height:140px"></div>';
    }
    try {
      const res = await this.apiFetch(`/api/v1/subjects/${subj.id}/chapters`);
      const d = await res.json();
      const rows = (d && d.data) || [];
      this.setCache(cacheKey, rows);
      if (window.plReact && window.plReact.renderProgress) {
        window.plReact.renderProgress(body, rows, subj);
        return;
      }
      if (!rows.length) {
        body.innerHTML = `<div class="empty-state"><p>No chapters published yet for ${subj.name}.</p><button type="button" class="btn btn-secondary" onclick="app.showTab('practice')">Go to Practice</button></div>`;
        return;
      }
      body.innerHTML = `<div class="table-card">${rows.map(c => {
        const total = Number(c.total_mcqs || 0);
        const att = Number(c.attempted_mcqs || 0);
        const mast = Number(c.mastered_mcqs || 0);
        const pct = total ? Math.round((mast / total) * 100) : 0;
        return `<div class="card"><div class="card-body" style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px">
          <div style="flex:1;min-width:220px">
            <strong>${c.name}</strong> <span class="badge badge-neutral">${c.weightage || 0}% weight</span>
            <div style="font-size:13px;color:var(--ds-text-muted);margin-top:4px">${mast} / ${total} mastered &middot; ${att} attempted</div>
            <div class="ui-progress" style="margin-top:8px"><div class="ui-progress__fill" style="width:${pct}%"></div></div>
          </div>
          <button type="button" class="btn btn-secondary btn-sm" onclick="app.showTab('practice'); app.startPracticeSession('mixed', 10, '${c.code}')">Drill 10 Qs</button>
        </div></div>`;
      }).join('')}</div>`;
    } catch (e) {
      body.innerHTML = `<div class="empty-state"><p>Could not load chapter progress.</p><button type="button" class="btn btn-primary" onclick="app.loadProgressTab()">Retry</button></div>`;
    }
  },

  async loadPlanTab(force = false) {
    const body = document.getElementById('plan-pane-body');
    if (!body) return;
    const subj = window.plSubjectCtx ? window.plSubjectCtx.getSubject() : { id: 1, name: 'Active Subject' };
    const titleEl = document.getElementById('plan-subject-title');
    if (titleEl) titleEl.textContent = `Study Plan · ${subj.name}`;
    const cacheKey = `plan_${subj.id}`;
    const cached = !force ? this.getCache(cacheKey) : null;
    if (cached && window.plReact?.renderPlan) {
      window.plReact.renderPlan(body, cached);
    } else {
      body.innerHTML = '<div class="skeleton" style="height:140px"></div>';
    }
    try {
      const res = await this.apiFetch(`/api/v1/today?${this.subjectQueryParam()}`);
      const d = await res.json();
      const tp = (d && d.data) || {};
      this.setCache(cacheKey, tp);
      if (window.plReact && window.plReact.renderPlan) {
        window.plReact.renderPlan(body, tp);
        return;
      }
      const blocks = tp.blocks || [];
      body.innerHTML = `
        <div class="pl-dash-grid">
          <div class="card"><div class="card-body"><h3>Daily Target</h3><p style="font-size:20px;font-weight:800;margin:4px 0">${tp.done_today || 0} / ${tp.daily_target || 20} Qs today</p><p style="font-size:13px;color:var(--ds-text-muted)">Due reviews: ${tp.due_now || 0} &middot; Unseen: ${tp.unseen || 0}</p></div></div>
          ${blocks.map(b => `<div class="card"><div class="card-body"><h3>${b.label}</h3><p>${b.count} items (~${b.est_minutes} min)</p></div></div>`).join('')}
        </div>`;
    } catch (e) {
      body.innerHTML = `<div class="empty-state"><p>Could not load study plan.</p><button type="button" class="btn btn-primary" onclick="app.loadPlanTab()">Retry</button></div>`;
    }
  },

  // =========================================================================
  // API Fetchers & Data Synchronization
  // =========================================================================

  async fetchStats() {
    const cached = this.getCache('stats');
    if (cached) {
      this.renderStatsData(cached);
    }
    try {
      const res = await this.apiFetch('/api/stats');
      const data = await res.json();
      if (data.success && data.data) {
        this.renderStatsData(data.data);
        this.setCache('stats', data.data);
        this.fetchReadiness();
      }
    } catch (err) {
      console.error("Error fetching stats:", err);
    }
  },

  renderStatsData(s) {
    const totalQEl = document.getElementById('stat-total-q');
    const passRateEl = document.getElementById('stat-pass-rate');
    const mistakesNav = document.getElementById('nav-mistakes-count');
    const bottomMistakes = document.getElementById('bottom-mistakes-badge');
    const recallsEl = document.getElementById('stat-offline-recalls');
    const highPriorityEl = document.getElementById('stat-high-priority-topics');

    if (totalQEl) totalQEl.textContent = s.total_mcqs || 0;
    if (passRateEl) passRateEl.textContent = `${s.pass_rate || 0}%`;
    const mCnt = Number(s.unmastered_mistakes || 0);
    if (mistakesNav) { mistakesNav.textContent = mCnt; mistakesNav.style.display = mCnt > 0 ? '' : 'none'; }
    if (bottomMistakes) { bottomMistakes.textContent = mCnt; bottomMistakes.style.display = mCnt > 0 ? '' : 'none'; }
    if (recallsEl) recallsEl.textContent = `${s.total_student_recalls || 148}+ Recalls`;
    if (highPriorityEl) highPriorityEl.textContent = `${s.high_priority_topics_count || 18} Topics`;
  },

  async fetchChapters(setName) {
    const reqSid = window.plSubjectCtx ? window.plSubjectCtx.getSubjectId() : (setName === 'B' ? 2 : 1);
    const cacheKey = `chapters_sid_${reqSid}`;
    const cached = this.getCache(cacheKey);
    if (cached) {
      this.chapters = cached;
    }
    try {
      const res = await this.apiFetch(`/api/chapters?subject_id=${encodeURIComponent(reqSid)}`);
      const data = await res.json();
      if (data.success) {
        this.setCache(cacheKey, data.data);
        const curSid = window.plSubjectCtx ? window.plSubjectCtx.getSubjectId() : reqSid;
        if (Number(curSid) === Number(reqSid)) {
          this.chapters = data.data;
        }
      }
    } catch (err) {
      console.error("Error fetching chapters:", err);
    }
  },

  async fetchBookmarks() {
    const cached = this.getCache('bookmarks');
    if (cached) {
      this.bookmarkedList = cached;
    }
    try {
      const res = await this.apiFetch('/api/bookmarks');
      const data = await res.json();
      if (data.success) {
        this.bookmarkedList = data.data;
        this.setCache('bookmarks', data.data);
      }
    } catch (err) {
      console.error("Error fetching bookmarks:", err);
    }
  },

  // =========================================================================
  // Dashboard & Study Priorities
  // =========================================================================

  async fetchIntelligenceDashboard() {
    try {
      const res = await this.apiFetch(`/api/intelligence/dashboard?${this.subjectQueryParam()}`);
      const data = await res.json();
      if (data.success) {
        // Syllabus Metadata Banner
        if (data.syllabus) {
          const titleEl = document.getElementById('syllabus-scheme-title');
          const notesEl = document.getElementById('syllabus-scheme-notes');
          if (titleEl) titleEl.textContent = `${data.syllabus.scheme_name} (${data.syllabus.applicable_attempt})`;
          if (notesEl) notesEl.textContent = data.syllabus.law_applicable_notes;
        }

        // Render "What Should I Study Today?" recommendations
        const recs = data.study_today.recommended_topics || [];
        const weakChaps = data.study_today.weak_chapters || [];
        const container = document.getElementById('study-today-items-container');

        if (!container) return;

        if (recs.length === 0 && weakChaps.length === 0) {
          container.innerHTML = `
            <div style="background: var(--bg-surface); padding: 1.5rem; border-radius: var(--radius-md); text-align: center; color: var(--text-muted); font-size: 0.9rem; border: 1px solid var(--border-subtle);">
              All high-priority topics for Set ${this.currentSet} have been marked revised. Take a 100M Mock test to evaluate overall exam readiness.
            </div>
          `;
          return;
        }

        let html = '';

        // Weak chapters notification if user has errors logged
        if (weakChaps.length > 0) {
          html += `
            <div style="background: var(--danger-bg); border: 1px solid rgba(158, 67, 67, 0.2); border-radius: var(--radius-md); padding: 0.85rem 1.25rem; margin-bottom: 0.85rem; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 0.5rem;">
              <span style="font-size: 0.86rem; color: var(--ds-danger);">
                <strong>Weak Chapters Target:</strong> ${weakChaps.map(c => `${c.chapter_code} (${c.mistake_count} errors)`).join(', ')}.
              </span>
              <button class="btn btn-secondary btn-sm" onclick="app.startPracticeSession('weak_area')">Drill Mistakes →</button>
            </div>
          `;
        }

        // High Priority Recommended Topics
        recs.forEach(t => {
          html += `
            <div class="study-today-item">
              <div>
                <div style="display: flex; align-items: center; gap: 0.5rem; margin-bottom: 0.25rem; flex-wrap: wrap;">
                  <span class="badge-priority very-high">Priority ${t.priority_score}/100</span>
                  <span class="badge primary">${t.chapter_code}</span>
                  <strong style="font-size: 0.92rem; color: var(--text-main);">${t.name}</strong>
                </div>
                <div style="font-size: 0.8rem; color: var(--text-muted);">
                  ${t.subtopic ? `<span>${t.subtopic} · </span>` : ''}
                  <span>Recalls: <strong>${t.student_reports_count}</strong></span> · 
                  <span>Faculty Recs: <strong>${t.faculty_recs_count}</strong></span>
                </div>
              </div>
              <button class="btn btn-primary btn-sm" onclick="app.startPracticeOnTopic('${t.chapter_code}')">
                Practice →
              </button>
            </div>
          `;
        });

        container.innerHTML = html;
      }
    } catch (err) {
      console.error("Error fetching intelligence dashboard:", err);
    }
  },

  renderHomeChapters() {
    const container = document.getElementById('chapters-weightage-container');
    if (!container) return;

    if (!this.chapters || this.chapters.length === 0) {
      container.innerHTML = `<div style="padding: 2rem; text-align: center; color: var(--text-muted); grid-column: 1 / -1;">Loading official chapter blueprints...</div>`;
      return;
    }

    container.innerHTML = this.chapters.map(ch => {
      const tip = (ch.youtube_review_tips || '').replace(/🔥|⚡|⚠️|💡/g, '').trim();
      return `
        <div style="background: var(--bg-surface); padding: 1.25rem 1.5rem; border-radius: var(--radius-md); border: 1px solid var(--border-subtle); display: flex; flex-direction: column; justify-content: space-between;">
          <div>
            <div style="display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 0.35rem;">
              <h4 style="font-size: 1rem; font-weight: 600; color: var(--text-main);">${ch.name}</h4>
              <span class="badge" style="font-weight: 600; margin-left: 0.5rem;">${ch.weightage}</span>
            </div>
            <div style="font-size: 0.75rem; text-transform: uppercase; letter-spacing: 0.04em; color: var(--text-dim); margin-bottom: 0.6rem;">${ch.section_group}</div>
            <p style="font-size: 0.88rem; color: var(--text-muted); line-height: 1.6; margin-bottom: 0.75rem;">${ch.description || ''}</p>
          </div>
          ${tip ? `
            <div style="background: var(--bg-elevated); padding: 0.65rem 0.85rem; border-radius: var(--radius-sm); font-size: 0.82rem; color: var(--text-muted); border-left: 2px solid var(--accent-gold); margin-top: 0.5rem;">
              <span>Key Focus: ${tip}</span>
            </div>
          ` : ''}
        </div>
      `;
    }).join('');
  },

  updateChapterDropdowns() {
    const handbookSelect = document.getElementById('handbook-chapter-select');

    if (handbookSelect) {
      const optionsHtml = this.chapters.map(ch => `
        <option value="${ch.code}">[${ch.weightage}] ${ch.name}</option>
      `).join('');
      handbookSelect.innerHTML = optionsHtml;
      if (!this.currentHandbookChapter && this.chapters.length > 0) {
        this.currentHandbookChapter = this.chapters[0].code;
      }
    }
  },

  updateChapterDropdownForForm() {
    const formSelect = document.getElementById('new-mcq-chapter');
    if (formSelect) {
      formSelect.innerHTML = this.chapters.map(ch => `
        <option value="${ch.code}">${ch.code} - ${ch.name}</option>
      `).join('');
    }
  },

  // =========================================================================
  // Intelligent Exam Readiness Index & Passing Predictor
  // =========================================================================

  async fetchReadiness() {
    try {
      const res = await this.apiFetch(`/api/readiness?${this.subjectQueryParam()}`);
      const data = await res.json();
      if (!data.success || !data.data) return;

      const r = data.data;
      const scoreEl = document.getElementById('readiness-score-value');
      const probEl = document.getElementById('readiness-prob-val');
      const badgeEl = document.getElementById('readiness-badge');
      const seenEl = document.getElementById('readiness-seen-count');
      const masteredEl = document.getElementById('readiness-mastered-count');
      const accEl = document.getElementById('readiness-accuracy-rate');
      const mistakesEl = document.getElementById('readiness-active-mistakes');
      const diagEl = document.getElementById('readiness-diagnosis-text');

      if (scoreEl) scoreEl.textContent = Math.round(r.readiness_score || 0);
      if (probEl) probEl.textContent = `${r.passing_probability || 0}%`;
      if (badgeEl) {
        badgeEl.textContent = r.status || 'Diagnostic Active';
        badgeEl.className = `badge ${r.badge_class || 'primary'}`;
        badgeEl.style.cssText = '';
      }

      if (seenEl) seenEl.textContent = `${r.attempted_mcqs || 0} / ${r.total_mcqs || 0}`;
      if (masteredEl) masteredEl.textContent = `${r.mastered_flashcards || 0} Cards`;
      if (accEl) accEl.textContent = `${r.accuracy_pct || 0}%`;
      if (mistakesEl) mistakesEl.textContent = r.unmastered_mistakes || 0;

      if (diagEl) diagEl.textContent = r.recommendation || 'Keep practicing to increase your exam readiness score.';
    } catch (err) {
      console.error("Error fetching readiness:", err);
    }
  },

  // Live Statutory Limits, Penalties & Formulas Search
  liveSearchTimer: null,
  onLiveLimitsSearch(query, context = 'dashboard') {
    clearTimeout(this.liveSearchTimer);
    const q = (query || '').trim();
    if (!q) {
      if (context === 'dashboard') {
        const box = document.getElementById('dashboard-limits-results');
        if (box) box.style.display = 'none';
      } else {
        this.loadHandbookContent();
      }
      return;
    }

    this.liveSearchTimer = setTimeout(async () => {
      try {
        const res = await this.apiFetch(`/api/handbook/search?${this.subjectQueryParam()}&q=${encodeURIComponent(q)}`);
        const data = await res.json();
        const results = (data.success && data.data) ? data.data : [];

        if (context === 'dashboard') {
          const box = document.getElementById('dashboard-limits-results');
          if (!box) return;
          box.style.display = 'block';

          if (results.length === 0) {
            box.innerHTML = `<div style="padding: 1rem; text-align: center; color: var(--text-muted); font-size: 0.88rem; background: var(--bg-surface); border-radius: var(--radius-sm); border: 1px dashed var(--border-subtle);">No matching statutory limits, penalties, or formulas found for "${q}".</div>`;
            return;
          }

          box.innerHTML = `
            <div style="font-size: 0.8rem; color: var(--text-dim); margin-bottom: 0.5rem; text-transform: uppercase; letter-spacing: 0.05em;">Found ${results.length} Matching Statutory References:</div>
            <div style="display: grid; gap: 0.65rem; max-height: 380px; overflow-y: auto;">
              ${results.map(r => `
                <div style="background: var(--bg-surface); padding: 0.85rem 1rem; border-radius: var(--radius-sm); border: 1px solid var(--border-subtle); display: flex; justify-content: space-between; align-items: flex-start; gap: 1rem;">
                  <div>
                    <div style="display: flex; gap: 0.5rem; align-items: center; margin-bottom: 0.25rem;">
                      <span class="badge primary" style="font-size: 0.72rem;">${r.chapter_code}</span>
                      <strong style="font-size: 0.92rem; color: var(--text-main); font-family: var(--font-serif);">${r.title}</strong>
                    </div>
                    <div style="font-size: 0.84rem; color: var(--text-muted); line-height: 1.5;">${r.detail}</div>
                  </div>
                  <div style="text-align: right; min-width: 130px;">
                    <span class="badge" style="font-weight: 700; color: var(--ds-primary); background: var(--primary-light); font-size: 0.82rem; font-family: var(--font-mono);">${r.highlight}</span>
                    <div style="font-size: 0.72rem; color: var(--text-dim); margin-top: 0.25rem; text-transform: capitalize;">${r.type.replace('_', ' ')}</div>
                  </div>
                </div>
              `).join('')}
            </div>
          `;
        } else {
          // Handbook view
          const container = document.getElementById('handbook-content-renderer');
          if (!container) return;
          if (results.length === 0) {
            container.innerHTML = `<div class="card" style="text-align: center; color: var(--text-muted); padding: 3rem;">No matching limits or formulas found for "${q}". Try another keyword or clear the search.</div>`;
            return;
          }

          container.innerHTML = `
            <div style="margin-bottom: 1rem; display: flex; justify-content: space-between; align-items: center;">
              <h3 class="card-title" style="font-size: 1.05rem;">Search Results for "${q}" (${results.length} found)</h3>
              <button class="btn btn-secondary btn-sm" onclick="document.getElementById('handbook-search-input').value = ''; app.loadHandbookContent();">Clear Search</button>
            </div>
            <div style="display: grid; gap: 0.75rem;">
              ${results.map(r => `
                <div class="card" style="padding: 1rem 1.25rem; border-left: 3px solid var(--accent-gold);">
                  <div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 1rem; margin-bottom: 0.4rem;">
                    <div style="display: flex; gap: 0.5rem; align-items: center;">
                      <span class="badge primary">${r.chapter_code}</span>
                      <h4 style="margin: 0; font-size: 0.98rem; font-family: var(--font-serif);">${r.title}</h4>
                    </div>
                    <span class="badge" style="font-family: var(--font-mono); font-weight: 700; color: var(--ds-primary); background: var(--primary-light);">${r.highlight}</span>
                  </div>
                  <p style="margin: 0; font-size: 0.88rem; color: var(--text-muted); line-height: 1.6;">${r.detail}</p>
                </div>
              `).join('')}
            </div>
          `;
        }
      } catch (err) {
        console.error("Error searching limits:", err);
      }
    }, 250);
  },

  // =========================================================================
  // Quick Revision Handbook & Integrated Priority Intelligence
  // =========================================================================

  switchHandbookCategory(category) {
    // Normalize aliases
    if (category === 'formulas_limits') category = 'limits';
    if (category === 'confused_concepts') category = 'confused';
    if (category === 'exam_traps') category = 'traps';
    if (category === 'intelligence_topics') category = 'intelligence';

    this.currentHandbookCategory = category;

    ['summary', 'limits', 'flashcards', 'confused', 'traps', 'intelligence'].forEach(cat => {
      const btn = document.getElementById(`hb-tab-${cat}`);
      if (btn) btn.classList.toggle('active', cat === category);
    });

    const chapterSelectBox = document.getElementById('handbook-chapter-select')?.parentElement;
    if (chapterSelectBox) {
      chapterSelectBox.style.display = (category === 'intelligence') ? 'none' : 'flex';
    }

    this.loadHandbookContent();
  },

  async loadHandbookContent() {
    if (this.currentHandbookCategory === 'intelligence') {
      await this.renderHandbookIntelligenceTopics();
      return;
    }

    const chapterSelect = document.getElementById('handbook-chapter-select');
    const chapterCode = (chapterSelect && chapterSelect.value) || this.currentHandbookChapter || (this.chapters[0] ? this.chapters[0].code : 'A_DIR');

    if (this.currentHandbookCategory === 'flashcards') {
      await this.loadFlashcards(chapterCode);
      return;
    }

    const container = document.getElementById('handbook-content-renderer');
    if (!container) return;

    try {
      const res = await this.apiFetch(`/api/handbook?${this.subjectQueryParam()}&chapter=${encodeURIComponent(chapterCode)}`);
      const data = await res.json();

      const item = Array.isArray(data?.data) ? data.data[0] : data?.data;
      const c = item?.content || ((item && (item.cheat_sheet || item.core_provisions || item.revision_notes)) ? item : null);
      if (!data.success || !c) {
        container.innerHTML = `<div class="card" style="text-align: center; color: var(--text-muted); padding: 3rem;">No handbook notes available for this chapter yet.</div>`;
        return;
      }

      let renderedHtml = '';

      if (this.currentHandbookCategory === 'summary') {
        if (c.cheat_sheet) {
          renderedHtml += `
            <div class="card" style="margin-bottom: 1.5rem;">
              <h3 class="card-title" style="margin-bottom: 0.75rem;">Fast-Track Revision Blueprint</h3>
              <p style="font-size: 0.95rem; line-height: 1.7; color: var(--text-main);">${c.cheat_sheet}</p>
            </div>
          `;
        }
        if (c.core_provisions) {
          renderedHtml += `
            <div class="card">
              <h3 class="card-title" style="margin-bottom: 1rem;">Core Statutory / Standard Provisions</h3>
              <div style="display: grid; gap: 0.85rem;">
                ${c.core_provisions.map(p => `
                  <div style="padding: 0.85rem 1rem; background: var(--bg-elevated); border-radius: var(--radius-sm); border-left: 3px solid var(--accent-gold);">
                    <div style="font-weight: 600; font-size: 0.92rem; color: var(--text-main); margin-bottom: 0.25rem;">${p.title}</div>
                    <div style="font-size: 0.86rem; color: var(--text-muted); line-height: 1.6;">${p.provision}</div>
                  </div>
                `).join('')}
              </div>
            </div>
          `;
        }
      } else if (this.currentHandbookCategory === 'limits') {
        if (c.limits_table) {
          renderedHtml += `
            <table class="handbook-table">
              <thead>
                <tr>
                  <th>Statutory Subject / Standard Requirement</th>
                  <th>Legal Limit / Threshold / Ratio</th>
                  <th>Mandatory Benchmark</th>
                </tr>
              </thead>
              <tbody>
                ${c.limits_table.map(row => `
                  <tr>
                    <td><strong>${row.item}</strong></td>
                    <td style="color: var(--accent-gold); font-weight: 600;">${row.limit}</td>
                    <td>${row.context}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          `;
        } else if (c.formulas) {
          renderedHtml += `
            <div class="grid-2">
              ${c.formulas.map(f => `
                <div style="background: var(--bg-surface); padding: 1.25rem; border-radius: var(--radius-md); border: 1px solid var(--border-subtle);">
                  <h4 style="color: var(--accent-gold); margin-bottom: 0.35rem; font-size: 0.95rem;">${f.name}</h4>
                  <p style="font-size: 0.88rem; font-family: var(--font-mono); background: var(--bg-elevated); padding: 0.6rem; border-radius: 4px; color: var(--text-main);">
                    ${f.formula}
                  </p>
                </div>
              `).join('')}
            </div>
          `;
        }
      } else if (this.currentHandbookCategory === 'confused') {
        if (c.comparisons) {
          renderedHtml += `
            <table class="handbook-table">
              <thead>
                <tr>
                  <th>Concept A</th>
                  <th>Concept B</th>
                  <th>Crucial Legal / Costing Distinction</th>
                </tr>
              </thead>
              <tbody>
                ${c.comparisons.map(row => `
                  <tr>
                    <td style="font-weight: 600;">${row.concept_a}</td>
                    <td style="font-weight: 600;">${row.concept_b}</td>
                    <td>${row.difference}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          `;
        } else if (c.building_blocks) {
          renderedHtml += `
            <div class="grid-3">
              ${c.building_blocks.map(b => `
                <div class="card">
                  <h4 style="margin-bottom: 0.4rem; font-size: 0.95rem;">${b.block}</h4>
                  <p style="font-size: 0.85rem; line-height: 1.6; color: var(--text-muted);">${b.components}</p>
                </div>
              `).join('')}
            </div>
          `;
        }
      } else if (this.currentHandbookCategory === 'traps') {
        if (c.traps) {
          renderedHtml += c.traps.map(trap => `
            <div class="exam-trap-box" style="margin-bottom: 0.85rem; font-size: 0.9rem;">
              <span>${trap.replace(/⚠️/g, '').trim()}</span>
            </div>
          `).join('');
        }
      }

      container.innerHTML = renderedHtml || `<div class="card" style="text-align: center; color: var(--text-muted); padding: 2rem;">No data entries found for this category.</div>`;
    } catch (err) {
      console.error("Error loading handbook content:", err);
      container.innerHTML = `<div class="card" style="text-align: center; color: var(--ds-danger); padding: 2rem;">Failed to load handbook content.</div>`;
    }
  },

  // Interactive 3D Flashcards Deck Logic
  currentFlashcards: [],
  currentFlashcardIndex: 0,

  async loadFlashcards(chapterCode) {
    const container = document.getElementById('handbook-content-renderer');
    if (!container) return;

    container.innerHTML = `<div style="text-align: center; padding: 3rem; color: var(--text-muted);">Loading interactive flashcards...</div>`;

    try {
      const res = await this.apiFetch(`/api/flashcards?${this.subjectQueryParam()}&chapter=${chapterCode || ''}`);
      const data = await res.json();

      if (!data.success || !data.data || data.data.length === 0) {
        container.innerHTML = `
          <div class="card" style="text-align: center; padding: 3rem;">
            <div style="font-size: 2.2rem; margin-bottom: 0.5rem;">🃏</div>
            <h3 class="card-title">Flashcard Deck in Preparation</h3>
            <p class="card-desc">No active flashcards for chapter ${chapterCode || ''}. Try selecting another chapter from the dropdown above!</p>
          </div>
        `;
        return;
      }

      this.currentFlashcards = data.data;
      this.currentFlashcardIndex = 0;
      this.renderFlashcardViewer();
    } catch (err) {
      console.error("Error loading flashcards:", err);
      container.innerHTML = `<div class="card" style="text-align: center; color: var(--ds-danger); padding: 2rem;">Error loading flashcards. Please try again.</div>`;
    }
  },

  renderFlashcardViewer() {
    const container = document.getElementById('handbook-content-renderer');
    if (!container || this.currentFlashcards.length === 0) return;

    const cards = this.currentFlashcards;
    const idx = this.currentFlashcardIndex;
    const card = cards[idx];

    const masteredCount = cards.filter(c => c.status === 'mastered').length;
    const learningCount = cards.filter(c => c.status === 'learning').length;
    const progressPercent = Math.round(((idx + 1) / cards.length) * 100);

    const statusBadge = card.status === 'mastered' 
      ? '<span class="badge" style="background: rgba(46,125,50,0.12); color: #2e7d32; border: 1px solid rgba(46,125,50,0.3);">✓ Mastered</span>'
      : (card.status === 'learning' 
          ? '<span class="badge" style="background: rgba(198,125,10,0.12); color: #c67d0a; border: 1px solid rgba(198,125,10,0.3);">⚡ In Review</span>'
          : '<span class="badge" style="color: var(--text-muted);">Unseen</span>');

    container.innerHTML = `
      <div class="flashcards-deck-wrapper">
        <!-- Deck Header & Stats -->
        <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 0.75rem; margin-bottom: 1.25rem;">
          <div style="display: flex; align-items: center; gap: 0.75rem;">
            <span style="font-family: var(--font-serif); font-weight: 700; font-size: 1.05rem;">Study Desk Flashcard Deck</span>
            ${statusBadge}
          </div>
          <div style="font-size: 0.85rem; color: var(--text-muted); display: flex; gap: 1rem; align-items: center;">
            <span>Card <strong>${idx + 1}</strong> of <strong>${cards.length}</strong></span>
            <span>•</span>
            <span style="color: #2e7d32;"><strong>${masteredCount}</strong> Mastered</span>
            <span>•</span>
            <span style="color: #c67d0a;"><strong>${learningCount}</strong> Reviewing</span>
          </div>
        </div>

        <!-- Linear Progress Bar -->
        <div style="background: var(--bg-elevated); height: 6px; border-radius: 3px; overflow: hidden; margin-bottom: 1.5rem; border: 1px solid var(--border-subtle);">
          <div style="background: var(--ds-primary); height: 100%; width: ${progressPercent}%; transition: width 0.3s ease;"></div>
        </div>

        <!-- 3D Interactive Flashcard Scene -->
        <div class="flashcard-scene" onclick="app.toggleFlashcardFlip(event)">
          <div class="flashcard-card" id="active-flashcard">
            <!-- Front Face: Question / Statutory Trigger -->
            <div class="flashcard-face flashcard-front">
              <div class="flashcard-face-header">
                <span class="flashcard-tag">PROVISION / SCENARIO TRIGGER</span>
                <span class="flashcard-hint">Click card to reveal answer ⟲</span>
              </div>
              <div class="flashcard-content">
                <p class="flashcard-text">${this.formatMCQText(card.front)}</p>
              </div>
              <div class="flashcard-footer-tip">
                <span>Tap or Click anywhere on the card to flip</span>
              </div>
            </div>

            <!-- Back Face: Statutory Provision / Formula / Benchmark -->
            <div class="flashcard-face flashcard-back">
              <div class="flashcard-face-header">
                <span class="flashcard-tag" style="color: var(--accent-gold);">MANDATORY BENCHMARK & RULE</span>
                <span class="flashcard-hint">Answer Revealed</span>
              </div>
              <div class="flashcard-content">
                <p class="flashcard-text" style="font-weight: 500;">${this.formatMCQText(card.back)}</p>
              </div>
              <div class="flashcard-footer-tip">
                <span>Assess your recall confidence below</span>
              </div>
            </div>
          </div>
        </div>

        <!-- Action Bar: Flip & Spaced Repetition Buttons -->
        <div class="flashcard-actions-bar" style="margin-top: 1.5rem; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 0.75rem;">
          <div style="display: flex; gap: 0.5rem;">
            <button class="btn btn-secondary btn-sm" onclick="app.prevFlashcard()" ${idx === 0 ? 'disabled' : ''}>← Previous</button>
            <button class="btn btn-secondary btn-sm" onclick="app.toggleFlashcardFlip(event)">Flip Card ⟲</button>
            <button class="btn btn-secondary btn-sm" onclick="app.nextFlashcard()" ${idx === cards.length - 1 ? 'disabled' : ''}>Next →</button>
          </div>

          <div style="display: flex; gap: 0.5rem; align-items: center;">
            <span style="font-size: 0.82rem; color: var(--text-dim); margin-right: 0.25rem;">Rate Recall:</span>
            <button class="btn btn-sm" style="background: rgba(198,125,10,0.12); color: #c67d0a; border: 1px solid rgba(198,125,10,0.4);" onclick="app.markFlashcardProgress('${card.card_key}', 'learning')">
              ⚡ Need Practice
            </button>
            <button class="btn btn-sm" style="background: rgba(46,125,50,0.15); color: #2e7d32; border: 1px solid rgba(46,125,50,0.4);" onclick="app.markFlashcardProgress('${card.card_key}', 'mastered')">
              ✓ Mastered!
            </button>
          </div>
        </div>
      </div>
    `;
  },

  toggleFlashcardFlip(event) {
    if (event && event.target && event.target.closest('.flashcard-actions-bar')) return;
    const card = document.getElementById('active-flashcard');
    if (card) {
      card.classList.toggle('flipped');
    }
  },

  prevFlashcard() {
    if (this.currentFlashcardIndex > 0) {
      this.currentFlashcardIndex--;
      this.renderFlashcardViewer();
    }
  },

  nextFlashcard() {
    if (this.currentFlashcardIndex < this.currentFlashcards.length - 1) {
      this.currentFlashcardIndex++;
      this.renderFlashcardViewer();
    }
  },

  async markFlashcardProgress(cardKey, status) {
    try {
      const res = await this.apiFetch('/api/flashcards/progress', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ card_key: cardKey, status: status })
      });
      const data = await res.json();
      if (data.success) {
        const card = this.currentFlashcards.find(c => c.card_key === cardKey);
        if (card) card.status = status;
        this.showToast(status === 'mastered' ? "Card marked as Mastered! 🎉" : "Card queued for review.", 'info');
        
        if (this.currentFlashcardIndex < this.currentFlashcards.length - 1) {
          setTimeout(() => {
            this.nextFlashcard();
          }, 300);
        } else {
          this.renderFlashcardViewer();
        }
      }
    } catch (err) {
      console.error("Error updating flashcard:", err);
    }
  },

  // Printable Revision Sheet
  async printHandbookSheet() {
    const chapterSelect = document.getElementById('handbook-chapter-select');
    const chapterCode = chapterSelect ? chapterSelect.value : (this.currentHandbookChapter || 'A_DIR');

    try {
      const res = await this.apiFetch(`/api/handbook?${this.subjectQueryParam()}&chapter=${chapterCode}`);
      const data = await res.json();
      if (!data.success || !data.data) {
        this.showToast("No notes available to print for this chapter.", 'error');
        return;
      }

      const c = data.data.content;
      const chName = (this.chapters.find(ch => ch.code === chapterCode) || {}).name || chapterCode;

      let printContent = `
        <div class="print-handbook-container">
          <div style="border-bottom: 2px solid #24211D; padding-bottom: 0.75rem; margin-bottom: 1.5rem;">
            <div style="font-size: 0.85rem; letter-spacing: 0.08em; text-transform: uppercase; color: #555;">CA Final SPOM · Set ${this.currentSet} · Quick Revision Sheet</div>
            <h1 style="font-size: 1.6rem; margin: 0.35rem 0; font-family: 'Lora', Georgia, serif;">${chapterCode}: ${chName}</h1>
            <div style="font-size: 0.85rem; color: #666;">Generated from CA SPOM Testing & Revision Portal • Zero Negative Marking • 50% Cutoff</div>
          </div>

          ${c.cheat_sheet ? `
            <div style="margin-bottom: 1.5rem;">
              <h3 style="font-size: 1.1rem; border-bottom: 1px solid #ccc; padding-bottom: 0.3rem;">Fast-Track Revision Blueprint</h3>
              <p style="font-size: 0.95rem; line-height: 1.6;">${c.cheat_sheet}</p>
            </div>
          ` : ''}

          ${c.limits_table ? `
            <div style="margin-bottom: 1.5rem;">
              <h3 style="font-size: 1.1rem; border-bottom: 1px solid #ccc; padding-bottom: 0.3rem;">Statutory Limits, Thresholds & Mandatory Benchmarks</h3>
              <table style="width: 100%; border-collapse: collapse; font-size: 0.9rem; margin-top: 0.5rem;">
                <thead>
                  <tr style="background: #f0ede6; text-align: left;">
                    <th style="padding: 6px 8px; border: 1px solid #ccc;">Statutory Item / Subject</th>
                    <th style="padding: 6px 8px; border: 1px solid #ccc;">Limit / Threshold</th>
                    <th style="padding: 6px 8px; border: 1px solid #ccc;">Context & Condition</th>
                  </tr>
                </thead>
                <tbody>
                  ${c.limits_table.map(r => `
                    <tr>
                      <td style="padding: 6px 8px; border: 1px solid #ccc; font-weight: 600;">${r.item}</td>
                      <td style="padding: 6px 8px; border: 1px solid #ccc; font-weight: bold; color: #8B5E3C;">${r.limit}</td>
                      <td style="padding: 6px 8px; border: 1px solid #ccc;">${r.context}</td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          ` : ''}

          ${c.formulas ? `
            <div style="margin-bottom: 1.5rem;">
              <h3 style="font-size: 1.1rem; border-bottom: 1px solid #ccc; padding-bottom: 0.3rem;">Key Costing Formulas & Standard Models</h3>
              <div style="margin-top: 0.5rem;">
                ${c.formulas.map(f => `
                  <div style="margin-bottom: 0.75rem; padding: 6px 10px; border-left: 3px solid #24211D; background: #fbf9f5;">
                    <div style="font-weight: bold;">${f.name}</div>
                    <div style="font-family: monospace; font-size: 0.9rem; margin-top: 2px;">${f.formula}</div>
                  </div>
                `).join('')}
              </div>
            </div>
          ` : ''}

          ${c.core_provisions ? `
            <div style="margin-bottom: 1.5rem;">
              <h3 style="font-size: 1.1rem; border-bottom: 1px solid #ccc; padding-bottom: 0.3rem;">Core Statutory Provisions</h3>
              <div style="margin-top: 0.5rem;">
                ${c.core_provisions.map(p => `
                  <div style="margin-bottom: 0.75rem;">
                    <div style="font-weight: 600;">${p.title}</div>
                    <div style="font-size: 0.9rem; line-height: 1.5; color: #333;">${p.provision}</div>
                  </div>
                `).join('')}
              </div>
            </div>
          ` : ''}

          ${c.traps ? `
            <div style="margin-bottom: 1.5rem;">
              <h3 style="font-size: 1.1rem; border-bottom: 1px solid #ccc; padding-bottom: 0.3rem;">High-Yield Exam Traps & Tricky Exceptions</h3>
              <ul style="margin-top: 0.5rem; font-size: 0.9rem; line-height: 1.6;">
                ${c.traps.map(t => `<li>${t.replace(/⚠️/g, '').trim()}</li>`).join('')}
              </ul>
            </div>
          ` : ''}
        </div>
      `;

      const printWin = window.open('', '_blank');
      if (printWin) {
        printWin.document.write(`
          <!DOCTYPE html>
          <html>
          <head>
            <meta charset="utf-8">
            <title>Revision Sheet - ${chapterCode}</title>
            <style>
              body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Georgia, serif; line-height: 1.5; color: #24211D; padding: 25px; margin: 0; background: #fff; }
              @media print { body { padding: 0; } }
            </style>
          </head>
          <body>
            ${printContent}
            <script>window.onload = function() { window.print(); }<\/script>
          </body>
          </html>
        `);
        printWin.document.close();
      } else {
        window.print();
      }
    } catch (err) {
      console.error("Error printing handbook sheet:", err);
      this.showToast("Could not generate printable notes.", 'error');
    }
  },

  async renderHandbookIntelligenceTopics() {
    const container = document.getElementById('handbook-content-renderer');
    if (!container) return;

    try {
      const res = await this.apiFetch(`/api/intelligence/topics?${this.subjectQueryParam()}`);
      const data = await res.json();

      if (!data.success || data.data.length === 0) {
        container.innerHTML = `<div class="card" style="text-align: center; color: var(--text-muted); padding: 3rem;">No priority records found.</div>`;
        return;
      }

      container.innerHTML = data.data.map(t => {
        let pClass = 'low';
        if (t.priority_score >= 85) pClass = 'very-high';
        else if (t.priority_score >= 70) pClass = 'high';
        else if (t.priority_score >= 50) pClass = 'medium';

        return `
          <div class="card" style="margin-bottom: 1.25rem;">
            <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 0.5rem; flex-wrap: wrap; gap: 0.5rem;">
              <div style="display: flex; align-items: center; gap: 0.5rem;">
                <span class="badge-priority ${pClass}">Score ${t.priority_score}/100</span>
                <span class="badge primary">${t.chapter_code}</span>
                <strong style="font-size: 1.05rem; color: var(--text-main);">${t.name}</strong>
              </div>
              <button class="btn btn-secondary btn-sm" onclick="app.startPracticeOnTopic('${t.chapter_code}')">
                Practice MCQs →
              </button>
            </div>

            ${t.subtopic ? `<div style="font-size: 0.85rem; color: var(--accent-gold); font-weight: 600; margin-bottom: 0.5rem;">Statutory Reference / Framework: ${t.subtopic}</div>` : ''}
            <p style="font-size: 0.88rem; color: var(--text-muted); margin-bottom: 0.75rem; line-height: 1.6;">${t.description || ''}</p>

            <div style="display: flex; gap: 1rem; font-size: 0.8rem; color: var(--text-muted); border-top: 1px solid var(--border-subtle); padding-top: 0.6rem; flex-wrap: wrap;">
              <span>ICAI Base Weightage: <strong>${t.icai_score}/30</strong></span> · 
              <span>Student Offline Recalls: <strong>${t.student_recall_score}/25 (${t.student_reports_count} reports)</strong></span> · 
              <span>Faculty Recommendations: <strong>${t.faculty_score}/20</strong></span> · 
              <span>Case Rigor: <strong>${t.case_score}/15</strong></span> · 
              <span>Trap Density: <strong>${t.trap_score}/10</strong></span>
            </div>
          </div>
        `;
      }).join('');
    } catch (err) {
      console.error(err);
      container.innerHTML = `<div class="card" style="text-align: center; color: var(--ds-danger); padding: 2rem;">Failed to load priority matrix.</div>`;
    }
  },

  startPracticeOnTopic(chapterCode) {
    this.showTab('practice');
    this.startPracticeSession('chapter', 10, chapterCode);
  },

  // =========================================================================
  // Chapter & Multi-Chapter Testing Studio Methods
  // =========================================================================

  async renderChapterSelectionGrid() {
    const grid = document.getElementById('chapter-select-grid');
    if (!grid) return;

    if (!this.chapters || this.chapters.length === 0) {
      await this.fetchChapters(this.currentSet);
    }

    if (!this.chapters || this.chapters.length === 0) {
      grid.innerHTML = `<div style="grid-column: 1 / -1; padding: 2rem; text-align: center; color: var(--text-muted);">No chapters available for Set ${this.currentSet}.</div>`;
      return;
    }

    grid.innerHTML = this.chapters.map(ch => {
      const isChecked = this.selectedChapters.includes(ch.code);
      const mcqCount = ch.mcq_count || 0;
      return `
        <label class="chapter-select-card ${isChecked ? 'selected' : ''}" id="card-chap-${ch.code}" for="chk-chap-${ch.code}">
          <input type="checkbox" id="chk-chap-${ch.code}" value="${ch.code}" ${isChecked ? 'checked' : ''} onchange="app.onChapterSelectionChanged()" />
          <div class="chap-card-body">
            <div class="chap-card-top">
              <span class="chap-code">${ch.code}</span>
              <span class="chap-weight">${ch.weightage}</span>
            </div>
            <div class="chap-name">${ch.name}</div>
            <div class="chap-card-bottom">
              <span class="chap-sec">${ch.section_group || ''}</span>
              <span class="chap-mcq-count">${mcqCount} MCQs</span>
            </div>
          </div>
        </label>
      `;
    }).join('');

    this.updateChapterSelectionSummary();
  },

  onChapterSelectionChanged() {
    const checkboxes = document.querySelectorAll('#chapter-select-grid input[type="checkbox"]');
    const selected = [];
    checkboxes.forEach(cb => {
      const card = document.getElementById(`card-chap-${cb.value}`);
      if (cb.checked) {
        selected.push(cb.value);
        if (card) card.classList.add('selected');
      } else {
        if (card) card.classList.remove('selected');
      }
    });

    this.selectedChapters = selected;
    this.updateChapterSelectionSummary();
  },

  updateChapterSelectionSummary() {
    const label = document.getElementById('chapter-selection-count-label');
    if (!label) return;

    let totalMcqs = 0;
    this.chapters.forEach(ch => {
      if (this.selectedChapters.includes(ch.code)) {
        totalMcqs += (ch.mcq_count || 0);
      }
    });

    if (this.selectedChapters.length === 0) {
      label.textContent = "0 Chapters Selected (0 MCQs)";
      label.style.color = "var(--text-muted)";
    } else {
      label.textContent = `${this.selectedChapters.length} of ${this.chapters.length} Chapters Selected (${totalMcqs} MCQs)`;
      label.style.color = "var(--text-main)";
    }
  },

  selectAllChapters(select = true) {
    if (select) {
      this.selectedChapters = this.chapters.map(ch => ch.code);
    } else {
      this.selectedChapters = [];
    }
    const checkboxes = document.querySelectorAll('#chapter-select-grid input[type="checkbox"]');
    checkboxes.forEach(cb => {
      cb.checked = select;
      const card = document.getElementById(`card-chap-${cb.value}`);
      if (card) card.classList.toggle('selected', select);
    });
    this.updateChapterSelectionSummary();
  },

  selectSectionChapters(sectionPrefix) {
    const targetCodes = this.chapters
      .filter(ch => (ch.section_group || '').toLowerCase().includes(sectionPrefix.toLowerCase()))
      .map(ch => ch.code);

    this.selectedChapters = targetCodes;
    const checkboxes = document.querySelectorAll('#chapter-select-grid input[type="checkbox"]');
    checkboxes.forEach(cb => {
      const isTarget = targetCodes.includes(cb.value);
      cb.checked = isTarget;
      const card = document.getElementById(`card-chap-${cb.value}`);
      if (card) card.classList.toggle('selected', isTarget);
    });
    this.updateChapterSelectionSummary();
  },

  selectHighWeightageChapters() {
    const targetCodes = this.chapters
      .filter(ch => {
        const w = ch.weightage || '';
        const highTerms = ['14', '15', '16', '18', '20', '22'];
        return highTerms.some(t => w.includes(t));
      })
      .map(ch => ch.code);

    this.selectedChapters = targetCodes.length > 0 ? targetCodes : this.chapters.slice(0, 3).map(c => c.code);
    const checkboxes = document.querySelectorAll('#chapter-select-grid input[type="checkbox"]');
    checkboxes.forEach(cb => {
      const isTarget = this.selectedChapters.includes(cb.value);
      cb.checked = isTarget;
      const card = document.getElementById(`card-chap-${cb.value}`);
      if (card) card.classList.toggle('selected', isTarget);
    });
    this.updateChapterSelectionSummary();
  },

  openChapterPracticeModal() {
    const card = document.getElementById('chapter-selection-card');
    if (card) {
      card.scrollIntoView({ behavior: 'smooth', block: 'center' });
      card.classList.add('pulse-highlight');
      setTimeout(() => card.classList.remove('pulse-highlight'), 2500);
      this.showToast("Choose your individual chapter or combination of chapters in the Studio below.", 'info');
    }
  },

  // =========================================================================
  // Question Bank Coverage & Mastery Hub
  // =========================================================================

  switchTestingSubtab(subtab) {
    this.coverageState.activeSubtab = subtab;
    const subtabs = ['coverage', 'chapters', 'presets'];
    subtabs.forEach(st => {
      const btn = document.getElementById(`btn-subtab-${st}`);
      if (btn) { btn.classList.toggle('active', st === subtab); btn.classList.toggle('is-active', st === subtab); }

      const pane = document.getElementById(`testing-view-${st}`);
      if (pane) pane.style.display = (st === subtab) ? 'block' : 'none';
    });

    if (subtab === 'coverage') {
      this.fetchQuestionBankCoverage();
    } else if (subtab === 'chapters') {
      this.renderChapterSelectionGrid();
    }
  },

  async fetchQuestionBankCoverage() {
    const reqSid = window.plSubjectCtx ? window.plSubjectCtx.getSubjectId() : (this.currentSet === 'B' ? 2 : 1);
    const cacheKey = `coverage_sid_${reqSid}`;
    const cached = this.getCache(cacheKey);
    if (cached) {
      this.coverageState.data = cached;
      this.renderCoverageHub();
    }
    try {
      const res = await this.apiFetch(`/api/question-bank-coverage?subject_id=${encodeURIComponent(reqSid)}`);
      const data = await res.json();
      if (data.success && data.data) {
        this.setCache(cacheKey, data.data);
        const curSid = window.plSubjectCtx ? window.plSubjectCtx.getSubjectId() : reqSid;
        if (Number(curSid) === Number(reqSid)) {
          this.coverageState.data = data.data;
          this.renderCoverageHub();
        }
      }
    } catch (err) {
      console.error("Error fetching question bank coverage:", err);
    }
  },

  renderCoverageHub() {
    const d = this.coverageState.data;
    if (!d) return;

    const total = d.total_mcqs || 0;
    const attempted = d.attempted || 0;
    const never = d.never_attempted || 0;
    const wrong = d.wrong_many_times || 0;
    const correct = d.correct_many_times || 0;
    const covPct = d.coverage_pct || 0;

    // Header Badges & Headline Stats
    const setBadge = document.getElementById('coverage-set-badge');
    if (setBadge) {
      const activeSubj = window.plSubjectCtx?.getSubject?.();
      setBadge.textContent = activeSubj
        ? (activeSubj.code === 'LAW_SPOM' ? 'SPOM Set A' : activeSubj.code === 'SCPM_SPOM' ? 'SPOM Set B' : `Paper ${activeSubj.paper_number} · ${activeSubj.code}`)
        : (this.currentSet === 'A' ? 'SPOM Set A' : 'SPOM Set B');
    }

    const totalBankEl = document.getElementById('coverage-total-bank');
    if (totalBankEl) totalBankEl.textContent = `${total} High-Yield MCQs`;

    const pctHeadEl = document.getElementById('coverage-pct-headline');
    if (pctHeadEl) pctHeadEl.textContent = `${Math.round(Number(covPct) || 0)}%`;
    const donutRing = document.getElementById('coverage-donut-ring');
    if (donutRing) {
      const circ = 163.36;
      const pctNum = Math.max(0, Math.min(100, Number(covPct) || 0));
      donutRing.setAttribute('stroke-dashoffset', String((circ - (pctNum / 100) * circ).toFixed(2)));
    }

    const attStatEl = document.getElementById('coverage-attempted-stat');
    if (attStatEl) attStatEl.textContent = attempted;

    const totStatEl = document.getElementById('coverage-total-stat');
    if (totStatEl) totStatEl.textContent = total;

    // Progress Bar Segments
    const masteredPct = total > 0 ? ((correct / total) * 100) : 0;
    const wrongPct = total > 0 ? ((wrong / total) * 100) : 0;
    const unseenPct = total > 0 ? ((never / total) * 100) : 0;

    const barMastered = document.getElementById('cov-bar-mastered');
    if (barMastered) barMastered.style.width = `${masteredPct}%`;

    const barWrong = document.getElementById('cov-bar-wrong');
    if (barWrong) barWrong.style.width = `${wrongPct}%`;

    const barUnseen = document.getElementById('cov-bar-unseen');
    if (barUnseen) barUnseen.style.width = `${unseenPct}%`;

    // Legend
    const legMasteredCount = document.getElementById('leg-mastered-count');
    if (legMasteredCount) legMasteredCount.textContent = correct;
    const legMasteredPct = document.getElementById('leg-mastered-pct');
    if (legMasteredPct) legMasteredPct.textContent = `${masteredPct.toFixed(1)}%`;

    const legWrongCount = document.getElementById('leg-wrong-count');
    if (legWrongCount) legWrongCount.textContent = wrong;
    const legWrongPct = document.getElementById('leg-wrong-pct');
    if (legWrongPct) legWrongPct.textContent = `${wrongPct.toFixed(1)}%`;

    const legUnseenCount = document.getElementById('leg-unseen-count');
    if (legUnseenCount) legUnseenCount.textContent = never;
    const legUnseenPct = document.getElementById('leg-unseen-pct');
    if (legUnseenPct) legUnseenPct.textContent = `${unseenPct.toFixed(1)}%`;

    // 4 Cohort Cards Counts
    const cntNever = document.getElementById('cohort-count-never_attempted');
    if (cntNever) cntNever.textContent = never;
    const pctNever = document.getElementById('cohort-pct-never_attempted');
    if (pctNever) pctNever.textContent = `${unseenPct.toFixed(1)}%`;

    const cntWrong = document.getElementById('cohort-count-wrong_many_times');
    if (cntWrong) cntWrong.textContent = wrong;

    const cntCorrect = document.getElementById('cohort-count-correct_many_times');
    if (cntCorrect) cntCorrect.textContent = correct;

    const cntAtt = document.getElementById('cohort-count-attempted');
    if (cntAtt) cntAtt.textContent = attempted;
    const pctAtt = document.getElementById('cohort-pct-attempted');
    if (pctAtt) pctAtt.textContent = `${covPct}%`;

    // Update selected cohort state and launch panel
    this.selectCoverageCohort(this.coverageState.selectedCohort, false);

    // Render Chapter Breakdown Grid
    this.renderChapterCoverageList(d.chapters || []);
  },

  quickDrillCohort(cohortKey) {
    this.selectCoverageCohort(cohortKey, false);
    const modeMap = {
      never_attempted: 'unseen',
      wrong_many_times: 'weakest',
      correct_many_times: 'mixed',
      attempted: 'mixed'
    };
    this.startPracticeSession(modeMap[cohortKey] || 'mixed', 10);
  },

  practiceSimilarChapter(chapterCode) {
    this.showTab('practice');
    this.startPracticeSession('chapter', 5, chapterCode);
  },

  selectCoverageCohort(cohort, updateDropdown = true) {
    this.coverageState.selectedCohort = cohort;

    // Highlight the selected cohort card
    const cohortKeys = ['never_attempted', 'wrong_many_times', 'correct_many_times', 'attempted'];
    cohortKeys.forEach(k => {
      const card = document.getElementById(`card-cohort-${k}`);
      if (card) card.classList.toggle('selected', k === cohort);
    });

    const d = this.coverageState.data;
    if (!d) return;

    let title = "Never Attempted (Unseen Questions)";
    let subtitle = "Configure and launch a practice drill or timed mock on fresh, unseen questions to maximize bank coverage.";
    let totalInCohort = d.never_attempted || 0;

    if (cohort === 'wrong_many_times') {
      title = "Wrong Many Times (Needs Practice / Repeat Traps)";
      subtitle = "Drill into questions where you previously recorded errors or unresolved traps in My Mistakes Book.";
      totalInCohort = d.wrong_many_times || 0;
    } else if (cohort === 'correct_many_times') {
      title = "Correct Many Times (Mastered & Verified Accuracy)";
      subtitle = "Review questions you answered correctly to ensure long-term retention before exam day.";
      totalInCohort = d.correct_many_times || 0;
    } else if (cohort === 'attempted') {
      title = "All Questions Attempted (Cumulative Tested Pool)";
      subtitle = "Re-test the complete pool of questions you have encountered across all your CBT mocks and drills.";
      totalInCohort = d.attempted || 0;
    }

    const titleEl = document.getElementById('active-cohort-title');
    if (titleEl) titleEl.textContent = title;

    const subEl = document.getElementById('active-cohort-subtitle');
    if (subEl) subEl.textContent = subtitle;

    const availBadge = document.getElementById('active-cohort-available-count');
    if (availBadge) availBadge.textContent = `${totalInCohort} MCQs`;

    // Populate Chapter Filter dropdown for this cohort
    const chSelect = document.getElementById('cohort-chapter-select');
    if (chSelect && d.chapters) {
      const prevVal = this.coverageState.selectedChapter;
      chSelect.innerHTML = `<option value="all">All Chapters in Cohort (${totalInCohort} MCQs)</option>`;

      (d.chapters || []).forEach(ch => {
        let chCount = 0;
        if (cohort === 'never_attempted') chCount = ch.never_attempted || 0;
        else if (cohort === 'wrong_many_times') chCount = ch.wrong_many_times || 0;
        else if (cohort === 'correct_many_times') chCount = ch.correct_many_times || 0;
        else if (cohort === 'attempted') chCount = ch.attempted || 0;

        if (chCount > 0) {
          const opt = document.createElement('option');
          opt.value = ch.code;
          opt.textContent = `${ch.code}: ${ch.name} (${chCount} MCQs)`;
          chSelect.appendChild(opt);
        }
      });

      if (prevVal && chSelect.querySelector(`option[value="${prevVal}"]`)) {
        chSelect.value = prevVal;
      } else {
        chSelect.value = 'all';
        this.coverageState.selectedChapter = 'all';
      }
    }
  },

  onCohortChapterChange() {
    const chSelect = document.getElementById('cohort-chapter-select');
    if (chSelect) {
      this.coverageState.selectedChapter = chSelect.value;
    }
  },

  renderChapterCoverageList(chapters) {
    const listEl = document.getElementById('chapter-coverage-list');
    if (!listEl) return;

    if (!chapters || chapters.length === 0) {
      listEl.innerHTML = `<div style="padding: 1.5rem; text-align: center; color: var(--text-muted);">No chapter coverage data available.</div>`;
      return;
    }

    let html = `
      <div style="display: grid; grid-template-columns: 2fr 1fr 1fr 1fr 1fr 1.5fr; gap: 0.5rem; padding: 0.75rem 1rem; background: var(--bg-elevated); font-weight: 600; font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.05em; color: var(--text-dim); border-bottom: 1px solid var(--border-subtle);">
        <div>Chapter</div>
        <div style="text-align: center;">Total</div>
        <div style="text-align: center;">Never</div>
        <div style="text-align: center;">Needs Work</div>
        <div style="text-align: center;">Mastered</div>
        <div style="text-align: right;">Coverage</div>
      </div>
    `;

    chapters.forEach(ch => {
      const tot = ch.total_mcqs || 0;
      const att = ch.attempted || 0;
      const nev = ch.never_attempted || 0;
      const wrg = ch.wrong_many_times || 0;
      const cor = ch.correct_many_times || 0;
      const pct = tot > 0 ? Math.round((att / tot) * 100) : 0;

      html += `
        <div class="chapter-coverage-row" style="display: grid; grid-template-columns: 2fr 1fr 1fr 1fr 1fr 1.5fr; gap: 0.5rem; align-items: center; padding: 0.75rem 1rem;">
          <div>
            <strong style="color: var(--text-main); font-size: 0.88rem;">${ch.code}</strong>
            <div style="font-size: 0.8rem; color: var(--text-muted); text-overflow: ellipsis; overflow: hidden; white-space: nowrap;" title="${ch.name}">${ch.name}</div>
          </div>
          <div style="text-align: center; font-weight: 600;">${tot}</div>
          <div style="text-align: center; color: var(--text-muted);">${nev}</div>
          <div style="text-align: center; color: var(--ds-danger); font-weight: 600;">${wrg}</div>
          <div style="text-align: center; color: var(--ds-success); font-weight: 600;">${cor}</div>
          <div style="text-align: right;">
            <div style="display: flex; align-items: center; justify-content: flex-end; gap: 0.5rem;">
              <span style="font-size: 0.78rem; font-weight: 600;">${pct}%</span>
              <div style="width: 50px; height: 6px; background: var(--bg-subtle); border-radius: 999px; overflow: hidden;">
                <div style="width: ${pct}%; height: 100%; background: ${pct >= 70 ? 'var(--ds-success)' : pct >= 40 ? 'var(--accent-gold)' : 'var(--ds-danger)'};"></div>
              </div>
            </div>
          </div>
        </div>
      `;
    });

    listEl.innerHTML = html;
  },

  toggleChapterCoverageDetails() {
    const container = document.getElementById('chapter-coverage-details-container');
    const btn = document.getElementById('btn-toggle-coverage-details');
    if (!container) return;

    const isHidden = container.style.display === 'none';
    container.style.display = isHidden ? 'block' : 'none';
    if (btn) {
      btn.innerHTML = isHidden
        ? '<span>Chapter Coverage Breakdown</span><span aria-hidden="true" style="font-size:12px;color:var(--ds-text-muted)">Hide Grid &uarr;</span>'
        : '<span>Chapter Coverage Breakdown</span><span aria-hidden="true" style="font-size:12px;color:var(--ds-text-muted)">Show Grid &darr;</span>';
    }
  },

  launchCohortDrill() {
    const cohort = this.coverageState.selectedCohort || 'never_attempted';
    const chSelect = document.getElementById('cohort-chapter-select');
    const chapterCode = chSelect ? chSelect.value : 'all';

    const countSelect = document.getElementById('cohort-count-select');
    const count = countSelect ? parseInt(countSelect.value) : 10;

    this.startPracticeSession('mixed', count, chapterCode, cohort);
  },

  launchCustomChapterDrill() {
    if (!this.selectedChapters || this.selectedChapters.length === 0) {
      this.showToast("Please select at least one chapter from the Studio above to begin testing.", 'warning');
      const card = document.getElementById('chapter-selection-card');
      if (card) {
        card.scrollIntoView({ behavior: 'smooth', block: 'center' });
        card.classList.add('pulse-highlight');
        setTimeout(() => card.classList.remove('pulse-highlight'), 2500);
      }
      return;
    }

    const countSelect = document.getElementById('custom-test-count');
    const count = countSelect ? parseInt(countSelect.value) : 10;
    const chaptersStr = this.selectedChapters.join(',');
    this.startPracticeSession('chapter', count, chaptersStr);
  },

  // =========================================================================
  // Intelligent Practice Engine (10 Targeted Modes)
  // =========================================================================

  async startPracticeSession(mode, count = 10, chapterCode = null, cohort = null, opts = null) {
    let loadingToast = null;
    try {
      const options = opts && typeof opts === 'object' ? opts : {};
      const scope = options.scope || 'subject';
      const overrideSubjectId = options.subjectId || null;
      if (options.openPracticeTab && this.activeTab !== 'practice') {
        this.practiceState.active = false;
        this.showTab('practice');
      }
      this.practiceState.active = true;
      this.practiceState.mode = mode;
      this.practiceState.scope = scope;
      this.practiceState.chapterCode = chapterCode;
      this.practiceState.cohort = cohort;
      this.practiceState.count = count;
      this.practiceState.startTime = Date.now();
      this.practiceState.score = 0;
      this.practiceState.correctCount = 0;
      this.practiceState.incorrectCount = 0;
      loadingToast = this.showToast(`Loading practice questions...`, 'info', { persist: true });

      const subjParam = overrideSubjectId ? `subject_id=${encodeURIComponent(overrideSubjectId)}` : this.subjectQueryParam();
      let url = `/api/practice/questions?${subjParam}&mode=${encodeURIComponent(mode)}&count=${count}&shuffle_options=true`;
      if (scope && scope !== 'subject') url += `&scope=${encodeURIComponent(scope)}`;
      if (chapterCode && chapterCode !== 'all') url += `&chapters=${encodeURIComponent(chapterCode)}`;
      if (cohort) url += `&cohort=${encodeURIComponent(cohort)}`;
      if (options.trap) url += `&trap_category=${encodeURIComponent(options.trap)}`;
      if (options.qtype) url += `&question_type=${encodeURIComponent(options.qtype)}`;
      if (options.amendmentOnly) url += `&amendment_only=1`;

      const res = await this.apiFetch(url);
      const data = await res.json();

      if (!data.success || !data.questions || data.questions.length === 0) {
        this.practiceState.active = false;
        this.showToast("No questions available for this practice selection", 'warning');
        return;
      }

      this.practiceState.sessionId = data.session_id || null;
      this.practiceState.set = data.set_name || this.currentSet;
      this.practiceState.questions = data.questions;
      this.practiceState.currentIndex = 0;
      this.practiceState.selectedOption = null;
      this.practiceState.isAnswerChecked = false;
      document.body.classList.remove('modal-open');
      document.body.style.overflow = '';
      document.getElementById('practice-selector-view').style.display = 'none';
      document.getElementById('practice-quiz-view').style.display = 'block';
      if (typeof this.syncExamSetLock === 'function') this.syncExamSetLock();
      try { window.scrollTo({ top: 0, behavior: 'instant' }); } catch (e) {}

      const modeBadge = document.getElementById('practice-mode-badge');
      if (modeBadge) {
        let modeLabel = mode.toUpperCase();
        if (cohort) {
          const cohortNames = {
            never_attempted: 'Never Attempted (Unseen)',
            wrong_many_times: 'Wrong / Needs Practice',
            correct_many_times: 'Mastered / Consistent Correct',
            attempted: 'All Attempted Questions'
          };
          modeLabel = `Cohort: ${cohortNames[cohort] || cohort}`;
        } else if (chapterCode) {
          modeLabel = `Chapter Drill: ${chapterCode.replace(/,/g, ', ')}`;
        }
        modeBadge.textContent = `${modeLabel} · ${data.questions.length} Questions`;
      }

      this.renderPracticeQuestion();
    if (typeof this.syncExamSetLock === 'function') this.syncExamSetLock();
      if (this.practiceState.sessionId) {
        this._prefetchPracticeReveals(this.practiceState.sessionId);
      }
    } catch (err) {
      console.error(err);
      this.showToast("Error loading practice questions", 'error');
    } finally {
      if (loadingToast && typeof loadingToast.remove === 'function') loadingToast.remove();
    }
  },

  exitPracticeSession() {
    this.practiceState.active = false;
    document.getElementById('practice-quiz-view').style.display = 'none';
    document.getElementById('practice-selector-view').style.display = 'block';
    this.syncExamSetLock();
    this.fetchQuestionBankCoverage();
  },

  renderPracticeQuestion() {
    const q = this.practiceState.questions[this.practiceState.currentIndex];
    if (!q) return;

    this.practiceState.isAnswerChecked = false;
    this.practiceState.selectedOption = null;

    // Reset feedback panel
    const feedbackPanel = document.getElementById('practice-feedback-panel');
    if (feedbackPanel) feedbackPanel.style.display = 'none';

    // Remove any mandatory alert styling on options container
    const optsContainer = document.getElementById('practice-options-container');
    if (optsContainer) optsContainer.classList.remove('options-mandatory-alert');

    const qCounter = document.getElementById('practice-q-counter');
    if (qCounter) qCounter.textContent = `Q${this.practiceState.currentIndex + 1} / ${this.practiceState.questions.length}`;

    const palBtn = document.getElementById('btn-practice-palette-toggle');
    const palDrawer = document.getElementById('practice-palette-drawer');
    const showPal = this.practiceState.questions.length >= 4;
    if (palBtn) {
      palBtn.hidden = !showPal;
      if (!showPal) palBtn.setAttribute('aria-expanded', 'false');
    }
    if (palDrawer && !showPal) palDrawer.hidden = true;

    const qChapter = document.getElementById('practice-q-chapter');
    if (qChapter) {
      const chName = this.getChapterName(q.chapter_code, q.chapter_name || q.topic || 'Chapter');
      qChapter.textContent = (q.case_group_total > 1)
        ? `${chName} · Case Q${q.case_group_index}/${q.case_group_total}`
        : chName;
    }

    const qMarks = document.getElementById('practice-q-marks');
    if (qMarks) qMarks.textContent = `${q.marks || 2} marks`;

    // Case Study Scenario Banner (always expanded by default when case study)
    const pCaseBox = document.getElementById('practice-case-box');
    const pCaseText = document.getElementById('practice-case-text');
    if (pCaseBox) {
      if (q.is_case_study && q.case_scenario) {
        pCaseBox.style.display = 'block';
        pCaseBox.classList.remove('collapsed');
        if (pCaseText) pCaseText.innerHTML = this.formatMCQText(q.case_scenario);
      } else {
        pCaseBox.style.display = 'none';
      }
    }

    const qText = document.getElementById('practice-q-text');
    if (qText) qText.innerHTML = this.formatMCQText(q.question, { mode: 'question' });

    const starBtn = document.getElementById('practice-star-btn');
    if (starBtn) {
      const isBm = this.bookmarkedList.some(b => b.id === q.id);
      starBtn.classList.toggle('active', isBm);
    }

    // Render accessible Radio Options
    const opts = [
      { k: 'A', text: q.option_a },
      { k: 'B', text: q.option_b },
      { k: 'C', text: q.option_c },
      { k: 'D', text: q.option_d }
    ];

    if (optsContainer) {
      optsContainer.innerHTML = opts.map(o => `
        <div class="option-item" id="p-opt-${o.k}" role="radio" aria-checked="false" tabindex="0" onclick="app.selectPracticeOption('${o.k}')" onkeydown="app.handleOptionKeydown(event, 'practice', '${o.k}')">
          <div class="option-letter" aria-hidden="true">${o.k}</div>
          <div class="option-label">${this.formatMCQText(o.text, { mode: 'option' })}</div>
        </div>
      `).join('');
    }

    const prevBtn = document.getElementById('btn-practice-prev');
    if (prevBtn) prevBtn.disabled = (this.practiceState.currentIndex === 0);

    const checkBtn = document.getElementById('btn-practice-check');
    if (checkBtn) {
      checkBtn.disabled = false;
      checkBtn.textContent = "Check Answer";
    }

    const nextBtn = document.getElementById('btn-practice-next');
    if (nextBtn) {
      const isLast = (this.practiceState.currentIndex === this.practiceState.questions.length - 1);
      nextBtn.textContent = isLast ? "Finish Drill →" : "Next Question →";
      nextBtn.className = "btn btn-primary btn-sm";
    }
    const metaCtrl = document.getElementById('practice-meta-controls');
    if (metaCtrl) metaCtrl.style.display = 'none';
    this.renderPracticePalette();
    if (typeof this.syncExamSetLock === 'function') this.syncExamSetLock();
    if (q._checkedState) {
      this.practiceState.isAnswerChecked = true;
      this.practiceState.selectedOption = q._checkedState.selectedOption;
      this._renderPracticeFeedback(q, q._checkedState.isCorrect, q._checkedState.correctKey, false);
    } else if (window.plFeatures) {
      window.plFeatures.syncMobilePracticeButton();
    }
  },

  handleOptionKeydown(event, kind, letter) {
    const order = ['A', 'B', 'C', 'D'];
    const idx = order.indexOf(letter);
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      if (kind === 'practice') this.selectPracticeOption(letter);
      else this.selectMockOption(letter);
      return;
    }
    if (event.key === 'ArrowDown' || event.key === 'ArrowRight') {
      event.preventDefault();
      const next = order[(idx + 1) % order.length];
      const prefix = kind === 'practice' ? 'p-opt-' : 'mock-opt-';
      document.getElementById(`${prefix}${next}`)?.focus();
    } else if (event.key === 'ArrowUp' || event.key === 'ArrowLeft') {
      event.preventDefault();
      const prev = order[(idx - 1 + order.length) % order.length];
      const prefix = kind === 'practice' ? 'p-opt-' : 'mock-opt-';
      document.getElementById(`${prefix}${prev}`)?.focus();
    }
  },

  togglePracticePalette(forceClose = false) {
    const drawer = document.getElementById('practice-palette-drawer');
    const toggle = document.getElementById('btn-practice-palette-toggle');
    if (!drawer || !toggle) return;
    const willOpen = forceClose ? false : drawer.hidden;
    drawer.hidden = !willOpen;
    toggle.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
    if (willOpen) {
      this.renderPracticePalette();
      drawer.querySelector('.palette-btn.current-active, .palette-btn')?.focus();
    }
  },

  jumpToPracticeQuestion(idx) {
    const qs = this.practiceState.questions || [];
    if (idx < 0 || idx >= qs.length) return;
    this.practiceState.currentIndex = idx;
    this.renderPracticeQuestion();
    if (window.innerWidth <= 960) this.togglePracticePalette(true);
  },

  renderPracticePalette() {
    const grid = document.getElementById('practice-palette-grid');
    const summary = document.getElementById('practice-palette-summary');
    const qs = this.practiceState.questions || [];
    const checkedCount = qs.filter(q => q._checkedState).length;
    if (summary) summary.textContent = `${checkedCount}/${qs.length}`;
    if (!grid) return;
    grid.innerHTML = qs.map((q, idx) => {
      const st = q._checkedState ? (q._checkedState.isCorrect ? 'correct' : 'incorrect') : 'unseen';
      return renderPaletteButtonHtml(idx, st, idx === this.practiceState.currentIndex, `app.jumpToPracticeQuestion(${idx})`);
    }).join('');
    grid.onkeydown = (e) => this._handlePaletteArrowNav(e, grid);
  },

  _handlePaletteArrowNav(e, container) {
    if (!['ArrowRight', 'ArrowLeft', 'ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) return;
    const btns = Array.from(container.querySelectorAll('.palette-btn'));
    const cur = btns.indexOf(document.activeElement);
    if (cur < 0 || !btns.length) return;
    e.preventDefault();
    let next = cur;
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') next = Math.min(btns.length - 1, cur + 1);
    else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') next = Math.max(0, cur - 1);
    else if (e.key === 'Home') next = 0;
    else if (e.key === 'End') next = btns.length - 1;
    btns[next].focus();
  },

  selectPracticeOption(letter) {
    if (this.practiceState.isAnswerChecked) return;
    this.practiceState.selectedOption = letter;

    // Clear alert classes if user was prompted
    const optsContainer = document.getElementById('practice-options-container');
    if (optsContainer) optsContainer.classList.remove('options-mandatory-alert');

    document.querySelectorAll('#practice-options-container .option-item').forEach(el => {
      el.classList.remove('selected');
      el.setAttribute('aria-checked', 'false');
    });

    const target = document.getElementById(`p-opt-${letter}`);
    if (target) {
      target.classList.add('selected');
      target.setAttribute('aria-checked', 'true');
    }
    if (window.plFeatures) window.plFeatures.syncMobilePracticeButton();
  },

  async _prefetchPracticeReveals(sessionId) {
    try {
      const res = await this.apiFetch(`/api/practice/reveal?session_id=${encodeURIComponent(sessionId)}`);
      const d = await res.json();
      if (!d.success || !d.items || this.practiceState.sessionId !== sessionId) return;
      (this.practiceState.questions || []).forEach(q => {
        const rev = d.items[String(q.id)];
        if (rev) q._reveal = rev;
      });
    } catch (e) {}
  },

  async checkPracticeAnswer() {
    if (!this.practiceState.selectedOption) {
      this.showToast("Mandatory: Please select an option before checking", 'warning');
      const cont = document.getElementById('practice-options-container');
      if (cont) {
        cont.classList.remove('options-mandatory-alert');
        void cont.offsetWidth;
        cont.classList.add('options-mandatory-alert');
      }
      return false;
    }

    if (this.practiceState.isAnswerChecked) {
      return true; // Already tested
    }
    if (this._practiceCheckInFlight) {
      return false;
    }
    this._practiceCheckInFlight = true;

    const q = this.practiceState.questions[this.practiceState.currentIndex];
    const checkBtnEl = document.getElementById('btn-practice-check');
    const mobCheckBtn = document.getElementById('btn-practice-primary-mobile');
    if (checkBtnEl) { checkBtnEl.disabled = true; checkBtnEl.textContent = "Checking..."; }
    if (mobCheckBtn) { mobCheckBtn.disabled = true; mobCheckBtn.textContent = "Checking..."; }

    const letters = ['A', 'B', 'C', 'D'];
    const selIdx = letters.indexOf(this.practiceState.selectedOption);
    const selectedOptId = (q.options && selIdx >= 0 && q.options[selIdx]) ? q.options[selIdx].id : this.practiceState.selectedOption;

    let correctKey = 'A';
    let isCorrect = false;
    const optsMap = { A: q.option_a, B: q.option_b, C: q.option_c, D: q.option_d };

    try {
      if (q._reveal) {
        const rev = q._reveal;
        isCorrect = (selectedOptId === rev.correct_option_id);
        q.explanation = rev.explanation || q.explanation || '';
        q.section_ref = rev.section_ref || q.section_ref || '';
        q.exam_tip = rev.exam_tip || q.exam_tip || '';
        if (q.options && rev.correct_option_id) {
          const cIdx = q.options.findIndex(o => o.id === rev.correct_option_id);
          if (cIdx >= 0) correctKey = letters[cIdx];
        }
        if (q.options && rev.why_incorrect_by_id) {
          q.options.forEach((opt, idx) => {
            const l = letters[idx].toLowerCase();
            q[`why_incorrect_${l}`] = rev.why_incorrect_by_id[opt.id] || '';
          });
        }
        this.practiceState.isAnswerChecked = true;
        q._lastIsCorrect = isCorrect;
        this._homeDirty = true;
        if (this.practiceState.sessionId) {
          this.setSaveStatus('saving', 'Saving...');
          this.apiFetch('/api/practice/check', {
            method: 'POST',
            body: {
              session_id: this.practiceState.sessionId,
              mcq_id: q.id,
              selected_option_id: selectedOptId,
              confidence: window._plConfidence || null,
              client_event_id: this._genClientEventId(),
            },
          }).then(r => {
            if (r.ok) this.setSaveStatus('saved', 'Saved ✓');
            else this.setSaveStatus('retrying', 'Retry needed');
          }).catch(() => this.setSaveStatus('retrying', 'Retry needed'));
        }
      } else if (this.practiceState.sessionId) {
        this.setSaveStatus('saving', 'Checking...');
        const chkRes = await this.apiFetch('/api/practice/check', {
          method: 'POST',
          body: {
            session_id: this.practiceState.sessionId,
            mcq_id: q.id,
            selected_option_id: selectedOptId,
            confidence: window._plConfidence || null,
            client_event_id: this._genClientEventId(),
          },
        });
        const chkData = await chkRes.json();
        if (!chkRes.ok || !chkData.success || !chkData.data) {
          this.setSaveStatus('retrying', 'Retry needed');
          this.showToast(chkData.error || 'Could not verify answer. Please retry.', 'error');
          if (checkBtnEl) { checkBtnEl.disabled = false; checkBtnEl.textContent = "Check Answer"; }
          if (mobCheckBtn) { mobCheckBtn.disabled = false; mobCheckBtn.textContent = "Check Answer"; }
          return false;
        }
        const d = chkData.data;
        isCorrect = !!d.is_correct;
        q.explanation = d.explanation || q.explanation || '';
        q.section_ref = d.section_ref || q.section_ref || '';
        q.exam_tip = d.exam_tip || q.exam_tip || '';
        if (q.options && d.correct_option_id) {
          const cIdx = q.options.findIndex(o => o.id === d.correct_option_id);
          if (cIdx >= 0) correctKey = letters[cIdx];
        }
        if (q.options && d.why_incorrect_by_id) {
          q.options.forEach((opt, idx) => {
            const l = letters[idx].toLowerCase();
            q[`why_incorrect_${l}`] = d.why_incorrect_by_id[opt.id] || '';
          });
        } else if (!isCorrect && d.why_incorrect) {
          q[`why_incorrect_${this.practiceState.selectedOption.toLowerCase()}`] = d.why_incorrect;
        }
        this.setSaveStatus('saved', 'Saved ✓');
        this._homeDirty = true;
      }
      this.practiceState.isAnswerChecked = true;
      q._lastIsCorrect = isCorrect;
    } catch (e) {
      this.setSaveStatus('retrying', 'Retry needed');
      this.showToast('Network error checking answer. Please retry.', 'error');
      if (checkBtnEl) { checkBtnEl.disabled = false; checkBtnEl.textContent = "Check Answer"; }
      if (mobCheckBtn) { mobCheckBtn.disabled = false; mobCheckBtn.textContent = "Check Answer"; }
      return false;
    } finally {
      this._practiceCheckInFlight = false;
    }

    if (isCorrect) {
      this.practiceState.correctCount++;
      this.practiceState.score += (q.marks || 2);
    } else {
      this.practiceState.incorrectCount++;
    }

    q._checkedState = {
      selectedOption: this.practiceState.selectedOption,
      isCorrect,
      correctKey,
    };
    this._renderPracticeFeedback(q, isCorrect, correctKey, true);
    return true;
  },

  _renderPracticeFeedback(q, isCorrect, correctKey, shouldScroll = true) {
    const letters = ['A', 'B', 'C', 'D'];
    const optsMap = { A: q.option_a, B: q.option_b, C: q.option_c, D: q.option_d };

    document.querySelectorAll('#practice-options-container .option-item').forEach(el => {
      el.classList.add('review-neutral');
    });

    const correctEl = document.getElementById(`p-opt-${correctKey}`);
    if (correctEl) {
      correctEl.classList.remove('review-neutral');
      correctEl.classList.add('review-correct');
    }

    if (!isCorrect) {
      const pickedEl = document.getElementById(`p-opt-${this.practiceState.selectedOption}`);
      if (pickedEl) {
        pickedEl.classList.remove('review-neutral');
        pickedEl.classList.add('review-user-wrong');
      }
    }

    const feedbackPanel = document.getElementById('practice-feedback-panel');
    const resultPill = document.getElementById('practice-result-pill');
    const oneLineEl = document.getElementById('practice-oneline-answer');
    const whyBox = document.getElementById('practice-feedback-why');

    feedbackPanel.classList.remove('is-correct', 'is-wrong', 'sheet-tablet');
    feedbackPanel.style.display = 'block';
    const whyBtn = document.getElementById('btn-practice-why');
    if (isCorrect) {
      resultPill.className = 'badge success';
      resultPill.textContent = `✓ Correct · ${q.marks || 2} marks`;
      feedbackPanel.classList.add('is-correct');
      if (whyBox) whyBox.style.display = 'none';
      if (whyBtn) whyBtn.style.display = 'inline-flex';
    } else {
      resultPill.className = 'badge danger';
      resultPill.textContent = `✕ Incorrect · Picked ${this.practiceState.selectedOption}`;
      feedbackPanel.classList.add('is-wrong');
      if (whyBox) whyBox.style.display = 'block';
      if (whyBtn) whyBtn.style.display = 'none';
    }
    if (oneLineEl) {
      const corrTxt = optsMap[correctKey] || '';
      oneLineEl.innerHTML = `Right answer: <strong>${correctKey}</strong> — ${this.formatMCQText(corrTxt, { mode: 'inline' })}`;
    }
    const vw = window.innerWidth;
    if (vw >= 768 && vw <= 1023) feedbackPanel.classList.add('sheet-tablet');
    const metaCtrl = document.getElementById('practice-meta-controls');
    if (metaCtrl) metaCtrl.style.display = 'flex';
    if (window.plFeatures) window.plFeatures.syncMobilePracticeButton();
    if (shouldScroll) {
      setTimeout(() => {
        try { feedbackPanel.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); } catch (e) {}
      }, 50);
    }

    document.getElementById('practice-explanation-text').innerHTML = this.formatMCQText(q.explanation);

    const breakdownContainer = document.getElementById('practice-options-breakdown');
    const reasons = letters.map(k => ({ k, why: (q[`why_incorrect_${k.toLowerCase()}`] || '').trim() }));
    let breakdownHtml = '';
    reasons.forEach(r => {
      if (r.why && !r.why.includes('Conforms to the statutory requirement')) {
        const label = r.k === correctKey ? 'Correct' : 'Incorrect';
        const cls = r.k === correctKey ? 'correct-reason' : 'incorrect-reason';
        breakdownHtml += `<div class="option-why-box ${cls}"><strong>Option ${r.k} (${label}):</strong> ${this.formatMCQText(r.why)}</div>`;
      }
    });
    if (breakdownContainer) breakdownContainer.innerHTML = breakdownHtml;

    const secRefEl = document.getElementById('practice-section-ref');
    if (secRefEl) secRefEl.textContent = q.section_ref ? `Section / Standard: ${q.section_ref}` : '';

    const trapEl = document.getElementById('practice-exam-tip');
    if (trapEl) {
      const cleanedTip = stripLeadingLabel(q.exam_tip, [/^Exam Trap(?:\s*\([^)]+\))?\s*:\s*/i, /^Trap Alert\s*:\s*/i]);
      trapEl.innerHTML = `<span><strong>Exam Trap:</strong> ${this.formatMCQText(cleanedTip, { mode: 'inline' }) || 'Remember this core rule.'}</span>`;
    }
    this.renderPracticePalette();

    const checkBtn = document.getElementById('btn-practice-check');
    if (checkBtn) {
      checkBtn.disabled = true;
      checkBtn.textContent = "Tested ✓";
    }

    const nextBtn = document.getElementById('btn-practice-next');
    if (nextBtn) {
      const isLast = (this.practiceState.currentIndex === this.practiceState.questions.length - 1);
      nextBtn.textContent = isLast ? "Finish Drill & View Results →" : "Continue to Next Question →";
      nextBtn.className = "btn btn-primary btn-sm";
    }
  },

  async nextPracticeQuestion() {
    // 1. MANDATORY CHECK: Candidate MUST select an option
    if (!this.practiceState.selectedOption) {
      this.showToast("Mandatory: You must select an answer before proceeding to the next question.", 'warning');
      const cont = document.getElementById('practice-options-container');
      if (cont) {
        cont.classList.remove('options-mandatory-alert');
        void cont.offsetWidth; // Force CSS reflow to retrigger animation
        cont.classList.add('options-mandatory-alert');
      }
      return; // Block advancing!
    }

    // 2. MANDATORY CHECK: Candidate's answer MUST be tested before moving to next question
    if (!this.practiceState.isAnswerChecked) {
      const ok = await this.checkPracticeAnswer();
      if (!ok) return;
      const q = this.practiceState.questions[this.practiceState.currentIndex];
      const isCorrect = Boolean(q && q._lastIsCorrect);
      this.showToast(isCorrect ? "Correct (+2M)! Review rationale, then click Continue." : "Incorrect. Review statutory rationale below, then click Continue.", isCorrect ? 'success' : 'error');
      // Candidate must see evaluated rationale on this question before moving forward
      return;
    }

    // 3. Candidate's answer is evaluated and tested; now proceed to next question
    if (this.practiceState.currentIndex < this.practiceState.questions.length - 1) {
      this.practiceState.currentIndex++;
      this.renderPracticeQuestion();
    if (typeof this.syncExamSetLock === 'function') this.syncExamSetLock();
      document.getElementById('practice-card')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    } else {
      this.finishPracticeSession();
    }
  },

  skipPracticeQuestion() {
    if (!this.practiceState.questions || !this.practiceState.questions.length) return;
    if (this.practiceState.currentIndex < this.practiceState.questions.length - 1) {
      this.practiceState.currentIndex++;
      this.renderPracticeQuestion();
    if (typeof this.syncExamSetLock === 'function') this.syncExamSetLock();
    } else {
      this.finishPracticeSession();
    }
  },

  prevPracticeQuestion() {
    if (this.practiceState.currentIndex > 0) {
      this.practiceState.currentIndex--;
      this.renderPracticeQuestion();
    if (typeof this.syncExamSetLock === 'function') this.syncExamSetLock();
    }
  },

  finishPracticeSession() {
    const total = this.practiceState.questions.length;
    const correct = this.practiceState.correctCount;
    const incorrect = this.practiceState.incorrectCount;
    const score = this.practiceState.score;
    const maxMarks = total * 2;
    const pct = maxMarks > 0 ? Math.round((score / maxMarks) * 100) : 0;
    const timeSpentSec = Math.round((Date.now() - (this.practiceState.startTime || Date.now())) / 1000);
    const mins = Math.floor(timeSpentSec / 60);
    const secs = timeSpentSec % 60;

    const modal = document.getElementById('practice-complete-modal');
    if (modal) {
      const title = document.getElementById('practice-complete-title');
      const subtitle = document.getElementById('practice-complete-subtitle');
      const scoreEl = document.getElementById('practice-complete-score');
      const pctEl = document.getElementById('practice-complete-pct');
      const ratioEl = document.getElementById('practice-complete-ratio');
      const timeEl = document.getElementById('practice-complete-time');
      const notesEl = document.getElementById('practice-complete-notes');

      if (title) title.textContent = pct >= 50 ? "Drill Qualified (Pass Standard)" : "Drill Incomplete (Below 50%)";
      if (subtitle) subtitle.textContent = `Completed ${total} tested question(s) with mandatory evaluation.`;
      if (scoreEl) scoreEl.textContent = `${score} / ${maxMarks} M`;
      if (pctEl) {
        pctEl.textContent = `${pct}%`;
        pctEl.style.color = pct >= 50 ? 'var(--ds-success)' : 'var(--ds-danger)';
      }
      if (ratioEl) ratioEl.textContent = `${correct} / ${total}`;
      if (timeEl) timeEl.textContent = `Time: ${mins}m ${secs}s`;
      if (notesEl) {
        if (incorrect > 0) {
          notesEl.innerHTML = `${incorrect} incorrect question(s) have been automatically catalogued in <strong>My Mistakes Book</strong> for spaced revision.`;
        } else {
          notesEl.innerHTML = `Flawless score! 100% accuracy recorded across all questions in this drill.`;
        }
      }

      modal.classList.add('active');
    }

    this.fetchStats();
  },

  closePracticeCompleteModal() {
    const modal = document.getElementById('practice-complete-modal');
    if (modal) modal.classList.remove('active');
  },

  restartCurrentPractice() {
    this.closePracticeCompleteModal();
    this.startPracticeSession(this.practiceState.mode, this.practiceState.count, this.practiceState.chapterCode);
  },

  // =========================================================================
  // Mistakes Book & Spaced Revision Engine
  // =========================================================================

  filterMistakes(filterType) {
    this.currentMistakeFilter = filterType;

    ['all', 'unrevised', 'reviewed', 'mastered', 'starred'].forEach(f => {
      const btn = document.getElementById(`mb-filter-${f}`);
      if (btn) btn.classList.toggle('active', f === filterType);
    });

    const container = document.getElementById('mistakes-list-container');
    if (!container) return;

    if (filterType === 'starred') {
      if (this.bookmarkedList.length === 0) {
        container.innerHTML = `
          <div class="card" style="text-align: center; color: var(--text-muted); padding: 3rem;">
            <h3 style="margin-bottom: 0.5rem; font-family: var(--font-serif); font-size: 1.25rem;">No Starred Questions Yet</h3>
            <p>Click the ★ star icon on any question during Mock Tests or Practice Drills to save it here for rapid revision.</p>
          </div>
        `;
        return;
      }

      container.innerHTML = this.bookmarkedList.map((q, idx) => `
        <div class="review-question-card" style="border-left: 3px solid var(--accent-gold);">
          <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.75rem; flex-wrap: wrap; gap: 0.5rem;">
            <div>
              <span class="badge warning">★ STARRED</span>
              <span class="badge primary">${q.chapter_code} · ${q.topic || ''}</span>
              <span class="badge">${q.source_tag || 'ICAI BoS Module'}</span>
            </div>
            <button class="btn btn-secondary btn-sm" onclick="app.toggleBookmark(${q.id})">Remove Star</button>
          </div>

          <div class="mcq-review-stem" style="display:flex;align-items:flex-start;gap:6px;font-size:1rem;line-height:1.6;margin-bottom:1rem;font-weight:600;">
            <span style="flex-shrink:0;">${idx + 1}.</span>
            <div style="min-width:0;flex:1;">${this.formatMCQText(q.question, { mode: 'question' })}</div>
          </div>

          <div class="options-container" style="margin-bottom: 1rem;">
            ${[
              { k: 'A', text: q.option_a },
              { k: 'B', text: q.option_b },
              { k: 'C', text: q.option_c },
              { k: 'D', text: q.option_d }
            ].map(o => `
              <div class="option-item ${o.k === q.correct_option ? 'review-correct' : 'review-neutral'}">
                <div class="option-letter">${o.k}</div>
                <div class="option-label">${this.formatMCQText(o.text)}</div>
                ${o.k === q.correct_option ? '<span class="badge success" style="margin-left: auto;">Correct Option</span>' : ''}
              </div>
            `).join('')}
          </div>

          <div class="explanation-box" style="margin-top: 0.5rem;">
            <h6>Legal Authority & Explanation</h6>
            <p style="font-size: 0.9rem; line-height: 1.6; color: var(--text-main);">${this.formatMCQText(q.explanation)}</p>
            ${q.section_ref ? `<div style="font-size: 0.82rem; color: var(--accent-gold); margin-top: 0.35rem;">Section / Standard: ${q.section_ref}</div>` : ''}
          </div>
        </div>
      `).join('');
      return;
    }

    // Load actual mistakes from backend
    this.loadMistakesFromBackend();
  },

  async loadMistakesFromBackend() {
    try {
      let url = `/api/mistakes?${this.subjectQueryParam()}`;
      if (this.currentMistakeFilter !== 'all') {
        // capitalize filter for backend: unrevised -> Unrevised
        const capStatus = this.currentMistakeFilter.charAt(0).toUpperCase() + this.currentMistakeFilter.slice(1);
        url += `&status=${encodeURIComponent(capStatus)}`;
      }

      const res = await this.apiFetch(url);
      const data = await res.json();
      if (data.success) {
        this.mistakesList = data.data;
        this.renderMistakesBook(this.mistakesList);
      }
    } catch (err) {
      console.error("Error loading mistakes:", err);
    }
  },

  renderMistakesBook(mistakes) {
    const container = document.getElementById('mistakes-list-container');
    if (!container) return;

    if (!mistakes || mistakes.length === 0) {
      container.innerHTML = `
        <div class="empty-state" style="padding: 2.5rem 1.5rem;">
          <h3 style="margin: 0 0 0.5rem; font-family: var(--font-serif); font-size: 1.2rem;">No mistakes in this filter</h3>
          <p style="margin: 0 0 1rem; color: var(--ds-text-muted);">Incorrect answers from Mocks and Practice drills appear here for spaced revision.</p>
          <button type="button" class="btn btn-primary btn-sm" onclick="app.showTab('practice')">Start Practice Drill &rarr;</button>
        </div>
      `;
      return;
    }

    container.innerHTML = mistakes.map(m => {
      const statusClass = m.revision_status === 'Mastered' ? 'mastered' : (m.revision_status === 'Reviewed' ? 'reviewed' : '');
      const statusBadge = m.revision_status === 'Mastered' ? 'success' : (m.revision_status === 'Reviewed' ? 'warning' : 'danger');

      return `
        <div class="mistake-card ${statusClass}">
          <div style="display: flex; justify-content: space-between; align-items: flex-start; flex-wrap: wrap; gap: 0.5rem; margin-bottom: 0.5rem;">
            <div>
              <span class="badge ${statusBadge}">${(m.revision_status || 'UNREVISED').toUpperCase()}</span>
              <span class="badge primary">${this.getChapterName(m.chapter_code, m.topic || m.chapter_code)}</span>
              <span class="mistake-count-badge">Tested: ${m.incorrect_count || 1} error(s)</span>
            </div>
            <div style="display: flex; gap: 0.35rem; flex-wrap: wrap;">
              <button class="btn btn-primary btn-sm" onclick="app.practiceSimilarChapter('${m.chapter_code}')">Practice 5 similar</button>
              <button class="btn btn-secondary btn-sm" onclick="app.updateMistakeStatus(${m.id}, 'Reviewed')">Mark Reviewed</button>
              <button class="btn btn-secondary btn-sm" onclick="app.updateMistakeStatus(${m.id}, 'Mastered')">Mark Mastered ✓</button>
            </div>
          </div>

          <h4 style="font-size: 1rem; line-height: 1.6; margin-bottom: 0.75rem; font-weight: 600;">${this.formatMCQText(m.question)}</h4>

          <div style="display: flex; gap: 0.75rem; font-size: 0.85rem; margin-bottom: 0.75rem; flex-wrap: wrap;">
            <div style="background: var(--danger-bg); padding: 0.35rem 0.65rem; border-radius: var(--radius-sm); border: 1px solid rgba(158, 67, 67, 0.2);">
              Your Last Pick: <strong style="color: var(--ds-danger);">Option ${m.last_selected_option || 'N/A'}</strong>
            </div>
            <div style="background: var(--success-bg); padding: 0.35rem 0.65rem; border-radius: var(--radius-sm); border: 1px solid rgba(59, 107, 80, 0.2);">
              Correct Answer: <strong style="color: var(--ds-success);">Option ${m.correct_option}</strong>
            </div>
          </div>

          <div class="explanation-box" style="margin-top: 0.5rem;">
            <h6>Legal Authority & Explanation</h6>
            <p style="font-size: 0.9rem; line-height: 1.6; color: var(--text-main);">${this.formatMCQText(m.explanation)}</p>
            ${m.section_ref ? `<div style="font-size: 0.85rem; color: var(--accent-gold); font-weight: 600; margin-top: 0.25rem;">Section / Standard: ${m.section_ref}</div>` : ''}
            ${m.exam_tip ? `<div class="exam-trap-box" style="margin-top: 0.5rem;"><span>Trap Alert: ${this.formatMCQText(m.exam_tip)}</span></div>` : ''}
          </div>
        </div>
      `;
    }).join('');
  },

  async updateMistakeStatus(mistakeId, status) {
    try {
      const res = await this.apiFetch('/api/mistakes/status', {
        method: 'POST',
        body: { mistake_id: mistakeId, status }
      });
      const data = await res.json();
      if (data.success) {
        this.showToast(`Updated to ${status}`, 'success');
        this.filterMistakes(this.currentMistakeFilter);
        this.fetchStats();
      }
    } catch (err) {
      console.error(err);
      this.showToast("Failed to update status", 'error');
    }
  },

  // =========================================================================
  // CBT Mock Test Simulator (TCS iON Emulation)
  // =========================================================================

  async startMockTest(setName, mode = 'full_mock_50', chapters = null, count = 50, cohort = null) {
    const activeSubj = window.plSubjectCtx?.getSubject?.();
    const loadingLabel = activeSubj?.name || (['A', 'B'].includes(String(setName).toUpperCase()) ? `Set ${setName}` : setName);
    const loadingToast = this.showToast(`Assembling exam for ${loadingLabel}...`, 'info', { persist: true });
    try {
      this.currentMockMode = mode;

      let url = `/api/mock-test?${this.subjectQueryParam()}&mode=${mode}&shuffle_options=true`;
      if (chapters && chapters !== 'all') url += `&chapters=${encodeURIComponent(chapters)}&count=${count}`;
      if (cohort) url += `&cohort=${encodeURIComponent(cohort)}&count=${count}`;

      const res = await this.apiFetch(url);
      const data = await res.json();

      if (!data.success) {
        this.showToast(data.error || "Failed to load mock test", 'error');
        return;
      }

      if (this.practiceState?.active) {
        this.practiceState.active = false;
        const pqv = document.getElementById('practice-quiz-view');
        const psv = document.getElementById('practice-selector-view');
        if (pqv) pqv.style.display = 'none';
        if (psv) psv.style.display = 'block';
      }
      this.mockExam.active = true;
      this.mockExam.sessionId = data.session_id || null;
      this.mockExam.set = data.set_name || setName;
      this.mockExam.questions = data.questions;
      this.mockExam.currentIndex = 0;
      this.mockExam.userResponses = {}; // q_id -> letter
      this.mockExam.questionTimes = {}; // q_id -> seconds spent
      this.mockExam.correctKeysMap = {};
      this.mockExam.totalQuestions = data.total_questions;
      this.mockExam.maxMarks = data.total_marks;
      this.mockExam.timeRemaining = data.duration_minutes * 60;
      this.mockExam.startTime = Date.now();
      // Initialize statuses
      this.mockExam.statuses = new Array(this.mockExam.questions.length).fill('not-visited');
      this.mockExam.statuses[0] = 'not-answered';

      // Update Section Tabs
      this.setupSectionTabs(setName);
      this.startTimer();
      this.showTab('mock');
      this.renderCurrentMockQuestion();
      this.renderQuestionPalette();
      this.updatePaletteSummary();
      if (typeof this.syncExamSetLock === 'function') this.syncExamSetLock();
    } catch (err) {
      console.error(err);
      this.showToast("Failed to start CBT Mock", 'error');
    } finally {
      if (loadingToast && typeof loadingToast.remove === 'function') loadingToast.remove();
    }
  },

  setupSectionTabs(setName) {
    const allCountEl = document.getElementById('sec-count-all');
    const sec1Btn = document.getElementById('sec-tab-p1');
    const sec2Btn = document.getElementById('sec-tab-p2');
    const qs = Array.isArray(this.mockExam.questions) ? this.mockExam.questions : [];
    const totalCount = qs.length;
    const isPartII = (g) => /^Part\s*II\b/i.test(String(g || '').trim());
    const isPartI = (g) => /^Part\s*I\b/i.test(String(g || '').trim()) && !isPartII(g);
    const p1Count = qs.filter(q => isPartI(q.section_group)).length;
    const p2Count = qs.filter(q => isPartII(q.section_group)).length;

    if (allCountEl) allCountEl.textContent = String(totalCount);

    if (setName === 'A') {
      if (sec1Btn) { sec1Btn.style.display = ''; sec1Btn.innerHTML = `Part I: Corp Laws (<span id="sec-count-p1">${p1Count}</span>)`; }
      if (sec2Btn) { sec2Btn.style.display = ''; sec2Btn.innerHTML = `Part II: Econ Laws (<span id="sec-count-p2">${p2Count}</span>)`; }
    } else if (setName === 'B') {
      if (sec1Btn) { sec1Btn.style.display = ''; sec1Btn.innerHTML = `Part I: Strategic Cost (<span id="sec-count-p1">${p1Count}</span>)`; }
      if (sec2Btn) { sec2Btn.style.display = ''; sec2Btn.innerHTML = `Part II: Perf Mgmt (<span id="sec-count-p2">${p2Count}</span>)`; }
    } else {
      if (sec1Btn) sec1Btn.style.display = 'none';
      if (sec2Btn) sec2Btn.style.display = 'none';
    }

    const badgeSet = document.getElementById('exam-badge-set');
    if (badgeSet) {
      const activeSubj = window.plSubjectCtx?.getSubject?.();
      badgeSet.textContent = setName === 'A'
        ? "SET A · CORPORATE & ECONOMIC LAWS (100M)"
        : (setName === 'B' ? "SET B · STRATEGIC COST & PERFORMANCE MGMT (100M)" : (activeSubj?.name || setName).toUpperCase());
    }
  },

  filterMockSection(sec) {
    this.mockExam.currentSectionFilter = sec;

    ['all', 'Part I', 'Part II'].forEach(s => {
      const btnId = s === 'all' ? 'sec-tab-all' : (s === 'Part I' ? 'sec-tab-p1' : 'sec-tab-p2');
      const btn = document.getElementById(btnId);
      if (btn) btn.classList.toggle('active', s === sec);
    });

    this.renderQuestionPalette();

    const matchesSection = (g, f) => {
      if (f === 'all') return true;
      const s = String(g || '').trim();
      if (f === 'Part II') return /^Part\s*II\b/i.test(s);
      if (f === 'Part I') return /^Part\s*I\b/i.test(s) && !/^Part\s*II\b/i.test(s);
      return s.includes(f);
    };

    // Auto navigate to first question in section if current question is outside
    const currentQ = this.mockExam.questions[this.mockExam.currentIndex];
    if (sec !== 'all' && currentQ && !matchesSection(currentQ.section_group, sec)) {
      const idx = this.mockExam.questions.findIndex(q => matchesSection(q.section_group, sec));
      if (idx !== -1) this.navigateToQuestion(idx);
    }
  },

  startTimer() {
    clearInterval(this.mockExam.timerInterval);
    const timerText = document.getElementById('timer-text');

    this.mockExam.timerInterval = setInterval(() => {
      if (this.mockExam.timeRemaining <= 0) {
        clearInterval(this.mockExam.timerInterval);
        this.showToast("Time expired. Submitting exam automatically...", 'warning');
        this.executeSubmitTest();
        return;
      }
      this.mockExam.timeRemaining--;
      const curQ = this.mockExam.questions?.[this.mockExam.currentIndex];
      if (curQ && curQ.id) {
        if (!this.mockExam.questionTimes) this.mockExam.questionTimes = {};
        this.mockExam.questionTimes[curQ.id] = (this.mockExam.questionTimes[curQ.id] || 0) + 1;
      }

      const hrs = Math.floor(this.mockExam.timeRemaining / 3600);
      const mins = Math.floor((this.mockExam.timeRemaining % 3600) / 60);
      const secs = this.mockExam.timeRemaining % 60;

      const pad = (n) => String(n).padStart(2, '0');
      if (timerText) {
        timerText.textContent = hrs > 0
          ? `${pad(hrs)}:${pad(mins)}:${pad(secs)}`
          : `${pad(mins)}:${pad(secs)}`;
      }
    }, 1000);
  },

  renderCurrentMockQuestion() {
    const q = this.mockExam.questions[this.mockExam.currentIndex];
    if (!q) return;

    const currQNum = document.getElementById('curr-q-num');
    if (currQNum) currQNum.textContent = this.mockExam.currentIndex + 1;

    const totalQNum = document.getElementById('total-q-num');
    if (totalQNum) totalQNum.textContent = this.mockExam.questions.length;

    const currQMarks = document.getElementById('curr-q-marks');
    if (currQMarks) currQMarks.textContent = `${q.marks || 2} marks`;

    const currQChapter = document.getElementById('curr-q-chapter');
    if (currQChapter) {
      const chName = q.chapter_name || this.getChapterName(q.chapter_code);
      const baseLabel = chName ? `${q.section_group} · ${chName}` : q.section_group;
      currQChapter.textContent = (q.case_group_total > 1)
        ? `${baseLabel} · Case Q${q.case_group_index}/${q.case_group_total}`
        : baseLabel;
    }

    const currQSource = document.getElementById('curr-q-source');
    if (currQSource) currQSource.textContent = q.source_tag || 'ICAI BoS Module';

    // Case Study Scenario Banner (always expanded by default)
    const caseBox = document.getElementById('exam-case-box');
    const caseText = document.getElementById('exam-case-text');
    if (caseBox) {
      if (q.is_case_study && q.case_scenario) {
        caseBox.style.display = 'block';
        caseBox.classList.remove('collapsed');
        if (caseText) caseText.innerHTML = this.formatMCQText(q.case_scenario);
      } else {
        caseBox.style.display = 'none';
      }
    }

    const qText = document.getElementById('curr-q-text');
    if (qText) qText.innerHTML = this.formatMCQText(q.question, { mode: 'question' });

    // Render accessible Radio Options
    const userSelected = this.mockExam.userResponses[q.id] || null;
    const opts = [
      { k: 'A', text: q.option_a },
      { k: 'B', text: q.option_b },
      { k: 'C', text: q.option_c },
      { k: 'D', text: q.option_d }
    ];

    const container = document.getElementById('curr-options-container');
    if (container) {
      container.innerHTML = opts.map(o => `
        <div class="option-item ${userSelected === o.k ? 'selected' : ''}" id="mock-opt-${o.k}" role="radio" aria-checked="${userSelected === o.k ? 'true' : 'false'}" tabindex="0" onclick="app.selectMockOption('${o.k}')" onkeydown="app.handleOptionKeydown(event, 'mock', '${o.k}')">
          <div class="option-letter" aria-hidden="true">${o.k}</div>
          <div class="option-label">${this.formatMCQText(o.text, { mode: 'option' })}</div>
        </div>
      `).join('');
    }

    // Star icon state
    const starBtn = document.getElementById('curr-q-star-btn');
    if (starBtn) {
      const isBm = this.bookmarkedList.some(b => b.id === q.id);
      starBtn.classList.toggle('active', isBm);
    }

    const prevBtn = document.getElementById('btn-prev-q');
    if (prevBtn) prevBtn.disabled = this.mockExam.currentIndex === 0;

    this.updatePaletteActiveButton();
    if (typeof this.syncExamSetLock === 'function') this.syncExamSetLock();
  },

  selectMockOption(letter) {
    const q = this.mockExam.questions[this.mockExam.currentIndex];
    this.mockExam.userResponses[q.id] = letter;

    document.querySelectorAll('#curr-options-container .option-item').forEach(el => {
      el.classList.remove('selected');
      el.setAttribute('aria-checked', 'false');
    });

    const target = document.getElementById(`mock-opt-${letter}`);
    if (target) {
      target.classList.add('selected');
      target.setAttribute('aria-checked', 'true');
    }
  },

  saveAndNext() {
    const q = this.mockExam.questions[this.mockExam.currentIndex];
    const ans = this.mockExam.userResponses[q.id];

    if (ans) {
      this.mockExam.statuses[this.mockExam.currentIndex] = 'answered';
    } else {
      if (this.mockExam.statuses[this.mockExam.currentIndex] !== 'marked-review') {
        this.mockExam.statuses[this.mockExam.currentIndex] = 'not-answered';
      }
    }

    this.advanceToNextQuestion();
  },

  markForReviewAndNext() {
    const q = this.mockExam.questions[this.mockExam.currentIndex];
    const ans = this.mockExam.userResponses[q.id];

    if (ans) {
      this.mockExam.statuses[this.mockExam.currentIndex] = 'answered-marked';
    } else {
      this.mockExam.statuses[this.mockExam.currentIndex] = 'marked-review';
    }

    this.advanceToNextQuestion();
  },

  clearCurrentResponse() {
    const q = this.mockExam.questions[this.mockExam.currentIndex];
    delete this.mockExam.userResponses[q.id];

    this.mockExam.statuses[this.mockExam.currentIndex] = 'not-answered';

    document.querySelectorAll('#curr-options-container .option-item').forEach(el => {
      el.classList.remove('selected');
    });

    this.renderQuestionPalette();
    this.updatePaletteSummary();
  },

  advanceToNextQuestion() {
    this.renderQuestionPalette();
    this.updatePaletteSummary();
    this.saveMockDraft();

    if (this.mockExam.currentIndex < this.mockExam.questions.length - 1) {
      this.mockExam.currentIndex++;
      if (this.mockExam.statuses[this.mockExam.currentIndex] === 'not-visited') {
        this.mockExam.statuses[this.mockExam.currentIndex] = 'not-answered';
      }
      this.renderCurrentMockQuestion();
    } else {
      this.showToast("Reached last question. Submit when ready.", 'info');
    }
  },

  prevQuestion() {
    if (this.mockExam.currentIndex > 0) {
      this.mockExam.currentIndex--;
      this.renderCurrentMockQuestion();
    }
  },

  navigateToQuestion(index) {
    if (index >= 0 && index < this.mockExam.questions.length) {
      const prevIdx = this.mockExam.currentIndex;
      this.mockExam.currentIndex = index;
      const statusChanged = this.mockExam.statuses[index] === 'not-visited';
      if (statusChanged) {
        this.mockExam.statuses[index] = 'not-answered';
      }
      this.renderCurrentMockQuestion();
      if (statusChanged) {
        this._syncPaletteButton(prevIdx);
        this._syncPaletteButton(index);
        this.updatePaletteSummary();
      } else {
        this.updatePaletteActiveButton();
      }
      if (window.innerWidth <= 960) {
        this.toggleMobilePalette(true);
      }
    }
  },

  _syncPaletteButton(idx) {
    const btn = document.querySelector(`#palette-grid-buttons .palette-btn[data-q-idx="${idx}"]`);
    if (!btn) return;
    const status = this.mockExam.statuses[idx] || 'not-visited';
    const isCurrent = idx === this.mockExam.currentIndex;
    btn.className = `palette-btn ${status}${isCurrent ? ' current-active' : ''}`;
    btn.setAttribute('aria-label', getPaletteAriaLabel(idx + 1, status, isCurrent));
    if (isCurrent) btn.setAttribute('aria-current', 'step');
    else btn.removeAttribute('aria-current');
  },

  toggleMobilePalette(forceClose = false) {
    const sidebar = document.getElementById('exam-palette-sidebar') || document.querySelector('.exam-sidebar');
    const backdrop = document.getElementById('palette-drawer-backdrop');
    const toggleBtn = document.getElementById('btn-mobile-palette-toggle');
    if (!sidebar) return;

    const shouldClose = forceClose || sidebar.classList.contains('mobile-open');
    if (shouldClose) {
      sidebar.classList.remove('mobile-open');
      sidebar.removeAttribute('aria-modal');
      if (backdrop) backdrop.classList.remove('mobile-open');
      document.body.classList.remove('drawer-open-lock');
      if (toggleBtn) {
        toggleBtn.setAttribute('aria-expanded', 'false');
        if (this._paletteReturnFocus) {
          this._paletteReturnFocus = false;
          try { toggleBtn.focus(); } catch (e) {}
        }
      }
    } else {
      sidebar.classList.add('mobile-open');
      sidebar.setAttribute('aria-modal', 'true');
      if (backdrop) backdrop.classList.add('mobile-open');
      document.body.classList.add('drawer-open-lock');
      if (toggleBtn) toggleBtn.setAttribute('aria-expanded', 'true');
      this._paletteReturnFocus = true;
      setTimeout(() => {
        sidebar.querySelector('.palette-btn.current-active, .sidebar-close-btn')?.focus();
      }, 30);
      if (!this._paletteEscBound) {
        this._paletteEscBound = true;
        window.addEventListener('keydown', (e) => {
          if (e.key === 'Escape') {
            const sb = document.getElementById('exam-palette-sidebar');
            if (sb && sb.classList.contains('mobile-open')) {
              e.preventDefault();
              this.toggleMobilePalette(true);
            }
          }
        });
      }
    }
  },

  toggleCaseScenario(elementId = 'exam-case-box') {
    const box = document.getElementById(elementId);
    if (!box) return;
    const collapsed = box.classList.toggle('collapsed');
    const hdr = box.querySelector('.case-scenario-header');
    if (hdr) hdr.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
  },

  renderQuestionPalette() {
    const grid = document.getElementById('palette-grid-buttons');
    if (!grid) return;

    const filter = this.mockExam.currentSectionFilter;

    grid.innerHTML = this.mockExam.questions.map((q, idx) => {
      const sg = String(q.section_group || '').trim();
      const inSec = filter === 'all'
        || (filter === 'Part II' && /^Part\s*II\b/i.test(sg))
        || (filter === 'Part I' && /^Part\s*I\b/i.test(sg) && !/^Part\s*II\b/i.test(sg));
      if (!inSec) {
        return '';
      }

      const status = this.mockExam.statuses[idx] || 'not-visited';
      const isCurrent = idx === this.mockExam.currentIndex;
      return renderPaletteButtonHtml(idx, status, isCurrent, `app.navigateToQuestion(${idx})`);
    }).join('');
    grid.onkeydown = (e) => this._handlePaletteArrowNav(e, grid);
  },

  updatePaletteActiveButton() {
    const allBtns = document.querySelectorAll('#palette-grid-buttons .palette-btn');
    allBtns.forEach((btn) => {
      const qIdx = Number(btn.getAttribute('data-q-idx'));
      const isCurrent = qIdx === this.mockExam.currentIndex;
      const status = this.mockExam.statuses[qIdx] || 'not-visited';
      btn.classList.toggle('current-active', isCurrent);
      btn.setAttribute('aria-label', getPaletteAriaLabel(qIdx + 1, status, isCurrent));
      if (isCurrent) btn.setAttribute('aria-current', 'step');
      else btn.removeAttribute('aria-current');
    });
  },

  updatePaletteSummary() {
    const stats = summarizePalette(this.mockExam.statuses);
    const summaryBox = document.getElementById('palette-count-summary');
    if (summaryBox) {
      summaryBox.textContent = `${stats.answeredTotal}/${stats.total}`;
    }
    const map = {
      'legend-answered': `Answered (${stats.answered})`,
      'legend-not-answered': `Not Answered (${stats.notAnswered})`,
      'legend-marked': `Marked (${stats.markedReview})`,
      'legend-not-visited': `Not Visited (${stats.notVisited})`,
      'legend-answered-marked': `Answered & Marked (${stats.answeredMarked})`,
    };
    Object.entries(map).forEach(([id, txt]) => {
      const el = document.getElementById(id);
      if (el) el.textContent = txt;
    });
    const mobileBadge = document.getElementById('mobile-palette-badge');
    if (mobileBadge) {
      mobileBadge.textContent = `${stats.answeredTotal}/${stats.total}`;
    }
  },

  confirmSubmitModal() {
    const total = this.mockExam.questions.length;
    let answered = 0;
    this.mockExam.statuses.forEach(s => {
      if (s === 'answered' || s === 'answered-marked') answered++;
    });
    const unattempted = total - answered;

    const totalEl = document.getElementById('modal-total-count');
    const ansEl = document.getElementById('modal-answered-count');
    const unansEl = document.getElementById('modal-unanswered-count');
    const revEl = document.getElementById('modal-review-count');

    if (totalEl) totalEl.textContent = total;
    if (ansEl) ansEl.textContent = answered;
    if (unansEl) unansEl.textContent = unattempted;
    if (revEl) {
      const reviewCount = this.mockExam.statuses.filter(s => s === 'marked-review' || s === 'answered-marked').length;
      revEl.textContent = reviewCount;
    }

    const modal = document.getElementById('submit-confirm-modal');
    if (modal) modal.classList.add('active');
  },

  closeSubmitModal() {
    const modal = document.getElementById('submit-confirm-modal');
    if (modal) modal.classList.remove('active');
  },

  async executeSubmitTest() {
    this.closeSubmitModal();
    clearInterval(this.mockExam.timerInterval);
    this.mockExam.active = false;

    const timeSpent = Math.max(1, Math.floor((Date.now() - this.mockExam.startTime) / 1000));

    // Send complete questions list with user selected keys and presented options
    const letters = ['A', 'B', 'C', 'D'];
    const opaqueResponses = {};
    this.mockExam.questions.forEach(q => {
      const selLetter = this.mockExam.userResponses[q.id];
      if (selLetter) {
        const idx = letters.indexOf(selLetter);
        opaqueResponses[q.id] = (q.options && idx >= 0 && q.options[idx]) ? q.options[idx].id : selLetter;
      }
    });
    const payload = {
      session_id: this.mockExam.sessionId,
      mode: this.currentMockMode,
      time_taken_seconds: timeSpent,
      tab_switches: this.mockExam.tabSwitches || 0,
      responses: opaqueResponses,
    };

    payload.client_event_id = this._genClientEventId();
    let submitToast = null;
    try {
      this.setSaveStatus('saving', 'Saving...');
      submitToast = this.showToast("Submitting and calculating score...", 'info', { persist: true });
      const res = await this.apiFetch('/api/submit-test', {
        method: 'POST',
        body: payload
      });
      const data = res.ok ? await res.json() : await res.json().catch(() => ({}));

      if (res.ok && data.success) {
        this.setSaveStatus('saved', 'Saved ✓');
        this.mockExam.active = false;
        this.syncExamSetLock();
        try { localStorage.removeItem('pl_mock_draft_v1'); } catch (e) {}
        this.lastResult = data.result;
        this.renderTestResult();
        this.showTab('result');
        this.fetchStats();
        this.fetchQuestionBankCoverage();
      } else {
        this.setSaveStatus('retrying', 'Failed — retrying...');
        const q = this._getSaveQueue();
        q.push({ url: '/api/submit-test', body: payload, ts: Date.now() });
        this._setSaveQueue(q);
        this.showToast(data.error || "Submission failed — queued for retry", 'error');
      }
    } catch (err) {
      console.error(err);
      this.setSaveStatus('retrying', 'Failed — retrying...');
      const q = this._getSaveQueue();
      q.push({ url: '/api/submit-test', body: payload, ts: Date.now() });
      this._setSaveQueue(q);
      this.showToast("Network error — saved locally & retrying", 'error');
    } finally {
      if (submitToast && typeof submitToast.remove === 'function') submitToast.remove();
    }
  },

  // =========================================================================
  // Test Results Review (Evaluated Across TOTAL Exam Questions)
  // =========================================================================

  renderTestResult() {
    if (!this.lastResult) return;
    if (this.mockExam) this.mockExam.active = false;
    if (typeof this.syncExamSetLock === 'function') this.syncExamSetLock();
    const r = this.lastResult;

    const statusCard = document.getElementById('result-status-card');
    const title = document.getElementById('res-status-title');
    const subtitle = document.getElementById('res-status-subtitle');

    if (r.passed) {
      if (statusCard) statusCard.className = 'result-header-card passed';
      if (title) title.textContent = "QUALIFIED (PASSED)";
      if (subtitle) subtitle.textContent = "You met the mandatory 50% passing threshold across the complete examination.";
    } else {
      if (statusCard) statusCard.className = 'result-header-card failed';
      if (title) title.textContent = "NEEDS REVISION (BELOW 50%)";
      if (subtitle) subtitle.textContent = "Score is below the 50% cutoff computed across total questions. Review incorrect and skipped items below.";
    }

    const scoreDisp = document.getElementById('res-score-display');
    if (scoreDisp) scoreDisp.textContent = `${r.score} / ${r.max_marks} Marks`;

    const percentEl = document.getElementById('res-val-percent');
    if (percentEl) percentEl.textContent = `${r.percentage}%`;

    const totalQEl = document.getElementById('res-val-total-q');
    if (totalQEl) totalQEl.textContent = `${r.total_questions}`;

    const attemptedEl = document.getElementById('res-val-attempted');
    if (attemptedEl) attemptedEl.textContent = `${r.attempted}`;

    const unattemptedEl = document.getElementById('res-val-unattempted');
    if (unattemptedEl) unattemptedEl.textContent = `${r.unattempted}`;

    const correctEl = document.getElementById('res-val-correct');
    if (correctEl) correctEl.textContent = `${r.correct}`;

    const incorrectEl = document.getElementById('res-val-incorrect');
    if (incorrectEl) incorrectEl.textContent = `${r.incorrect}`;

    const mins = Math.floor((r.time_taken_seconds || 0) / 60);
    const secs = (r.time_taken_seconds || 0) % 60;
    const timeEl = document.getElementById('res-val-time');
    if (timeEl) timeEl.textContent = `${mins}m ${secs}s`;

    // Sectional breakdown
    if (r.sectional_breakdown) {
      const p1 = r.sectional_breakdown.part1;
      const p2 = r.sectional_breakdown.part2;

      const p1Label = document.getElementById('res-sec1-label');
      const p1Badge = document.getElementById('res-sec1-badge');
      const p1Bar = document.getElementById('res-sec1-bar');

      const p2Label = document.getElementById('res-sec2-label');
      const p2Badge = document.getElementById('res-sec2-badge');
      const p2Bar = document.getElementById('res-sec2-bar');

      if (this.currentSet === 'A') {
        if (p1Label) p1Label.textContent = "Part I: Corporate Laws (70 Marks)";
        if (p2Label) p2Label.textContent = "Part II: Economic Laws (30 Marks)";
      } else if (this.currentSet === 'B') {
        if (p1Label) p1Label.textContent = "Part I: Strategic Cost Management (50 Marks)";
        if (p2Label) p2Label.textContent = "Part II: Strategic Performance Mgmt (50 Marks)";
      } else {
        const activeSubj = window.plSubjectCtx?.getSubject?.();
        if (p1Label) p1Label.textContent = activeSubj?.name || "Section I";
        if (p2Label) p2Label.textContent = "Additional Questions";
      }

      if (p1Badge) p1Badge.textContent = `${p1.score} / ${p1.max_marks} (${p1.percentage}%)`;
      if (p1Bar) p1Bar.style.width = `${Math.min(100, p1.percentage)}%`;

      if (p2Badge) p2Badge.textContent = `${p2.score} / ${p2.max_marks} (${p2.percentage}%)`;
      if (p2Bar) p2Bar.style.width = `${Math.min(100, p2.percentage)}%`;
    }

    // Filter counts
    const fAll = document.getElementById('rev-filter-all');
    if (fAll) fAll.textContent = (r.questions || []).length;

    const fCorrect = document.getElementById('rev-filter-correct');
    if (fCorrect) fCorrect.textContent = r.correct;

    const fIncorrect = document.getElementById('rev-filter-incorrect');
    if (fIncorrect) fIncorrect.textContent = r.incorrect;

    const fUnattempted = document.getElementById('rev-filter-unattempted');
    if (fUnattempted) fUnattempted.textContent = r.unattempted;

    this.filterReview('all');

    // Per-chapter timing analytics
    const timingHost = document.getElementById('res-chapter-timing');
    if (timingHost) {
      const qt = (this.mockExam && this.mockExam.questionTimes) || {};
      const byChap = {};
      (r.questions || []).forEach((q) => {
        const sec = Number(qt[q.id] || 0);
        const chObj = (this.chapters || []).find(ch => ch.code === q.chapter_code);
        const chLabel = q.chapter_name || (chObj && chObj.name) || q.topic || 'General';
        if (!byChap[chLabel]) byChap[chLabel] = { count: 0, seconds: 0 };
        byChap[chLabel].count += 1;
        byChap[chLabel].seconds += sec;
      });
      const rows = Object.entries(byChap).filter(([, v]) => v.seconds > 0);
      if (rows.length > 0) {
        timingHost.style.display = 'block';
        timingHost.innerHTML = `
          <div style="font-weight:700;margin-bottom:10px;">Per-Chapter Timing Breakdown</div>
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:8px;">
            ${rows.map(([name, st]) => {
              const avg = Math.round(st.seconds / Math.max(1, st.count));
              return `<div style="padding:8px 10px;border:1px solid var(--ds-border);border-radius:var(--rad-sm);display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:13px;">
                <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${name} (${st.count}Q)</span>
                <strong>${st.seconds}s (${avg}s/Q)</strong>
              </div>`;
            }).join('')}
          </div>`;
      } else {
        timingHost.style.display = 'none';
      }
    }
  },

  filterReview(filterType) {
    if (!this.lastResult || !this.lastResult.questions) return;
    const all = this.lastResult.questions;

    ['all', 'correct', 'incorrect', 'unattempted'].forEach(t => {
      const btn = document.getElementById(`btn-rev-${t}`);
      if (btn) btn.classList.toggle('active', t === filterType);
    });

    let filtered = all;
    if (filterType === 'correct') {
      filtered = all.filter(q => q.is_attempted && q.is_correct);
    } else if (filterType === 'incorrect') {
      filtered = all.filter(q => q.is_attempted && !q.is_correct);
    } else if (filterType === 'unattempted') {
      filtered = all.filter(q => !q.is_attempted);
    }

    this.renderReviewQuestions(filtered);
  },

  renderReviewQuestions(questionsList) {
    const container = document.getElementById('review-questions-list');
    if (!container) return;

    if (!questionsList || questionsList.length === 0) {
      container.innerHTML = `<div class="card" style="text-align: center; color: var(--text-muted); padding: 3rem;">No questions in this filter view.</div>`;
      return;
    }

    container.innerHTML = questionsList.map((q, idx) => {
      let badgeStatus = '';
      if (q.is_attempted) {
        if (q.is_correct) {
          badgeStatus = `<span class="review-badge-status correct">Correct (+${q.marks_awarded || 2} Marks)</span>`;
        } else {
          badgeStatus = `<span class="review-badge-status incorrect">Incorrect (Selected Option ${q.selected_option})</span>`;
        }
      } else {
        badgeStatus = `<span class="review-badge-status unattempted">Unattempted (0 Marks)</span>`;
      }

      const opts = [
        { k: 'A', text: q.option_a },
        { k: 'B', text: q.option_b },
        { k: 'C', text: q.option_c },
        { k: 'D', text: q.option_d }
      ];

      const optsHtml = opts.map(o => {
        const isCorrect = (o.k === q.correct_option);
        const isUserPick = (q.is_attempted && o.k === q.selected_option);

        let optClass = 'review-neutral';
        let badgeHtml = '';

        if (isUserPick && isCorrect) {
          optClass = 'review-correct';
          badgeHtml = `<span class="badge success" style="margin-left: auto;">Your Selection (Correct)</span>`;
        } else if (isUserPick && !isCorrect) {
          optClass = 'review-user-wrong';
          badgeHtml = `<span class="badge danger" style="margin-left: auto;">Your Selection (Incorrect)</span>`;
        } else if (!isUserPick && isCorrect) {
          optClass = 'review-correct';
          badgeHtml = `<span class="badge success" style="margin-left: auto;">Correct Answer</span>`;
        }

        return `
          <div class="option-item ${optClass}">
            <div class="option-letter">${o.k}</div>
            <div class="option-label">${this.formatMCQText(o.text)}</div>
            ${badgeHtml}
          </div>
        `;
      }).join('');

      const revChLabel = q.chapter_name || this.getChapterName(q.chapter_code, q.topic || '');

      return `
        <div class="review-question-card">
          <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.75rem; flex-wrap: wrap; gap: 0.5rem;">
            <div>
              ${badgeStatus}
              ${revChLabel ? `<span class="badge primary">${revChLabel}</span>` : ''}
              <span class="badge">${q.source_tag || 'ICAI BoS Module'}</span>
            </div>
            <div style="display:flex;align-items:center;gap:6px;">
              <span class="badge">${q.section_group || ''}</span>
              <button type="button" class="btn btn-ghost btn-sm" onclick="plFeatures.openReportModal(${q.id})">Report issue</button>
            </div>
          </div>

          <div class="mcq-review-stem" style="display:flex;align-items:flex-start;gap:6px;">
            <span style="flex-shrink:0;font-weight:700;">${q.q_index || (idx + 1)}.</span>
            <div style="min-width:0;flex:1;">${this.formatMCQText(q.question, { mode: 'question' })}</div>
          </div>

          <div class="options-container" style="margin-bottom: 1.25rem;">
            ${optsHtml}
          </div>

          <div class="explanation-box">
            <h6>Official Legal &amp; Conceptual Rationale</h6>
            <div class="mcq-prose" style="font-size: 0.92rem; line-height: 1.6; margin-bottom: 0.5rem; color: var(--text-main);">${this.formatMCQText(q.explanation) || 'Refer to the statutory module for standard guidance.'}</div>
            ${q.section_ref ? `<div style="font-size: 0.85rem; color: var(--ds-bronze); font-weight: 600;">Statutory Provision: ${this.formatMCQText(q.section_ref, { mode: 'inline' })}</div>` : ''}
            ${q.exam_tip ? `<div class="exam-trap-box" style="margin-top: 0.5rem;"><span><strong>Exam Trap:</strong> ${this.formatMCQText(stripLeadingLabel(q.exam_tip, [/^Exam Trap(?:\s*\([^)]+\))?\s*:\s*/i, /^Trap Alert\s*:\s*/i]), { mode: 'inline' })}</span></div>` : ''}
          </div>
        </div>
      `;
    }).join('');
  },

  async toggleBookmark(mcqId) {
    try {
      const res = await this.apiFetch('/api/bookmark', {
        method: 'POST',
        body: { mcq_id: mcqId }
      });
      const data = await res.json();
      if (data.success) {
        this.showToast(data.is_bookmarked ? "Added to Starred" : "Removed from Starred", 'info');
        await this.fetchBookmarks();
        if (this.mockExam.active && this.activeTab === 'mock') {
          const starBtn = document.getElementById('curr-q-star-btn');
          if (starBtn) starBtn.classList.toggle('active', data.is_bookmarked === 1);
        }
        if (this.activeTab === 'mistakes' && this.currentMistakeFilter === 'starred') {
          this.filterMistakes('starred');
        }
      }
    } catch (err) {
      console.error(err);
      this.showToast("Failed to toggle bookmark", 'error');
    }
  },

  // =========================================================================
  // Question Studio & Research Ingestion Audit
  // =========================================================================

  openResearchModal() {
    const modal = document.getElementById('research-ingest-modal');
    if (modal) modal.classList.add('active');
  },

  closeResearchModal() {
    const modal = document.getElementById('research-ingest-modal');
    if (modal) modal.classList.remove('active');
  },

  async loadResearchLogs() {
    const container = document.getElementById('research-log-table-body');
    if (!container) return;

    try {
      const res = await this.apiFetch(`/api/research/logs?${this.subjectQueryParam()}`);
      const data = await res.json();
      if (data.success && data.data.length > 0) {
        container.innerHTML = data.data.map(r => `
          <tr>
            <td><strong>${r.source_name}</strong><br><small style="color: var(--text-dim);">${r.author_or_channel || 'Anonymous'}</small></td>
            <td><span class="badge primary">${r.source_type}</span></td>
            <td>${r.questions_extracted || 0} Qs</td>
            <td style="font-size: 0.85rem; color: var(--text-muted);">${r.key_findings}</td>
          </tr>
        `).join('');
      } else {
        container.innerHTML = `<tr><td colspan="4" style="text-align: center; color: var(--text-muted); padding: 2rem;">No research provenance records found.</td></tr>`;
      }
    } catch (err) {
      console.error("Error loading research logs:", err);
    }
  },

  async loadQBQuestions() {
    const tableBody = document.getElementById('qb-table-body');
    if (!tableBody) return;

    try {
      const res = await this.apiFetch(`/api/mcqs?${this.subjectQueryParam()}&limit=50`);
      const data = await res.json();
      if (data.success) {
        this.qbQuestions = data.data;
        this.renderQBTable(this.qbQuestions);
      }
    } catch (err) {
      console.error(err);
    }
  },

  filterQBTable() {
    const search = (document.getElementById('qb-search-input')?.value || '').toLowerCase();
    const filtered = this.qbQuestions.filter(q => {
      const qText = (q.question || '').toLowerCase();
      const topicText = (q.topic || '').toLowerCase();
      return qText.includes(search) || topicText.includes(search);
    });
    this.renderQBTable(filtered);
  },

  renderQBTable(questions) {
    const tableBody = document.getElementById('qb-table-body');
    if (!tableBody) return;

    if (!questions || questions.length === 0) {
      tableBody.innerHTML = `<tr><td colspan="5" style="text-align: center; color: var(--text-muted); padding: 2rem;">No questions match this filter.</td></tr>`;
      return;
    }

    tableBody.innerHTML = questions.map(q => `
      <tr>
        <td><span class="badge primary">${q.chapter_code}</span></td>
        <td style="max-width: 380px;">
          <div style="font-size: 0.92rem; font-weight: 500; margin-bottom: 0.25rem;">${this.formatMCQText(q.question)}</div>
          <small style="color: var(--text-dim);">${q.topic || ''}</small>
        </td>
        <td><span class="badge">${q.source_tag || 'ICAI'}</span></td>
        <td><strong style="color: var(--ds-success); font-weight: 700;">Option ${q.correct_option}</strong></td>
        <td>
          <button class="btn btn-secondary btn-sm" onclick="app.deleteMCQ(${q.id})" style="color: var(--ds-danger);">Delete</button>
        </td>
      </tr>
    `).join('');
  },

  async deleteMCQ(id) {
    if (!confirm("Are you sure you want to delete this question?")) return;
    try {
      const res = await this.apiFetch(`/api/mcq?id=${id}`, { method: 'DELETE' });
      const data = await res.json();
      if (data.success) {
        this.showToast("Question deleted", 'info');
        this.fetchStats();
        this.loadQBQuestions();
      }
    } catch (err) {
      console.error(err);
    }
  },

  // =========================================================================
  // MCQ Text Formatting Utility
  // =========================================================================

  formatMCQText(text, opts = {}) {
    return formatAcademicContent(text, opts);
  },

  // Toast Notification System
  showToast(message, type = 'info', opts = {}) {
    const container = document.getElementById('toast-container');
    if (!container) return null;

    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.textContent = message;

    container.appendChild(toast);

    if (!opts || !opts.persist) {
      setTimeout(() => {
        toast.style.animation = 'toastOut 0.3s forwards';
        setTimeout(() => toast.remove(), 300);
      }, 3200);
    }
    return toast;
  }
};
window.app = app;

// Global Bootstrapper
document.addEventListener('DOMContentLoaded', () => {
  app.init();
});
