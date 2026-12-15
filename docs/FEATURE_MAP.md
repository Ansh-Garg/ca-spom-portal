# PrepLedger Flagship Feature Map

Every shipped feature maps to a real backend input, a visible user benefit, and automated test coverage.

| Feature | Backend / Domain | UI Entry Point | Verification |
| :--- | :--- | :--- | :--- |
| **FSRS-style Memory Model** | `app/domain/memory.py`, `question_state` (Migration `005`) | Dashboard Today Plan & Review Queue | `tests/test_unit_domain.py` (`test_memory_model_properties_and_simulator`) |
| **Today's Plan & Exam-Day Mode** | `GET /api/v1/today`, `app/domain/diagnosis.py` | Dashboard `Today's Plan` card + `"Start Today's Session"` | `tests/test_unit_domain.py` + API check |
| **Next Session Queue** | `GET /api/v1/session/next` | `"Start Today's Session"` | API & DB query check |
| **Post-Mock Deep Analytics** | `GET /api/v1/mock/analytics/<id>` (IDOR-safe) | Mock Review / `plFeatures.openMockAnalytics(id)` | `database.get_mock_analytics` |
| **Unified Review Queue** | `GET /api/v1/review/queue` | Dashboard `Review Queue` button & `Ctrl/Cmd+K` | API & DB query check |
| **Private Searchable & Exportable Notes** | `GET/POST/DELETE /api/v1/notes`, `user_notes` | Dashboard `My Notes` button & `Ctrl/Cmd+K` | API & `delete_user_account` cleanup |
| **One-Page Print/PDF Revision Sheet** | `GET /api/v1/today`, `@media print` CSS | Dashboard `Revision Sheet` button & `Ctrl/Cmd+K` | `public/features.js` + `public/design-system.css` |
| **Command Palette (`Ctrl/Cmd+K`)** | Client-side palette | `Search (Ctrl+K)` button or `Ctrl/Cmd+K` | `public/features.js` |
| **High-Contrast Theme (WCAG AAA)** | `[data-theme="high-contrast"]` | Settings -> Preferences -> Theme | `public/design-system.css`, `public/index.html` |
| **Methodology, Review Status & Amendments** | `mcqs.review_status`, `POST /api/v1/admin/amendment` | Dashboard `Methodology` button | `docs/METHODOLOGY.md` |
| **Admin Item Analysis (`n >= 20`)** | `app/domain/item_analysis.py`, `GET /api/v1/admin/item-analysis` | Admin Panel -> `Item Analysis (n>=20)` | `tests/test_unit_domain.py` |
| **Offline Read-Only Handbook Cache** | `public/sw.js` (`prepledger-readonly-v1`) | Automatic for `/api/chapters` & `/api/handbook` | `public/sw.js` |
| **RBAC, Step-Up, TOTP & Audit Log** | `app/domain/permissions.py`, `app/domain/totp.py`, `admin_audit_log` | Separate `/admin` console (`404` for non-admins) | `tests/test_unit_domain.py`, `tests/test_auth_and_security.py` |
| **Server-Authoritative Scoring & Set Lock** | `create_server_mock_session`, `score_server_mock_session`, `check_server_drill_answer` | Locked Set header in `public/app.js` | `tests/test_auth_and_security.py`, `tests/test_e2e_v1.py` |
| **Linked Identities & Account Merge** | `identities`, `account_merges`, `/api/auth/identities/*` | Full-page Settings -> Sign-in Methods | `database.py` |
| **Full-Page Settings Redesign** | `/settings` SPA route | `plFeatures.openSettingsPage()` | `tests/test_ui_adaptive.py` |
| **Subscription Plans & Entitlements** | `plans`, `entitlements`, `can_user_access_feature()` | Settings -> Plan & Billing (`Free Plan`) | `docs/PAYWALL_PLAN.md` |
| **CA Final Subject Model & Switcher** | `exams`, `subjects`, `user_subjects`, `/api/v1/subjects/*`, `ENABLE_SUBJECT_MODEL` | Header Subject Switcher + 3-Step Onboarding + Progress/Plan Tabs | `scripts/migrations/apply_005_subject_model.py`, `scripts/check.py` |
