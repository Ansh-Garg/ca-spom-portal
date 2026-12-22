"""One-click GitHub sync & push helper for PrepLedger."""
import os
import shutil
import subprocess
import sys
from datetime import datetime

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
SENSITIVE_FILES = {".env", ".env.local", ".env.production", "spom_portal.db", "spom.db"}


def find_git():
    exe = shutil.which("git")
    if exe:
        return exe
    for candidate in (
        r"C:\Program Files\Git\cmd\git.exe",
        r"C:\Program Files\Git\bin\git.exe",
        os.path.expanduser(r"~\AppData\Local\Programs\Git\cmd\git.exe"),
    ):
        if os.path.isfile(candidate):
            return candidate
    return None


def run_git(git_exe, args, check=True):
    res = subprocess.run([git_exe, *args], cwd=ROOT_DIR, text=True)
    if check and res.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed with exit code {res.returncode}")
    return res.returncode


def capture_git(git_exe, args):
    return subprocess.run([git_exe, *args], cwd=ROOT_DIR, text=True, capture_output=True)


def clear_rebase_state(git_exe):
    for state_dir in (".git/rebase-merge", ".git/rebase-apply"):
        full = os.path.join(ROOT_DIR, state_dir)
        if os.path.isdir(full):
            print(f"[INFO] Cleaning up leftover {state_dir}...")
            run_git(git_exe, ["rebase", "--abort"], check=False)
            if os.path.isdir(full):
                shutil.rmtree(full, ignore_errors=True)
    merge_head = os.path.join(ROOT_DIR, ".git/MERGE_HEAD")
    if os.path.isfile(merge_head):
        print("[INFO] Aborting unfinished merge...")
        run_git(git_exe, ["merge", "--abort"], check=False)


def main():
    os.chdir(ROOT_DIR)
    print("=" * 60)
    print(" PREPLEDGER - ONE-CLICK GITHUB PUSH")
    print("=" * 60)

    git_exe = find_git()
    if not git_exe:
        print("[ERROR] Git for Windows is not installed or not found.")
        print("Install it from https://git-scm.com/download/win and re-run.")
        sys.exit(1)

    clear_rebase_state(git_exe)

    # 1. First-time repository initialization
    if not os.path.isdir(os.path.join(ROOT_DIR, ".git")):
        print("[SETUP] First-time Git setup in this folder.")
        repo_url = input("Paste your GitHub repository URL (e.g. https://github.com/user/ca-spom-portal.git): ").strip()
        if not repo_url:
            print("[ABORTED] Repository URL is required for first-time setup.")
            sys.exit(1)
        run_git(git_exe, ["init", "-b", "main"])
        run_git(git_exe, ["remote", "add", "origin", repo_url])
        name = capture_git(git_exe, ["config", "user.name"]).stdout.strip()
        email = capture_git(git_exe, ["config", "user.email"]).stdout.strip()
        if not name:
            g_name = input("Your Git author name (e.g. Ansh): ").strip() or "PrepLedger Owner"
            run_git(git_exe, ["config", "user.name", g_name])
        if not email:
            g_email = input("Your GitHub email: ").strip() or "owner@example.com"
            run_git(git_exe, ["config", "user.email", g_email])

    # 2. Check remote origin
    rem = capture_git(git_exe, ["remote", "get-url", "origin"])
    if rem.returncode != 0 or not rem.stdout.strip():
        repo_url = input("Paste your GitHub repository URL: ").strip()
        if not repo_url:
            sys.exit(1)
        run_git(git_exe, ["remote", "add", "origin", repo_url])
    else:
        print(f"Remote origin : {rem.stdout.strip()}")

    branch_res = capture_git(git_exe, ["branch", "--show-current"])
    branch = branch_res.stdout.strip() or "main"

    # Fetch origin and align local branch on top of origin/<branch> without rebase conflicts
    if capture_git(git_exe, ["fetch", "origin", branch]).returncode == 0:
        ahead_behind = capture_git(git_exe, ["rev-list", "--left-right", "--count", f"origin/{branch}...HEAD"])
        mb = capture_git(git_exe, ["merge-base", "HEAD", f"origin/{branch}"])
        behind = 0
        if ahead_behind.returncode == 0 and ahead_behind.stdout.strip():
            parts = ahead_behind.stdout.strip().split()
            if len(parts) == 2:
                behind = int(parts[0])
        if mb.returncode != 0 or behind > 0:
            print(f"[INFO] Aligning local files onto latest origin/{branch}...")
            run_git(git_exe, ["reset", "--soft", f"origin/{branch}"])

    # 2b. Rebuild frontend dist bundles if Node/npm is available
    npm_exe = shutil.which("npm") or (r"C:\Program Files\nodejs\npm.cmd" if os.path.isfile(r"C:\Program Files\nodejs\npm.cmd") else None)
    if npm_exe and os.path.isdir(os.path.join(ROOT_DIR, "node_modules")):
        print("[+] Rebuilding frontend dist bundles...")
        bld = subprocess.run([npm_exe, "run", "build"], cwd=ROOT_DIR, text=True)
        if bld.returncode != 0:
            raise RuntimeError("npm run build failed; aborting push.")

    # 3. Stage changes & guard against accidental secrets/DB files (allow deletions of tracked DBs)
    run_git(git_exe, ["add", "-A"])
    added_or_mod = capture_git(git_exe, ["diff", "--cached", "--name-only", "--diff-filter=ACMR"]).stdout.splitlines()
    for f in added_or_mod:
        base = os.path.basename(f).lower()
        is_db = base.endswith((".db", ".db-shm", ".db-wal", ".sqlite", ".sqlite3"))
        is_env = base == ".env" or base.startswith(".env.")
        if (base in SENSITIVE_FILES or is_db or is_env) and base != ".env.example":
            print(f"[SECURITY BLOCK] Refusing to push sensitive/DB file: {f}")
            run_git(git_exe, ["reset", "HEAD", "--", f], check=False)
            sys.exit(1)

    staged = capture_git(git_exe, ["diff", "--cached", "--name-only"]).stdout.splitlines()

    if not staged:
        print("[INFO] No local file changes to commit. Pushing any unpushed commits...")
    else:
        print(f"[+] {len(staged)} file(s) staged for commit.")
        default_msg = f"Update PrepLedger ({datetime.now().strftime('%Y-%m-%d %H:%M')})"
        if "--auto" in sys.argv:
            msg = default_msg
        else:
            user_msg = input(f"Commit message [Enter for '{default_msg}']: ").strip()
            msg = user_msg or default_msg
        run_git(git_exe, ["commit", "-m", msg])

    # 4. Push to GitHub
    print(f"[+] Pushing branch '{branch}' to origin...")
    run_git(git_exe, ["push", "-u", "origin", branch])
    print("\n[SUCCESS] Updates pushed to GitHub! Render auto-deploy will start if connected.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"\n[FAILED] {exc}")
        sys.exit(1)
