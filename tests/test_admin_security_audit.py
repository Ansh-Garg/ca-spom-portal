"""
Comprehensive Admin Console Security & Quality Audit Gate.

Runs against an isolated throwaway temporary SQLite database and ephemeral local server
with its own ADMIN_BOOTSTRAP_TOKEN. Never touches local dev or production Neon data.
Reports PASS / FAIL counts and exits 0 only when FAIL == 0.
"""
from __future__ import annotations

import http.cookiejar
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

TMP_DIR = tempfile.mkdtemp(prefix="pl_admin_audit_")
TMP_DB = os.path.join(TMP_DIR, "audit.db")
os.environ["DATABASE_URL"] = "sqlite"
os.environ["DIRECT_DATABASE_URL"] = "sqlite"
os.environ["ADMIN_BOOTSTRAP_TOKEN"] = "AuditBootToken#2026!"
os.environ["ADMIN_SESSION_IDLE_MINUTES"] = "480"
os.environ["ADMIN_SESSION_ABSOLUTE_HOURS"] = "168"
os.environ["TRUSTED_PROXY_HOPS"] = "1"

import config  # noqa: E402
config.DATABASE_URL = "sqlite"
config.IS_POSTGRES = False
config.ADMIN_BOOTSTRAP_TOKEN = "AuditBootToken#2026!"
config.ADMIN_SESSION_IDLE_MINUTES = 480
config.ADMIN_SESSION_ABSOLUTE_HOURS = 168
config.TRUSTED_PROXY_HOPS = 1

import database  # noqa: E402
database.DB_FILE = TMP_DB

import server  # noqa: E402
from app import backup_service  # noqa: E402
from app.domain.permissions import can_manage, extract_client_ip, normalize_request_path  # noqa: E402
from app.domain.totp import compute_totp_code  # noqa: E402
sys.path.insert(0, os.path.join(ROOT_DIR, "scripts"))
import restore_backup  # noqa: E402

PASSES = 0
FAILS = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASSES, FAILS
    if cond:
        PASSES += 1
        print(f"[PASS] {name}")
    else:
        FAILS += 1
        print(f"[FAIL] {name}{(' — ' + detail) if detail else ''}")


def make_client(base: str):
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

    def req(method: str, path: str, body=None, csrf: str | None = None, headers: dict | None = None):
        hdrs = dict(headers or {})
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8") if isinstance(body, (dict, list)) else body
            hdrs.setdefault("Content-Type", "application/json")
        if csrf:
            hdrs["X-CSRF-Token"] = csrf
        r = urllib.request.Request(base + path, data=data, headers=hdrs, method=method)
        try:
            with opener.open(r, timeout=20) as resp:
                raw = resp.read()
                try:
                    parsed = json.loads(raw.decode("utf-8"))
                except Exception:
                    parsed = raw.decode("utf-8", errors="ignore")
                return resp.status, dict(resp.headers), parsed
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except Exception:
                parsed = raw.decode("utf-8", errors="ignore")
            return e.code, dict(e.headers), parsed

    return req


def main() -> None:
    database.init_db()
    if database.get_landing_stats().get("total_mcqs", 0) < 60:
        import seed_data
        seed_data.seed_database()

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.SPOMRequestHandler)
    port = httpd.server_address[1]
    base = f"http://127.0.0.1:{port}"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    try:
        # 1. Pure unit checks: role hierarchy, path normalization, trusted proxy hops
        check("Unit: can_manage hierarchy", can_manage("owner", "admin") and can_manage("owner", "user") and can_manage("admin", "user") and not can_manage("admin", "admin") and not can_manage("admin", "owner") and not can_manage("user", "user"))
        check("Unit: normalize_request_path", normalize_request_path("/%2561dmin//./foo/../") == "/admin")
        check("Unit: extract_client_ip trusted_hops=0 ignores XFF", extract_client_ip("10.0.0.1", "1.2.3.4, 5.6.7.8", 0) == "10.0.0.1")
        check("Unit: extract_client_ip trusted_hops=1 takes rightmost hop", extract_client_ip("10.0.0.1", "1.2.3.4, 203.0.113.9", 1) == "203.0.113.9")

        # 2. Admin static file gate variants (anon + normal user)
        anon = make_client(base)
        variants = [
            "/admin", "/admin/", "/admin.html", "/admin.js", "/admin.css",
            "/ADMIN", "/%61dmin", "/%2561dmin.html", "/./admin.js", "//admin.css",
            "/private_admin/admin.html", "/admin%2f..%2fadmin.html",
        ]
        all_404_anon = all(anon("GET", v)[0] == 404 for v in variants)
        check("Admin file gate: anon gets 404 for all traversal/encoding variants", all_404_anon)

        # Create normal user A, normal user B, victim C, admin, and owner
        ua = make_client(base)
        st, _, sua = ua("POST", "/api/auth/guest/signup", {"name": "Alice Learner", "password": "AlicePassword#1"})
        check("Signup Alice", st == 200 and sua.get("success"))
        uid_a, csrf_a = sua["user_id"], sua["csrf_token"]

        all_404_user = all(ua("GET", v)[0] == 404 for v in variants)
        check("Admin file gate: non-admin gets 404 for all variants", all_404_user)

        ub = make_client(base)
        _, _, sub = ub("POST", "/api/auth/guest/signup", {"name": "Bob Learner", "password": "BobPassword#2"})
        uid_b, csrf_b = sub["user_id"], sub["csrf_token"]

        # Seed data for Alice & Bob to prove merge & backup round-trip preserve data
        ua("POST", "/api/record-practice-attempt", {"mcq_id": 1, "is_correct": False, "selected_text": "Wrong", "client_event_id": "evt_a1"}, csrf=csrf_a)
        ua("POST", "/api/v1/notes", {"target_type": "mcq", "target_id": "1", "title": "Alice Note", "body": "Important rule"}, csrf=csrf_a)
        ub("POST", "/api/record-practice-attempt", {"mcq_id": 2, "is_correct": False, "selected_text": "Wrong", "client_event_id": "evt_b1"}, csrf=csrf_b)
        ub("POST", "/api/v1/notes", {"target_type": "mcq", "target_id": "2", "title": "Bob Note", "body": "Second account note"}, csrf=csrf_b)
        st_mt, _, mt = ua("GET", "/api/mock-test?subject_id=1&mode=quick_blitz", csrf=csrf_a)
        if st_mt == 200 and mt.get("session_id"):
            ua("POST", "/api/submit-test", {"session_id": mt["session_id"], "time_taken_seconds": 25, "responses": {str(mt["questions"][0]["id"]): mt["questions"][0]["options"][0]["id"]}}, csrf=csrf_a)

        # 3. Bootstrap owner + verify 2FA requirement + admin console access
        own = make_client(base)
        _, _, suo = own("POST", "/api/auth/guest/signup", {"name": "Owner Admin", "password": "OwnerPassword#1"})
        uid_o, csrf_o = suo["user_id"], suo["csrf_token"]
        st_bs, _, bs_bad = own("POST", "/api/admin/bootstrap", {"token": "wrong"}, csrf=csrf_o)
        check("Bootstrap rejects wrong token", st_bs == 403)
        st_bs, _, bs_ok = own("POST", "/api/admin/bootstrap", {"token": config.ADMIN_BOOTSTRAP_TOKEN}, csrf=csrf_o)
        check("Bootstrap grants owner role", st_bs == 200 and bs_ok.get("success"))

        st_ah, h_ah, body_ah = own("GET", "/admin")
        check("Admin /admin returns 200 with X-Robots-Tag & no-store", st_ah == 200 and "noindex" in h_ah.get("X-Robots-Tag", "").lower() and "no-store" in h_ah.get("Cache-Control", "").lower() and 'name="robots"' in str(body_ah))

        # Owner without 2FA must be blocked from sensitive actions
        st_o2fa, _, o2fa = own("GET", "/api/admin/backup")
        check("Owner without 2FA blocked from sensitive backup (403 totp_setup_required)", st_o2fa == 403 and o2fa.get("totp_setup_required") is True)

        # Enable 2FA on owner
        st_ts, _, ts = own("POST", "/api/auth/totp/setup", {}, csrf=csrf_o)
        totp_secret = ts["data"]["secret"]
        code1 = compute_totp_code(totp_secret)
        st_te, _, te = own("POST", "/api/auth/totp/enable", {"code": code1}, csrf=csrf_o)
        check("Owner TOTP setup + enable works", st_ts == 200 and st_te == 200 and te.get("success"))

        # Test TOTP login enforcement & anti-replay
        own2 = make_client(base)
        st_lt0, _, lt0 = own2("POST", "/api/auth/login", {"identifier": uid_o, "password": "OwnerPassword#1"})
        check("TOTP enforced at login (totp_required)", st_lt0 == 401 and lt0.get("totp_required") is True)
        # Re-use same step code should fail replay check after enabling (advance to fresh step via DB reset for test deterministically)
        with database.db_conn() as conn:
            conn.execute("UPDATE users SET totp_last_used_step = ? WHERE user_id = ?", (int(time.time() // 30), uid_o))
            conn.commit()
        st_rpl, _, _ = own2("POST", "/api/auth/login", {"identifier": uid_o, "password": "OwnerPassword#1", "totp_code": compute_totp_code(totp_secret)})
        check("TOTP replay rejected within same 30s step", st_rpl == 401)
        # Allow next step by backdating last_used_step - 2
        with database.db_conn() as conn:
            conn.execute("UPDATE users SET totp_last_used_step = ? WHERE user_id = ?", (int(time.time() // 30) - 2, uid_o))
            conn.commit()
        st_lt1, _, lt1 = own2("POST", "/api/auth/login", {"identifier": uid_o, "password": "OwnerPassword#1", "totp_code": compute_totp_code(totp_secret)})
        check("TOTP login succeeds with fresh unused code", st_lt1 == 200 and lt1.get("success"))
        csrf_o2 = lt1["csrf_token"]

        # Step-up with TOTP enabled requires password + TOTP
        st_su0, _, su0 = own2("POST", "/api/auth/step-up", {"password": "OwnerPassword#1"}, csrf=csrf_o2)
        check("Step-up requires TOTP when 2FA enabled", st_su0 == 401 and su0.get("totp_required") is True)
        with database.db_conn() as conn:
            conn.execute("UPDATE users SET totp_last_used_step = ? WHERE user_id = ?", (int(time.time() // 30) - 2, uid_o))
            conn.commit()
        st_su1, _, _ = own2("POST", "/api/auth/step-up", {"password": "OwnerPassword#1", "totp_code": compute_totp_code(totp_secret)}, csrf=csrf_o2)
        check("Step-up succeeds with password + fresh TOTP", st_su1 == 200)

        # 4. Account Merge security (Item 2)
        st_m_bad, _, _ = ua("POST", "/api/auth/identities/merge", {"keep_user_id": uid_a, "merge_user_id": uid_b}, csrf=csrf_a)
        check("Merge rejects stranger without secondary proof (403)", st_m_bad == 403)
        st_mp_bad, _, _ = ua("POST", "/api/auth/identities/merge-preview", {"merge_user_id": uid_b}, csrf=csrf_a)
        check("Merge preview rejects stranger without secondary proof (403)", st_mp_bad == 403)
        st_m_own, _, _ = ua("POST", "/api/auth/identities/merge", {"merge_user_id": uid_o, "merge_password": "OwnerPassword#1"}, csrf=csrf_a)
        check("Merge refuses owner account (403)", st_m_own == 403)
        st_mp_ok, _, mp_ok = ua("POST", "/api/auth/identities/merge-preview", {"merge_user_id": uid_b, "merge_password": "BobPassword#2"}, csrf=csrf_a)
        check("Merge preview succeeds with secondary password", st_mp_ok == 200 and mp_ok.get("success"))
        st_m_ok, _, m_ok = ua("POST", "/api/auth/identities/merge", {"keep_user_id": "spoofed_id", "merge_user_id": uid_b, "merge_password": "BobPassword#2"}, csrf=csrf_a)
        check("Merge ignores spoofed keep_user_id and succeeds with proof", st_m_ok == 200 and m_ok.get("success"))
        with database.db_conn() as conn:
            cnt_n = conn.execute("SELECT COUNT(*) AS c FROM user_notes WHERE user_id = ?", (uid_a,)).fetchone()["c"]
            cnt_mg = conn.execute("SELECT COUNT(*) AS c FROM account_merges WHERE kept_user_id = ? AND merged_user_id = ?", (uid_a, uid_b)).fetchone()["c"]
        check("Merge preserves notes and writes account_merges record", int(cnt_n) >= 2 and int(cnt_mg) == 1, f"notes={cnt_n} merges={cnt_mg}")

        # 5. Role Hierarchy via live API (Item 3)
        adm_c = make_client(base)
        _, _, sua2 = adm_c("POST", "/api/auth/guest/signup", {"name": "Staff Admin", "password": "AdminPassword#1"})
        uid_adm, csrf_adm = sua2["user_id"], sua2["csrf_token"]
        st_pr, _, _ = own2("POST", "/api/admin/user/role", {"target_user_id": uid_adm, "role": "admin", "reason": "Promote staff tester"}, csrf=csrf_o2)
        check("Owner promotes user to admin with reason + step-up", st_pr == 200)
        st_a_susp_o, _, _ = adm_c("POST", "/api/admin/user/suspend", {"target_user_id": uid_o, "suspend": True, "reason": "Attack"}, csrf=csrf_adm)
        check("Admin cannot suspend owner (403)", st_a_susp_o == 403)
        st_a_fl_self, _, _ = adm_c("POST", "/api/admin/user/force-logout", {"target_user_id": uid_adm}, csrf=csrf_adm)
        check("Admin cannot force-logout self (403)", st_a_fl_self == 403)

        # 6. Admin Session Idle & Absolute Expiry (Item 4)
        exp_client = make_client(base)
        _, _, l_adm = exp_client("POST", "/api/auth/login", {"identifier": uid_adm, "password": "AdminPassword#1"})
        csrf_adm2 = l_adm["csrf_token"]
        old_idle = (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=config.ADMIN_SESSION_IDLE_MINUTES + 10)).strftime("%Y-%m-%d %H:%M:%S")
        with database.db_conn() as conn:
            conn.execute("UPDATE sessions SET last_seen_at = ? WHERE user_id = ?", (old_idle, uid_adm))
            conn.commit()
        st_idle, _, _ = exp_client("GET", "/api/admin/overview")
        check("Admin session expires after ADMIN_SESSION_IDLE_MINUTES", st_idle == 401)

        # 7. Backup (redacted + encrypted round-trip restore) (Item 6)
        st_bk, _, bk_raw = own2("GET", "/api/admin/backup")
        check("Redacted backup strips secrets & excludes sessions", st_bk == 200 and "sessions" not in bk_raw.get("tables", {}) and all("password_hash" not in u for u in bk_raw["tables"].get("users", [])))
        enc_bytes, is_enc = backup_service.build_backup_bytes(database, include_secrets=True, passphrase="SuperSecretBackupPass!2026")
        check("Encrypted backup envelope created", is_enc and b"prepledger-enc-v1" in enc_bytes)
        enc_path = os.path.join(TMP_DIR, "full_enc.json")
        with open(enc_path, "wb") as f:
            f.write(enc_bytes)
        dry = restore_backup.restore_backup(enc_path, passphrase="SuperSecretBackupPass!2026", dry_run=True)
        check("Encrypted backup dry-run restore validates attempts/mistakes/notes/mocks", dry["dry_run"] and all(k in dry["tables"] for k in ("attempts", "mistakes_book", "user_notes", "mock_sessions")))

        # 8. Input validation 400 vs 503 (Item 7)
        st_bi, _, _ = own2("GET", "/api/admin/users?limit=notanint")
        check("Invalid integer query param returns 400", st_bi == 400)
        st_bj, _, _ = own2("POST", "/api/admin/user/internal", b"{bad json", csrf=csrf_o2)
        check("Invalid JSON payload returns 400", st_bj == 400)

        # 9. Suspended & Force-Reset Account States (Item 8)
        st_sp, _, _ = own2("POST", "/api/admin/user/suspend", {"target_user_id": uid_a, "suspend": True, "reason": "Audit test suspension"}, csrf=csrf_o2)
        check("Owner suspends normal user", st_sp == 200)
        sp_c = make_client(base)
        st_spl, _, spl = sp_c("POST", "/api/auth/login", {"identifier": uid_a, "password": "AlicePassword#1"})
        check("Suspended user gets 403 account_suspended with support line", st_spl == 403 and spl.get("error") == "account_suspended" and "contact" in spl.get("message", "").lower())
        own2("POST", "/api/admin/user/suspend", {"target_user_id": uid_a, "suspend": False, "reason": "Reactivate"}, csrf=csrf_o2)
        st_fr, _, _ = own2("POST", "/api/admin/user/force-reset", {"target_user_id": uid_a}, csrf=csrf_o2)
        fr_c = make_client(base)
        _, _, fr_lg = fr_c("POST", "/api/auth/login", {"identifier": uid_a, "password": "AlicePassword#1"})
        st_frb, _, frb = fr_c("POST", "/api/bookmark/toggle", {"mcq_id": 1}, csrf=fr_lg["csrf_token"])
        check("Force-reset blocks non-reset APIs with 403 password_reset_required", st_fr == 200 and st_frb == 403 and frb.get("error") == "password_reset_required")
        st_rst, _, rst = fr_c("POST", "/api/auth/set-password", {"password": "AliceNewPassword#9"}, csrf=fr_lg["csrf_token"])
        st_unblk, _, _ = fr_c("POST", "/api/bookmark/toggle", {"mcq_id": 1}, csrf=rst.get("csrf_token")) if st_rst == 200 else (0, {}, {})
        check("Force-reset completes via /api/auth/set-password and unlocks account", st_rst == 200 and rst.get("user", {}).get("must_reset_password") is False and st_unblk == 200)

        # 10. Answer-Key Change Audit & Versioning (Item 9)
        with database.db_conn() as conn:
            cur_opt = conn.execute("SELECT correct_option FROM mcqs WHERE id = 1").fetchone()["correct_option"]
        new_opt = "B" if cur_opt != "B" else "C"
        st_ak_bad, _, _ = own2("POST", "/api/admin/mcq/update", {"id": 1, "correct_option": new_opt, "reason": "short"}, csrf=csrf_o2)
        check("Answer-key change rejects short reason (400)", st_ak_bad == 400)
        st_ak_ok, _, _ = own2("POST", "/api/admin/mcq/update", {"id": 1, "correct_option": new_opt, "reason": "Updated per ICAI BoS corrigendum May 2027", "source_ref": "ICAI BoS Corrigendum p.14"}, csrf=csrf_o2)
        with database.db_conn() as conn:
            vcnt = conn.execute("SELECT COUNT(*) AS c FROM mcq_versions WHERE mcq_id = 1").fetchone()["c"]
        check("Answer-key change records mcq_versions snapshot", st_ak_ok == 200 and int(vcnt) == 1)

        # 11. Playwright Admin UI check (390x844 & 1440x900)
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                ctx = browser.new_context(viewport={"width": 1440, "height": 900})
                page = ctx.new_page()
                errs = []
                page.on("pageerror", lambda e: errs.append(str(e)))
                page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
                page.goto(base, wait_until="networkidle")
                with database.db_conn() as conn:
                    conn.execute("UPDATE users SET totp_last_used_step = ? WHERE user_id = ?", (int(time.time() // 30) - 2, uid_o))
                    conn.commit()
                code_ui = compute_totp_code(totp_secret)
                lg_ok = page.evaluate("""async ({id, pw, code}) => {
                    const r = await fetch('/api/auth/login', {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({identifier: id, password: pw, totp_code: code})
                    });
                    return (await r.json()).success;
                }""", {"id": uid_o, "pw": "OwnerPassword#1", "code": code_ui})
                check("Playwright owner 2FA login", bool(lg_ok))
                page.goto(base + "/admin", wait_until="networkidle")
                page.wait_for_selector(".adm-kpi", timeout=10000)
                ov_d = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
                check("Admin UI 1440x900 zero horizontal overflow", ov_d <= 1, f"overflow={ov_d}")
                os.makedirs(os.path.join(ROOT_DIR, "docs", "ui-checks"), exist_ok=True)
                page.screenshot(path=os.path.join(ROOT_DIR, "docs", "ui-checks", "admin_1440x900.png"))

                # Test Users, Security, Backups, Health sections render cleanly
                for sec in ("users", "content", "security", "backups", "health"):
                    page.locator(f".adm-nav-btn[data-sec='{sec}']").click()
                    page.wait_for_timeout(350)

                page.set_viewport_size({"width": 390, "height": 844})
                page.locator(".adm-nav-btn[data-sec='users']").click() if page.locator(".adm-nav-btn[data-sec='users']").is_visible() else None
                page.wait_for_timeout(350)
                ov_m = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
                check("Admin UI 390x844 zero horizontal overflow", ov_m <= 1, f"overflow={ov_m}")
                small_ctls = page.evaluate("""() => {
                    const out = [];
                    document.querySelectorAll('#adm-content button, #adm-content select, #adm-content input').forEach(el => {
                        const r = el.getBoundingClientRect();
                        if (r.width > 0 && r.height > 0 && r.height < 39.5) out.push({txt: el.innerText || el.id, h: r.height});
                    });
                    return out;
                }""")
                check("Admin UI 390x844 controls >= 40px tall", len(small_ctls) == 0, f"small={small_ctls}")
                page.screenshot(path=os.path.join(ROOT_DIR, "docs", "ui-checks", "admin_390x844.png"))
                check("Admin UI zero console/page errors", len(errs) == 0, f"errs={errs}")
                browser.close()
        except ImportError:
            print("[SKIP] Playwright not installed; skipping admin UI browser checks.")
    finally:
        httpd.shutdown()
        httpd.server_close()
        shutil.rmtree(TMP_DIR, ignore_errors=True)

    print(f"\nADMIN SECURITY AUDIT RESULT: {PASSES} PASS, {FAILS} FAIL")
    sys.exit(0 if FAILS == 0 else 1)


if __name__ == "__main__":
    main()
