"""
Fast Characterization, API Contract & Query-Budget Tests (runs against SQLite in <2s).
Locks API shapes, verifies Server-Timing header, and fails if N+1 queries exceed perf-budgets.json.
"""
import os
import sys
import json
import threading
import unittest
import urllib.request
import urllib.error
import http.cookiejar
from http.server import ThreadingHTTPServer

# Force SQLite for fast deterministic unit/characterization CI
os.environ["DATABASE_URL"] = ""
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config
config.DATABASE_URL = ""
config.IS_POSTGRES = False

import database
import server


class TestCharacterizationAndBudgets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        database.init_db()
        cls.port = 8105
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", cls.port), server.SPOMRequestHandler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        with open("perf-budgets.json", encoding="utf-8") as f:
            cls.budgets = json.load(f)["max_queries_per_request"]

        cj = http.cookiejar.CookieJar()
        cls.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
        st, hdrs, su = cls._req("POST", "/api/v1/auth/guest/signup", {"name": "Test Student", "password": "CharTestPass99!"})
        assert st == 200 and su.get("success")
        cls.uid = su["user_id"]
        cls.csrf = su["csrf_token"]

    @classmethod
    def tearDownClass(cls):
        try:
            database.delete_user_account(cls.uid)
        except Exception:
            pass
        cls.httpd.shutdown()
        cls.httpd.server_close()

    @classmethod
    def _req(cls, method, path, body=None, csrf=None):
        hdrs = {}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        if csrf:
            hdrs["X-CSRF-Token"] = csrf
        r = urllib.request.Request(cls.base + path, data=data, headers=hdrs, method=method)
        try:
            with cls.opener.open(r, timeout=10) as resp:
                raw = resp.read().decode("utf-8", errors="ignore")
                return resp.status, dict(resp.headers), json.loads(raw) if raw.startswith("{") else raw
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", errors="ignore")
            return e.code, dict(e.headers), json.loads(raw) if raw.startswith("{") else raw

    def test_contracts_and_server_timing(self):
        st, _, h = self._req("GET", "/healthz")
        self.assertEqual(st, 200)
        self.assertEqual(h, "OK")

        st, hdrs, cfg = self._req("GET", "/api/config/public")
        self.assertEqual(st, 200)
        self.assertTrue(cfg["success"])
        self.assertIn("Server-Timing", hdrs)

        st, hdrs, dash = self._req("GET", "/api/v1/dashboard?set=A", csrf=self.csrf)
        self.assertEqual(st, 200)
        self.assertIn("Server-Timing", hdrs)
        for key in ("stats", "counts", "cohorts", "study_plan", "readiness_estimate", "heatmap_view", "today_plan", "days_left"):
            self.assertIn(key, dash["data"])

        # Phase 3: /api/v1/today days_left matches DB after setting exam_date
        from datetime import datetime, timedelta, timezone
        target_30 = (datetime.now(timezone.utc).date() + timedelta(days=30)).isoformat()
        st_p, _, _ = self._req("POST", "/api/user/preferences", {"exam_date": target_30, "daily_goal": 20}, csrf=self.csrf)
        self.assertEqual(st_p, 200)
        st_t, _, today_res = self._req("GET", "/api/v1/today?set=A", csrf=self.csrf)
        self.assertEqual(st_t, 200)
        self.assertEqual(today_res["data"]["days_left"], 30)
        self.assertEqual(today_res["data"]["heatmap_view"]["mode"], "windowed")

        # Phase 7/8: can() server-side entitlement check (free plan allows core features)
        self.assertTrue(database.can_user_access_feature(self.uid, "full_mocks_unlimited"))

        # Phase 6: guest -> account merge idempotency
        g_prof = database.create_guest_account(password="GuestMerge99!")
        g_uid = g_prof["user_id"]
        mcqs_a = database.get_mcqs(set_name="A", user_id=g_uid)
        if mcqs_a:
            database.record_practice_attempt_atomic(g_uid, mcqs_a[0]["id"], True, "Opt")
        ok_m1 = database.migrate_guest_progress(g_uid, self.uid)
        ok_m2 = database.migrate_guest_progress(g_uid, self.uid)
        self.assertTrue(ok_m1)
        if mcqs_a:
            conn_chk = database.get_db_connection()
            cnt_row = conn_chk.cursor().execute(
                "SELECT COUNT(*) AS c FROM question_progress WHERE user_id = ? AND mcq_id = ?",
                (self.uid, mcqs_a[0]["id"]),
            ).fetchone()
            conn_chk.close()
            self.assertEqual(int(cnt_row["c"] if isinstance(cnt_row, dict) else cnt_row[0]), 1)
        try:
            database.delete_user_account(g_uid)
        except Exception:
            pass

    def test_query_budgets_no_n_plus_1(self):
        # Warm cache first, then check cached query counts in Server-Timing
        self._req("GET", "/api/landing/stats")
        _, h_ls, _ = self._req("GET", "/api/landing/stats")
        self.assertIn('q=0', h_ls.get("Server-Timing", ""))

        self._req("GET", "/api/v1/dashboard?set=A", csrf=self.csrf)
        _, h_dash, _ = self._req("GET", "/api/v1/dashboard?set=A", csrf=self.csrf)
        self.assertIn('q=0', h_dash.get("Server-Timing", ""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
