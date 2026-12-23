"""Unified local & CI quality gate (`make check` equivalent)."""
import os
import re
import subprocess
import sys


def run_step(label, cmd, env=None):
    print(f"\n=== {label} ===")
    res = subprocess.run(cmd, shell=False, env=env)
    if res.returncode != 0:
        print(f"FAILED: {label}")
        sys.exit(res.returncode)


def secrets_scan():
    print("\n=== Secrets Scan (Tracked Source Files) ===")
    patterns = [
        re.compile(r"postgresql://neondb_owner:npg_[A-Za-z0-9]+"),
        re.compile(r"GOCSPX-[A-Za-z0-9_-]{10,}"),
    ]
    for root, dirs, files in os.walk("."):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "backups", "docs", ".gemini")]
        for fn in files:
            if fn in (".env", ".env.local"):
                continue
            if not fn.endswith((".py", ".js", ".html", ".css", ".json", ".yml", ".yaml", ".md")):
                continue
            p = os.path.join(root, fn)
            with open(p, encoding="utf-8", errors="ignore") as f:
                txt = f.read()
            for pat in patterns:
                if pat.search(txt):
                    print(f"SECRET DETECTED in {p}")
                    sys.exit(1)
    print("No hardcoded secrets found.")


def main():
    py = sys.executable
    skip_ui = "--skip-ui" in sys.argv
    live_db = "--live-db" in sys.argv
    test_env = os.environ.copy()
    if not live_db:
        # Isolate automated checks onto local SQLite unless --live-db is explicitly requested
        test_env["DATABASE_URL"] = "sqlite"
        test_env["DIRECT_DATABASE_URL"] = "sqlite"
        print("[INFO] Running quality gate against isolated SQLite (pass --live-db to target configured Postgres).")
    run_step("1. Python Compile Check", [
        py, "-m", "py_compile",
        "config.py", "database.py", "server.py",
        "app/study_room_repo.py",
        "app/domain/mastery.py", "app/domain/handles.py", "app/domain/readiness.py",
        "app/domain/scoring.py", "app/domain/names.py", "app/domain/study_room.py",
        "app/domain/icai_schedule.py", "app/domain/mission_plan.py",
        "app/domain/personalization.py", "app/domain/recommendations.py",
        "app/domain/content_audit.py", "app/observability/metrics.py",
    ], env=test_env)
    run_step("2. Fast Unit & Property Tests", [py, "tests/test_unit_domain.py"], env=test_env)
    run_step("3. PostgreSQL Adapter & RETURNING Regression Tests", [py, "tests/test_pg_adapter.py"], env=test_env)
    run_step("4. Characterization & Query-Budget Tests", [py, "tests/test_characterization.py"], env=test_env)
    run_step("5. Guest Identity & Sign-Up Security Tests", [py, "tests/test_guest_identity.py"], env=test_env)
    run_step("6. Auth, Concurrency, CSRF & IDOR Tests", [py, "tests/test_auth_and_security.py"], env=test_env)
    run_step("7. Reliability, Isolation & Cache Tests", [py, "tests/test_reliability_and_cache.py"], env=test_env)
    run_step("8. End-to-End V1 Learner Journey Tests", [py, "tests/test_e2e_v1.py"], env=test_env)
    run_step("9. Admin Console Security Audit Gate", [py, "tests/test_admin_security_audit.py"], env=test_env)
    if not skip_ui:
        try:
            import playwright  # noqa: F401
            run_step("10. Playwright Adaptive UI Tests", [py, "tests/test_ui_adaptive.py"], env=test_env)
        except ImportError:
            print("\n=== 10. Playwright Adaptive UI Tests (SKIPPED: playwright not installed) ===")
    secrets_scan()
    print("\nALL MAKE CHECK GATES PASSED!")


if __name__ == "__main__":
    main()
