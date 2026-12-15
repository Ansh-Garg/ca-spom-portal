"""Unified local & CI quality gate (`make check` equivalent)."""
import os
import re
import subprocess
import sys


def run_step(label, cmd):
    print(f"\n=== {label} ===")
    res = subprocess.run(cmd, shell=False)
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
    run_step("1. Python Compile Check", [py, "-m", "py_compile", "config.py", "database.py", "server.py", "app/domain/mastery.py", "app/domain/handles.py", "app/domain/readiness.py", "app/domain/scoring.py", "app/domain/names.py", "app/observability/metrics.py"])
    run_step("2. Fast Unit & Property Tests", [py, "tests/test_unit_domain.py"])
    run_step("3. Characterization & Query-Budget Tests", [py, "tests/test_characterization.py"])
    run_step("4. Guest Identity & Sign-Up Security Tests", [py, "tests/test_guest_identity.py"])
    secrets_scan()
    print("\nALL MAKE CHECK GATES PASSED!")


if __name__ == "__main__":
    main()
