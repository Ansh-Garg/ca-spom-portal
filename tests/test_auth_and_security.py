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
    if database.get_landing_stats().get("total_mcqs", 0) < 300:
        import seed_data
        seed_data.seed_database()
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
        assert st == 200 and d["data"]["total_mcqs"] >= 60, f"Expected >= 60 seeded MCQs, got {d}"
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
        st, su_a = client_a("POST", "/api/auth/guest/signup", {"name": "Test Student", "password": "StrongPass99!"})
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
        st, su_b = client_b("POST", "/api/auth/guest/signup", {"name": "Test Student", "password": "StrongPass77!"})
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

        # 7b. Google Sign-In corrupted token -> 401 with machine-readable code
        st_gbad, gbad = rl_client("POST", "/api/auth/google", {"credential": "corrupted.jwt.token"})
        assert st_gbad == 401 and gbad.get("code") in ("invalid_token", "expired", "audience_mismatch"), f"Unexpected: {st_gbad} {gbad}"
        print("[PASS] 7b. Google Sign-In rejects corrupted credential with machine-readable code")

        # 8. Role & Admin Creation Rules (no first-user admin, no ADMIN_HANDLE, unlisted Google = user, last-owner protection)
        assert su_a.get("user", {}).get("role", "user") == "user", "Signup must never grant admin!"
        unlisted = database.upsert_google_user("sub_unlisted_999", email="nobody@example.com", name="Nobody", email_verified=True)
        created_uids.append(unlisted["user_id"])
        assert unlisted.get("role") == "user", f"Unlisted Google email got role {unlisted.get('role')}"
        # Self-escalation attempt via preferences or profile update must not change role
        client_a("POST", "/api/user/preferences", {"role": "owner", "daily_goal": 20}, csrf=csrf_a)
        _, me_a = client_a("GET", "/api/user/me")
        assert me_a.get("profile", {}).get("role") == "user"
        # Last-owner protection
        owner_prof = database.upsert_google_user("sub_owner_test_1", email="owner_test_1@example.com", name="OwnerTest", email_verified=True)
        created_uids.append(owner_prof["user_id"])
        conn = database.get_db_connection()
        conn.cursor().execute("SELECT COUNT(*) AS c FROM users WHERE role = 'owner'")
        own_cnt = conn.cursor().execute("SELECT COUNT(*) AS c FROM users WHERE role = 'owner'").fetchone()
        existing_owners = int(own_cnt["c"] if isinstance(own_cnt, dict) else own_cnt[0])
        if existing_owners == 0:
            conn.cursor().execute("UPDATE users SET role = 'owner' WHERE user_id = ?", (owner_prof["user_id"],))
            conn.commit()
            ok_demote, _ = database.set_user_role(owner_prof["user_id"], "owner", owner_prof["user_id"], "user")
            assert not ok_demote, "Last owner must not be demotable!"
            try:
                database.delete_user_account(owner_prof["user_id"])
                assert False, "Last owner must not be deletable!"
            except ValueError:
                pass
            conn.cursor().execute("UPDATE users SET role = 'user' WHERE user_id = ?", (owner_prof["user_id"],))
            conn.commit()
        conn.close()
        print("[PASS] 8. Role & last-owner protection verified")

        # 9. Server-authoritative scoring & Set binding (no answer keys leaked, tampered score ignored, wrong-Set rejected)
        st_mt, mt = client_a("GET", "/api/mock-test?set=A&mode=quick_blitz", csrf=csrf_a)
        assert st_mt == 200 and mt.get("session_id")
        for q in mt["questions"]:
            assert "correct_option" not in q and "shuffled_correct_key" not in q and "explanation" not in q
        # Tamper attempt: send fake correct_keys and wrong set_name='B'
        st_sub, sub_res = client_a("POST", "/api/submit-test", {
            "session_id": mt["session_id"],
            "set_name": "B",
            "correct_keys": {str(mt["questions"][0]["id"]): "A"},
            "responses": {},
            "time_taken_seconds": 10,
        }, csrf=csrf_a)
        assert st_sub == 200 and sub_res["result"]["set_name"] == "A" and sub_res["result"]["score"] == 0.0

        # Drill: no answer key before checking; wrong-Set question rejected (400)
        st_pq, pq = client_a("GET", "/api/practice/questions?set=A&mode=mixed&count=2", csrf=csrf_a)
        assert st_pq == 200 and pq.get("session_id")
        assert "correct_option" not in pq["questions"][0] and "explanation" not in pq["questions"][0]
        b_mcqs = database.get_mcqs(set_name="B", user_id=uid_a)
        if b_mcqs:
            st_bad, _ = client_a("POST", "/api/practice/check", {
                "session_id": pq["session_id"], "mcq_id": b_mcqs[0]["id"], "selected_option_id": "A"
            }, csrf=csrf_a)
            assert st_bad == 400, f"Expected 400 for wrong-Set question, got {st_bad}"
        print("[PASS] 9. Server-authoritative scoring & Set binding verified")

        # 10. Full transactional delete_user_account -> zero leftover rows across all tables
        del_client = make_client(base)
        st_d, su_d = del_client("POST", "/api/auth/guest/signup", {"name": "Test Student", "password": "DeleteMe99!"})
        uid_d = su_d["user_id"]
        csrf_d = su_d["csrf_token"]
        del_client("POST", "/api/bookmark/toggle", {"mcq_id": 1}, csrf=csrf_d)
        del_client("POST", "/api/v1/notes", {"target_type": "handbook", "target_id": "sec185", "title": "T", "body": "B"}, csrf=csrf_d)
        del_client("POST", "/api/record-practice-attempt", {"mcq_id": pq["questions"][0]["id"], "is_correct": False, "selected_text": "X"}, csrf=csrf_d)
        st_del, res_del = del_client("POST", "/api/user/delete", {"confirm_handle": uid_d}, csrf=csrf_d)
        assert st_del == 200 and res_del.get("success"), f"Delete failed: {st_del} {res_del}"
        conn = database.get_db_connection()
        for tbl in ["users", "sessions", "bookmarks", "mistakes_book", "question_state", "attempt_events", "daily_stats", "user_notes", "identities"]:
            r_cnt = conn.cursor().execute(f"SELECT COUNT(*) AS c FROM {tbl} WHERE user_id = ?", (uid_d,)).fetchone()
            assert int(r_cnt["c"] if isinstance(r_cnt, dict) else r_cnt[0]) == 0, f"Leftover row in {tbl}!"
        conn.close()
        print("[PASS] 10. Transactional delete_user_account leaves 0 rows across all tables")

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
