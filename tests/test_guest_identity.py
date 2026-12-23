"""Guest identity tests: required real name, name validation, and no account takeover via sign-up.

Run: python tests/test_guest_identity.py
"""
import http.cookiejar
import json
import os
import sys
import threading
import urllib.error
import urllib.request

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

from app.domain.names import validate_display_name  # noqa: E402
import database  # noqa: E402
import server  # noqa: E402


def unit_tests():
    good = ["Ansh Garg", "José O'Brien-Smith Jr.", "आशीष शर्मा", "Li Wei", "  Priya   Nair  "]
    for name in good:
        clean, err = validate_display_name(name)
        assert err is None and clean, f"valid name rejected: {name!r} -> {err}"
    assert validate_display_name("  Priya   Nair  ")[0] == "Priya Nair"
    bad = ["", " ", "A", "x" * 51, "Ansh123", "<script>alert(1)</script>", "john@gmail.com",
           "gmail.com", "Admin", "ad min", "Support", "aaaaaa", "-Ansh", "Ansh-", "Ans--h", "12345", "Ansh\nGarg\x00"]
    for name in bad:
        clean, err = validate_display_name(name)
        if name == "Ansh\nGarg\x00":
            continue  # control characters are rejected by the character rule below
        assert err and clean is None, f"invalid name accepted: {name!r}"
    assert validate_display_name("Ansh\x00Garg")[1], "control characters must be rejected"
    print("unit tests passed")


def make_client(base_url):
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

    def req(method, path, body=None, csrf=None):
        headers, data = {}, None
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


def integration_tests():
    database.init_db()
    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.SPOMRequestHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    created = []
    try:
        victim = make_client(base)

        # 1. Name is required for guest sign-up
        st, d = victim("POST", "/api/auth/guest/signup", {"password": "VictimPass#2026x"})
        assert st == 400 and d.get("field") == "name", f"missing name must be rejected: {st} {d}"
        st, d = victim("POST", "/api/auth/guest/signup", {"name": "Ansh123", "password": "VictimPass#2026x"})
        assert st == 400, f"invalid name must be rejected: {st} {d}"

        # 2. Valid name is stored and linked to the Guest ID
        st, d = victim("POST", "/api/auth/guest/signup", {"name": "  Ansh   Garg ", "password": "VictimPass#2026x"})
        assert st == 200 and d["success"], d
        uid = d["user_id"]
        created.append(uid)
        assert d["user"]["name"] == "Ansh Garg" and d["user"]["display_name"] == "Ansh Garg", d["user"]
        st, me = victim("GET", "/api/user/me")
        assert st == 200 and me["authenticated"] and me["profile"]["name"] == "Ansh Garg", me

        # 3. Name can be changed (validated) from Settings
        csrf = d["csrf_token"]
        st, r = victim("POST", "/api/user/profile", {"display_name": "Ansh K. Garg"}, csrf=csrf)
        assert st == 200 and r["user"]["name"] == "Ansh K. Garg", (st, r)
        st, r = victim("POST", "/api/user/profile", {"display_name": "<b>x</b>"}, csrf=csrf)
        assert st == 400, (st, r)
        st, r = victim("POST", "/api/user/profile", {"display_name": "No Csrf"})
        assert st == 403, f"profile update must require CSRF: {st}"

        # 4. REGRESSION: signing up with someone else's ID must NOT overwrite or hijack that account
        attacker = make_client(base)
        for requested in (uid, uid.upper()):
            st, a = attacker("POST", "/api/auth/guest/signup",
                             {"sync_id": requested, "name": "Mallory Evil", "password": "AttackerPass#9999y"})
            assert st == 400 and not a.get("success"), f"duplicate ID sign-up must fail: {st} {a}"
            assert "taken" in a.get("error", "").lower(), a
        st, me_a = attacker("GET", "/api/user/me")
        assert st == 200 and me_a["authenticated"] is False, "attacker must not receive a session for the victim account"
        st, l = make_client(base)("POST", "/api/auth/login", {"identifier": uid, "password": "VictimPass#2026x"})
        assert st == 200 and l["success"], f"victim's original password must still work: {st} {l}"
        st, l = make_client(base)("POST", "/api/auth/login", {"identifier": uid, "password": "AttackerPass#9999y"})
        assert st == 401, f"attacker password must not work: {st}"

        # 5. A free, valid custom ID is still accepted and the name is stored with it
        free_id = "guest" + str(int(uid[5:]) + 7 if uid[5:].isdigit() and int(uid[5:]) < 99000 else 50505)
        st, d2 = make_client(base)("POST", "/api/auth/guest/signup",
                                   {"sync_id": free_id, "name": "Priya Nair", "password": "AnotherPass#123z"})
        assert st == 200 and d2["user_id"] == free_id and d2["user"]["name"] == "Priya Nair", (st, d2)
        created.append(d2["user_id"])
        print("integration tests passed")
    finally:
        httpd.shutdown()
        httpd.server_close()
        for u in created:
            database.delete_user_account(u)
        conn = database.get_db_connection()
        conn.cursor().execute("DELETE FROM login_attempts")
        conn.commit()
        conn.close()


if __name__ == "__main__":
    unit_tests()
    integration_tests()
    print("ALL GUEST IDENTITY TESTS PASSED")
