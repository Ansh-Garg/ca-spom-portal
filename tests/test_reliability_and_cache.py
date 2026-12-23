"""
Automated Reliability, Isolation, Concurrency, Idempotency & Cache Invalidation Tests.
Runs against the configured DB (Neon Postgres if DATABASE_URL is set, else SQLite).
"""
import os
import sys
import json
import time
import threading
import urllib.request
import urllib.error
import http.cookiejar
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import database
import server

PORT = 8098
BASE = f"http://127.0.0.1:{PORT}"


def make_client():
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    return opener, cj


def req(opener, method, path, body=None, csrf=None, headers=None):
    hdrs = dict(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    if csrf:
        hdrs["X-CSRF-Token"] = csrf
    r = urllib.request.Request(BASE + path, data=data, headers=hdrs, method=method)
    try:
        with opener.open(r, timeout=30) as resp:
            raw = resp.read()
            return resp.status, dict(resp.headers), json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except Exception:
            parsed = {"raw": raw.decode("utf-8", errors="ignore")}
        return e.code, dict(e.headers), parsed


def run_tests():
    database.init_db()
    if database.get_landing_stats().get("total_mcqs", 0) < 60:
        import seed_data
        seed_data.seed_database()
    httpd = ThreadingHTTPServer(("127.0.0.1", PORT), server.SPOMRequestHandler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    created_users = []
    created_mcqs = []

    try:
        # 1. Save then reload returns the same data (including re-attempting same MCQ without AmbiguousColumn)
        op_a, _ = make_client()
        st, _, su_a = req(op_a, "POST", "/api/auth/guest/signup", {"name": "Test Student", "password": "RelTestUserA99!"})
        assert st == 200 and su_a.get("success"), f"Signup A failed: {st} {su_a}"
        uid_a = su_a["user_id"]
        csrf_a = su_a["csrf_token"]
        created_users.append(uid_a)

        st, _, pq = req(op_a, "GET", "/api/practice/questions?set=A&mode=mixed&count=2", csrf=csrf_a)
        assert st == 200 and len(pq.get("questions", [])) >= 1
        q1 = pq["questions"][0]

        # First wrong attempt + second wrong attempt on SAME MCQ (exercises ON CONFLICT DO UPDATE)
        for idx in range(2):
            evt = f"rel_p_{int(time.time()*1000)}_{idx}"
            st, _, r = req(op_a, "POST", "/api/record-practice-attempt", {
                "mcq_id": q1["id"],
                "is_correct": False,
                "selected_text": "Wrong Option Text",
                "client_event_id": evt
            }, csrf=csrf_a)
            assert st == 200 and r.get("success"), f"Practice attempt {idx} failed: {r}"

        # Idempotent retry of same client_event_id must NOT increment again
        st, _, r_dup = req(op_a, "POST", "/api/record-practice-attempt", {
            "mcq_id": q1["id"],
            "is_correct": False,
            "selected_text": "Wrong Option Text",
            "client_event_id": evt
        }, csrf=csrf_a)
        assert st == 200 and r_dup.get("deduplicated") is True, f"Expected deduplicated=True, got {r_dup}"

        # Reload mistakes & verify incorrect_count == 2 (not 3)
        st, _, mk = req(op_a, "GET", "/api/mistakes?set=A", csrf=csrf_a)
        assert st == 200 and mk["count"] == 1 and mk["data"][0]["incorrect_count"] == 2, f"Mistakes mismatch: {mk}"
        print("[PASS] 1. Save, re-attempt (ON CONFLICT), idempotent retry & reload")

        # 2. Atomic mock submit + idempotent retry
        st_mt, _, mt = req(op_a, "GET", "/api/mock-test?set=A&mode=quick_blitz", csrf=csrf_a)
        assert st_mt == 200 and mt.get("session_id") and mt.get("questions"), f"Mock start failed: {st_mt} {mt}"
        mq0 = mt["questions"][0]
        mock_evt = f"rel_mock_{int(time.time()*1000)}"
        mock_payload = {
            "session_id": mt["session_id"],
            "time_taken_seconds": 45,
            "client_event_id": mock_evt,
            "responses": {str(mq0["id"]): mq0["options"][0]["id"]},
        }
        st, _, s1 = req(op_a, "POST", "/api/submit-test", mock_payload, csrf=csrf_a)
        assert st == 200 and s1.get("success"), f"Mock submit failed: {s1}"
        st, _, s2 = req(op_a, "POST", "/api/submit-test", mock_payload, csrf=csrf_a)
        assert st == 400 and not s2.get("success"), f"Duplicate mock session submit should be rejected: {st} {s2}"
        st, _, atts = req(op_a, "GET", "/api/attempts?limit=10", csrf=csrf_a)
        assert st == 200 and len(atts["data"]) == 1, f"Expected 1 attempt, got {len(atts['data'])}"
        print("[PASS] 2. Atomic mock submit & idempotent retry")

        # 3. Two users never see each other's data
        op_b, _ = make_client()
        st, _, su_b = req(op_b, "POST", "/api/auth/guest/signup", {"name": "Test Student", "password": "RelTestUserB99!"})
        assert st == 200 and su_b.get("success")
        uid_b = su_b["user_id"]
        csrf_b = su_b["csrf_token"]
        created_users.append(uid_b)

        st, _, mk_b = req(op_b, "GET", "/api/mistakes?set=A", csrf=csrf_b)
        st2, _, att_b = req(op_b, "GET", "/api/attempts?limit=10", csrf=csrf_b)
        assert mk_b["count"] == 0 and len(att_b["data"]) == 0, "User B leaked User A data!"
        print("[PASS] 3. Strict cross-user isolation")

        # 4. Concurrent saves don't lose or duplicate data
        conc_errors = []
        def conc_save(i):
            try:
                st_m, _, m_t = req(op_b, "GET", "/api/mock-test?set=A&mode=quick_blitz", csrf=csrf_b)
                if st_m != 200 or not m_t.get("session_id"):
                    conc_errors.append((st_m, m_t))
                    return
                m_q0 = m_t["questions"][0]
                e_id = f"conc_{uid_b}_{i}_{int(time.time()*1000)}"
                s_code, _, r_c = req(op_b, "POST", "/api/submit-test", {
                    "session_id": m_t["session_id"],
                    "time_taken_seconds": 10 + i,
                    "client_event_id": e_id,
                    "responses": {str(m_q0["id"]): m_q0["options"][0]["id"]},
                }, csrf=csrf_b)
                if s_code != 200 or not r_c.get("success"):
                    conc_errors.append((s_code, r_c))
            except Exception as ex:
                conc_errors.append(str(ex))

        ts = [threading.Thread(target=conc_save, args=(i,)) for i in range(5)]
        for x in ts: x.start()
        for x in ts: x.join()
        assert not conc_errors, f"Concurrent save errors: {conc_errors}"
        st, _, atts_b = req(op_b, "GET", "/api/attempts?limit=20", csrf=csrf_b)
        assert len(atts_b["data"]) == 5, f"Expected 5 concurrent attempts, got {len(atts_b['data'])}"
        print("[PASS] 4. Concurrent saves (5/5 persisted with zero loss/duplication)")

        # 5. Session expiry check
        conn = database.get_db_connection()
        cur = conn.cursor()
        cur.execute("UPDATE sessions SET expires_at = '2020-01-01 00:00:00' WHERE user_id = ?", (uid_b,))
        conn.commit()
        conn.close()
        st, _, exp_res = req(op_b, "GET", "/api/stats", csrf=csrf_b)
        assert st == 401, f"Expected 401 on expired session, got {st} {exp_res}"
        print("[PASS] 5. Expired session rejected with 401")

        # 6. Handle uniqueness under race conditions
        race_handle = f"race_{int(time.time()) % 100000}"
        race_clients = []
        for i in range(5):
            o_r, _ = make_client()
            _, _, sr = req(o_r, "POST", "/api/auth/guest/signup", {"name": "Test Student", "password": f"RacePass{i}99!"})
            created_users.append(sr["user_id"])
            race_clients.append((o_r, sr["csrf_token"]))

        winners = []
        w_lock = threading.Lock()
        def claim_worker(o_r, c_r):
            s_c, _, _ = req(o_r, "POST", "/api/auth/choose-id", {"handle": race_handle}, csrf=c_r)
            if s_c == 200:
                with w_lock:
                    winners.append(1)

        rts = [threading.Thread(target=claim_worker, args=rc) for rc in race_clients]
        for x in rts: x.start()
        for x in rts: x.join()
        assert len(winners) == 1, f"Expected 1 handle winner, got {len(winners)}"
        print("[PASS] 6. Handle uniqueness under race condition (1 winner)")

        # 7. Cache invalidation after admin/user MCQ edit
        # Promote uid_a to admin temporarily for this test
        conn = database.get_db_connection()
        conn.cursor().execute("UPDATE users SET role = 'admin' WHERE user_id = ?", (uid_a,))
        conn.commit()
        conn.close()

        st, _, ls1 = req(op_a, "GET", "/api/landing/stats")
        before_total = ls1["data"]["total_mcqs"]
        st, _, add_res = req(op_a, "POST", "/api/mcq", {
            "set_name": "A", "chapter_code": "A_DIR", "topic": "Cache Test",
            "question": "Cache invalidation test question?", "option_a": "A1", "option_b": "B1",
            "option_c": "C1", "option_d": "D1", "correct_option": "A", "explanation": "Test"
        }, csrf=csrf_a)
        assert st == 200 and add_res.get("mcq_id")
        created_mcqs.append(add_res["mcq_id"])

        st, _, ls2 = req(op_a, "GET", "/api/landing/stats")
        assert ls2["data"]["total_mcqs"] == before_total + 1, f"Cache did not invalidate: {before_total} -> {ls2['data']['total_mcqs']}"
        req(op_a, "POST", "/api/mcq/delete", {"id": add_res["mcq_id"]}, csrf=csrf_a)
        created_mcqs.remove(add_res["mcq_id"])
        st, _, ls3 = req(op_a, "GET", "/api/landing/stats")
        assert ls3["data"]["total_mcqs"] == before_total
        print("[PASS] 7. Cache invalidation after admin MCQ create/delete")

        # 8. HTTP Gzip + ETag + Static Cache-Control check
        req_s = urllib.request.Request(BASE + "/app.js", headers={"Accept-Encoding": "gzip"})
        with urllib.request.urlopen(req_s, timeout=10) as resp:
            assert resp.headers.get("Content-Encoding") == "gzip", "Expected gzip on /app.js"
            assert "max-age=" in (resp.headers.get("Cache-Control") or ""), "Expected max-age on /app.js"
            etag = resp.headers.get("ETag")
            assert etag, "Expected ETag on /app.js"
        print("[PASS] 8. HTTP gzip, ETag & Cache-Control on static assets")

        print("\nALL RELIABILITY, CONCURRENCY & CACHE TESTS PASSED!")
    finally:
        for mid in created_mcqs:
            try:
                database.delete_mcq(mid, is_admin=True)
            except Exception:
                pass
        for u in created_users:
            try:
                database.delete_user_account(u)
            except Exception:
                pass
        httpd.shutdown()
        httpd.server_close()


if __name__ == "__main__":
    run_tests()
