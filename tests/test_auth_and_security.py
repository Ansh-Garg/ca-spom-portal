"""
Automated Auth, Handle Concurrency, Security & IDOR Test Suite.
Run: python tests/test_auth_and_security.py
"""
import concurrent.futures
import http.cookiejar
import json
import os
import sys
import threading
import urllib.error
import urllib.request

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

import database  # noqa: E402
import server  # noqa: E402


def make_client(base_url):
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

    def req(method, path, body=None, csrf=None):
        headers = {}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode("utf-8")
        if csrf:
            headers["X-CSRF-Token"] = csrf
        r = urllib.request.Request(base_url + path, data=data, headers=headers, method=method)
        try:
            with opener.open(r) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    return req


def run_tests():
    database.init_db()
    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.SPOMRequestHandler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"
    created_uids = []

    try:
        anon = make_client(base)

        # 1. Auth gate: unauthenticated /api/* returns 401
        st, d = anon("GET", "/api/stats")
        assert st == 401, f"Expected 401 for anon /api/stats, got {st}"
        st, d = anon("GET", "/api/mistakes")
        assert st == 401, f"Expected 401 for anon /api/mistakes, got {st}"
        st, d = anon("GET", "/api/landing/stats")
        assert st == 200 and d["data"]["total_mcqs"] >= 300
        print("[PASS] 1. Auth gate blocks unauthenticated /api/* with 401")

        # 2. Handle validation & reserved/look-alike blocking
        for bad in ["ab", "admin", "adm1n", "_bad", "bad_", "a..b", "user@mail.com"]:
            ok, reason = database.validate_handle(bad)
            assert not ok, f"Expected invalid/reserved handle for {bad}"
        st, chk = anon("GET", "/api/handles/check?handle=adm1n")
        assert st == 200 and chk["status"] == "reserved"
        print("[PASS] 2. Handle validation & reserved/look-alike blocking")

        # 3. Guest Sign-Up + 600k PBKDF2 + 8 recovery codes + login + recovery
        client_a = make_client(base)
        st, su_a = client_a("POST", "/api/auth/guest/signup", {"password": "StrongPass99!"})
        assert st == 200 and su_a["user_id"].startswith("guest")
        uid_a = su_a["user_id"]
        csrf_a = su_a["csrf_token"]
        codes_a = su_a["recovery_codes"]
        created_uids.append(uid_a)
        assert len(codes_a) == 8, f"Expected 8 recovery codes, got {len(codes_a)}"

        # CSRF check: POST without X-CSRF-Token returns 403
        st, _ = client_a("POST", "/api/bookmark/toggle", {"mcq_id": 1})
        assert st == 403, f"Expected 403 without CSRF token, got {st}"
        st, bm = client_a("POST", "/api/bookmark/toggle", {"mcq_id": 1}, csrf=csrf_a)
        assert st == 200 and bm["is_bookmarked"] == 1
        print("[PASS] 3. Guest signup, 8 recovery codes & CSRF protection")

        # 4. Recovery code resets password & revokes old session
        st, rec = anon("POST", "/api/auth/recover", {
            "identifier": uid_a,
            "recovery_code": codes_a[0],
            "new_password": "NewStrongPass88!"
        })
        assert st == 200
        st, _ = client_a("GET", "/api/stats")
        assert st == 401, "Expected old session revoked after password recovery"

        # Log back in with new password
        st, lg = client_a("POST", "/api/auth/login", {"identifier": uid_a, "password": "NewStrongPass88!"})
        assert st == 200
        csrf_a = lg["csrf_token"]
        print("[PASS] 4. Recovery code password reset & session revocation")

        # 5. Concurrent parallel handle claims -> exactly 1 winner
        client_b = make_client(base)
        st, su_b = client_b("POST", "/api/auth/guest/signup", {"password": "StrongPass77!"})
        uid_b = su_b["user_id"]
        csrf_b = su_b["csrf_token"]
        created_uids.append(uid_b)

        race_handle = f"ca_race_{port}"
        def claim_a():
            return client_a("POST", "/api/auth/choose-id", {"handle": race_handle}, csrf=csrf_a)
        def claim_b():
            return client_b("POST", "/api/auth/choose-id", {"handle": race_handle.upper()}, csrf=csrf_b)

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            f1 = ex.submit(claim_a)
            f2 = ex.submit(claim_b)
            r1 = f1.result()
            r2 = f2.result()

        winners = [r for r in (r1, r2) if r[0] == 200]
        losers = [r for r in (r1, r2) if r[0] != 200]
        assert len(winners) == 1 and len(losers) == 1, f"Race failed: {r1}, {r2}"
        print("[PASS] 5. Concurrent handle claim yields exactly 1 winner")

        # 6. IDOR & Private MCQ isolation
        st, add_b = client_b("POST", "/api/mcq", {
            "set_name": "A", "chapter_code": "A_DIR", "topic": "Private Test",
            "question": "User B private Q?", "option_a": "1", "option_b": "2",
            "option_c": "3", "option_d": "4", "correct_option": "A"
        }, csrf=csrf_b)
        assert st == 200
        mcq_b_id = add_b["mcq_id"]

        # User A cannot delete User B's MCQ
        st, del_fail = client_a("POST", "/api/mcq/delete", {"id": mcq_b_id}, csrf=csrf_a)
        assert st == 403, f"IDOR failure: User A deleted User B MCQ ({st})"
        # User B can delete own MCQ
        st, del_ok = client_b("POST", "/api/mcq/delete", {"id": mcq_b_id}, csrf=csrf_b)
        assert st == 200
        print("[PASS] 6. IDOR protection: User A cannot delete User B's private MCQ")

        # 7. Rate limiting after 5 failed logins
        rl_client = make_client(base)
        for _ in range(5):
            rl_client("POST", "/api/auth/login", {"identifier": uid_b, "password": "WrongPassword!"})
        st, locked = rl_client("POST", "/api/auth/login", {"identifier": uid_b, "password": "WrongPassword!"})
        assert st == 429, f"Expected 429 rate limit, got {st}"
        print("[PASS] 7. Rate limiting locks after 5 failed login attempts")

        print("\nALL AUTH & SECURITY TESTS PASSED!")
    finally:
        httpd.shutdown()
        for uid in created_uids:
            database.delete_user_account(uid)
        conn = database.get_db_connection()
        conn.execute("DELETE FROM login_attempts")
        conn.commit()
        conn.close()


if __name__ == "__main__":
    run_tests()
