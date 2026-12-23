"""
End-to-End Integration Test for Single Source of Truth (/api/v1/dashboard, attempt_events, question_state, daily_stats),
Confidence -> Mastery, Report -> Admin Fix -> Re-score & Notify, and Admin 403 Enforcement.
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

PORT = 8103
BASE = f"http://127.0.0.1:{PORT}"


def make_client():
    cj = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def req(opener, method, path, body=None, csrf=None):
    hdrs = {}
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
            return resp.status, json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw.decode("utf-8"))
        except Exception:
            return e.code, {}


def run_e2e():
    database.init_db()
    if database.get_landing_stats().get("total_mcqs", 0) < 300:
        import seed_data
        seed_data.seed_database()
    httpd = ThreadingHTTPServer(("127.0.0.1", PORT), server.SPOMRequestHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    users = []
    try:
        # 1. Fresh user sees clean empty states + 403 on admin endpoints
        op = make_client()
        st, su = req(op, "POST", "/api/v1/auth/guest/signup", {"name": "Test Student", "password": "E2eJourney99!"})
        assert st == 200 and su.get("success")
        uid = su["user_id"]
        csrf = su["csrf_token"]
        users.append(uid)

        st, d0 = req(op, "GET", "/api/v1/dashboard?set=A", csrf=csrf)
        assert st == 200 and d0["data"]["readiness_estimate"]["sufficient_data"] is False
        assert d0["data"]["readiness_estimate"]["label"] == "Not enough data yet"
        assert d0["data"]["cohorts"]["mastered"] == 0
        assert d0["data"]["counts"]["set_a_mcqs"] == d0["data"]["stats"]["count_set_a"]

        # Non-admin 403 enforcement on bulk upload & admin endpoints
        st_b, _ = req(op, "POST", "/api/v1/mcqs/bulk-upload", [], csrf=csrf)
        st_a, _ = req(op, "GET", "/api/v1/admin/overview", csrf=csrf)
        assert st_b == 403 and st_a == 403, f"Expected 403 for non-admin, got {st_b}, {st_a}"
        print("[PASS] 1. Fresh user clean empty state, unified counts & 403 admin enforcement")

        # 2. Set official ICAI May 2027 exam date -> study plan recommended_daily updates
        from app.domain.icai_schedule import resolve_ca_final_exam_date
        official_may_2027, _, status_may_2027 = resolve_ca_final_exam_date("May 2027", "both")
        assert official_may_2027 == "2027-05-03" and status_may_2027 == "official", f"Unexpected official ICAI schedule: {official_may_2027}, {status_may_2027}"
        st, _ = req(op, "POST", "/api/v1/user/preferences", {
            "ca_final_attempt": "May 2027",
            "ca_final_group": "both",
            "sync_attempt_date": True,
            "daily_goal": 25,
            "onboarding_done": 1
        }, csrf=csrf)
        assert st == 200
        st, d1 = req(op, "GET", "/api/v1/dashboard?set=A", csrf=csrf)
        assert d1["data"]["study_plan"]["exam_date"] == official_may_2027, f"Expected {official_may_2027}, got {d1['data']['study_plan']['exam_date']}"
        assert d1["data"]["study_plan"]["recommended_daily"] >= 5
        print("[PASS] 2. Official ICAI May 2027 exam date -> study plan calculation")

        # 3. Answer with Guess vs Sure confidence -> question_state mastery
        st, pq = req(op, "GET", "/api/v1/practice/questions?set=A&mode=mixed&count=2", csrf=csrf)
        q1 = pq["questions"][0]
        # 3 correct answers with Guess -> NOT mastered!
        for i in range(3):
            req(op, "POST", "/api/v1/record-practice-attempt", {
                "mcq_id": q1["id"], "is_correct": True, "confidence": "Guess",
                "client_event_id": f"guess_{i}_{int(time.time()*1000)}"
            }, csrf=csrf)
        st, d_g = req(op, "GET", "/api/v1/dashboard?set=A", csrf=csrf)
        assert d_g["data"]["cohorts"]["mastered"] == 0, "Guess should never mark mastered!"

        # 3 correct answers with Sure -> mastered == 1!
        q2 = pq["questions"][1]
        for i in range(3):
            req(op, "POST", "/api/v1/record-practice-attempt", {
                "mcq_id": q2["id"], "is_correct": True, "confidence": "Sure",
                "client_event_id": f"sure_{i}_{int(time.time()*1000)}"
            }, csrf=csrf)
        st, d_s = req(op, "GET", "/api/v1/dashboard?set=A", csrf=csrf)
        assert d_s["data"]["cohorts"]["mastered"] == 1, f"Expected 1 mastered, got {d_s['data']['cohorts']}"
        print("[PASS] 3. Confidence (Guess vs Sure) drives single-source-of-truth mastery")

        # 4. Report question -> Admin fix & re-score -> notification created
        st, rep = req(op, "POST", "/api/v1/practice/report", {"mcq_id": q1["id"], "reason": "wrong_key", "details": "Test"}, csrf=csrf)
        assert st == 200 and rep.get("report_id")
        # Create admin user to resolve report
        op_adm = make_client()
        _, su_adm = req(op_adm, "POST", "/api/v1/auth/guest/signup", {"name": "Test Student", "password": "AdminPass99!"})
        users.append(su_adm["user_id"])
        conn = database.get_db_connection()
        conn.cursor().execute("UPDATE users SET role = 'admin' WHERE user_id = ?", (su_adm["user_id"],))
        conn.commit()
        conn.close()

        st, res_r = req(op_adm, "POST", "/api/v1/admin/report/resolve", {
            "report_id": rep["report_id"], "status": "fixed"
        }, csrf=su_adm["csrf_token"])
        assert st == 200 and res_r.get("success")
        st, d_n = req(op, "GET", "/api/v1/dashboard?set=A", csrf=csrf)
        assert len(d_n["data"]["notifications"]) >= 1, "Reporter notification not created!"
        print("[PASS] 4. Report -> Admin resolve -> Reporter notification")

        # 5. Complete a mock via server-authoritative session -> daily_stats & dashboard update
        st_m, mt = req(op, "GET", "/api/mock-test?set=A&mode=quick_blitz", csrf=csrf)
        assert st_m == 200 and mt.get("session_id") and mt.get("questions")
        mq0 = mt["questions"][0]
        assert "correct_option" not in mq0 and "shuffled_correct_key" not in mq0, "Mock leaked answer keys!"
        st, ms = req(op, "POST", "/api/v1/submit-test", {
            "session_id": mt["session_id"], "time_taken_seconds": 30,
            "client_event_id": f"e2e_mock_{int(time.time()*1000)}",
            "responses": {str(mq0["id"]): mq0["options"][0]["id"]},
        }, csrf=csrf)
        assert st == 200 and ms.get("success")
        st, d_end = req(op, "GET", "/api/v1/dashboard?set=A", csrf=csrf)
        assert d_end["data"]["stats"]["total_attempts"] == 1
        print("[PASS] 5. Mock submit updates single-source-of-truth dashboard")
        print("\nALL E2E V1 INTEGRATION TESTS PASSED!")
    finally:
        for u in users:
            try:
                database.delete_user_account(u)
            except Exception:
                pass
        httpd.shutdown()
        httpd.server_close()


if __name__ == "__main__":
    run_e2e()
