# PrepLedger Subscription & Paywall Plan (`docs/PAYWALL_PLAN.md`)

## Groundwork Implemented (Section 8)
- **Tables:** `plans` and `entitlements` (Migration `006_security_and_platform`), plus `users.plan_code` (default `'free'`).
- **Server-side check:** `database.can_user_access_feature(user_id, feature_key)` and `database.get_user_plan_and_entitlements(user_id)`.
- **Seeded `free` plan:** Includes `full_mocks_unlimited`, `advanced_analytics`, `revision_sheets`, and `adaptive_plan` (`enabled = 1`, `limit_value = NULL`).
- **Exposure:** Returned in `GET /api/v1/user/me` (`plan`, `entitlements`), displayed in Settings -> Plan & Billing, and assignable by admins via `POST /api/admin/plan/assign` (step-up required).

## Future Paywall Points (Nothing Gated Today)
1. **Free Tier:** Core practice drills, spaced repetition, handbook, and baseline mocks remain free forever.
2. **Potential Pro Tier:** Unlimited full-length 100M mocks (`full_mocks_unlimited` quota), deep post-mock analytics (`advanced_analytics`), and downloadable PDF revision packs (`revision_sheets`).
3. **Payment Integration (Future):** Add Razorpay/Stripe webhook handler updating `users.plan_code` and `admin_audit_log` without touching domain scoring or attempt tables.
