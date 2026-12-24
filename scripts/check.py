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


def architecture_and_bundle_check():
    """Verify dead-file hygiene, zero CSS @import waterfalls, and first-load gzip budget."""
    import gzip
    print("\n=== 11. Architecture & Bundle Hygiene Gate ===")
    if os.path.exists("spom.db"):
        print("FAILED: Orphan spom.db found at repo root.")
        sys.exit(1)
    for css_rel in ("public/design-system.css", "public/styles.css", "public/adaptive.css"):
        with open(css_rel, encoding="utf-8") as f:
            if "@import" in f.read():
                print(f"FAILED: CSS @import waterfall detected in {css_rel}")
                sys.exit(1)
    required_dist = (
        "public/dist/app.js",
        "public/dist/features.js",
        "public/dist/styles.css",
        "public/dist/design-system.css",
        "public/dist/adaptive.css",
        "public/dist/src/react-app.js",
        "public/dist/src/study-room-entry.js",
    )
    for p in required_dist:
        if not os.path.isfile(p):
            print(f"FAILED: Missing built asset {p} (run `npm run build`).")
            sys.exit(1)
    first_load_gz = 0
    for p in ("public/dist/app.js", "public/dist/styles.css", "public/dist/design-system.css", "public/dist/adaptive.css"):
        with open(p, "rb") as f:
            first_load_gz += len(gzip.compress(f.read(), 9))
    first_load_kb = first_load_gz / 1024
    print(f"First-load core bundle (CSS + app.js): {first_load_kb:.1f} KB gzipped (budget <= 70.0 KB)")
    if first_load_kb > 70.0:
        print(f"FAILED: First-load bundle exceeded 70 KB gzip budget ({first_load_kb:.1f} KB).")
        sys.exit(1)
    for p in sorted(os.listdir("public/dist/src")):
        fp = os.path.join("public/dist/src", p)
        if os.path.isfile(fp):
            with open(fp, "rb") as f:
                gz_kb = len(gzip.compress(f.read(), 9)) / 1024
            print(f"  split chunk: {p} ({gz_kb:.1f} KB gzip)")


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
        "app/backup_service.py", "app/legal_pages.py", "app/study_room_repo.py",
        "app/db/connection.py", "app/db/schema.py", "app/db/auth_repo.py",
        "app/db/content_repo.py", "app/db/learning_repo.py", "app/db/admin_repo.py",
        "app/http/runtime.py", "app/http/helpers.py",
        "app/http/routes_get.py", "app/http/routes_post.py",
        "app/domain/mastery.py", "app/domain/handles.py", "app/domain/readiness.py",
        "app/domain/scoring.py", "app/domain/names.py", "app/domain/study_room.py",
        "app/domain/icai_schedule.py", "app/domain/mission_plan.py",
        "app/domain/personalization.py", "app/domain/recommendations.py",
        "app/domain/content_audit.py", "app/domain/permissions.py",
        "app/domain/totp.py", "app/domain/http_utils.py",
        "app/domain/diagnosis.py", "app/domain/item_analysis.py",
        "app/domain/memory.py", "app/observability/metrics.py",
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
    architecture_and_bundle_check()
    secrets_scan()
    print("\nALL MAKE CHECK GATES PASSED!")


if __name__ == "__main__":
    main()
