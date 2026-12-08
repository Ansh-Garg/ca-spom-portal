import os
import shutil
import zipfile
import filecmp

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
DESKTOP_DIR = os.path.expanduser(r"~\Desktop")
DEST_DIR = os.path.join(DESKTOP_DIR, "ca-spom-portal-render")
ZIP_PATH = os.path.join(DESKTOP_DIR, "ca-spom-portal-render.zip")

EXCLUDE_DIRS = {'__pycache__', 'backups', '.git', '.pytest_cache', 'node_modules', 'test-results'}
EXCLUDE_FILES = {
    'start_server.bat', 'sync_render.py', 'sync_render.bat',
    '.env', '.env.local', 'spom_portal.db', 'spom_portal.db-shm', 'spom_portal.db-wal',
    'spom.db', 'scratch_search.py', 'check_js.py', 'test_server_live.py', 'verify_full_process_flows.py',
    'Thumbs.db', '.DS_Store',
}
INCLUDE_DOTFILES = {'.gitignore', '.editorconfig', '.pre-commit-config.yaml'}
INCLUDE_DIRS = ['app', 'public', 'docs', 'scripts', 'tests', '.github']


def _should_skip_file(name):
    if name in EXCLUDE_FILES or name.endswith(('.pyc', '.pyo', '.db', '.db-shm', '.db-wal')):
        return True
    if name.startswith('.') and name not in INCLUDE_DOTFILES:
        return True
    return False


def _sync_file(src_path, dest_path, rel_label, updated_files):
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    if not os.path.exists(dest_path) or not filecmp.cmp(src_path, dest_path, shallow=False):
        shutil.copy2(src_path, dest_path)
        updated_files.append(rel_label)


def sync():
    print("=" * 60)
    print(" CA FINAL SPOM PORTAL - AUTOMATIC RENDER SYNC")
    print("=" * 60)
    print(f"Source Folder : {SRC_DIR}")
    print(f"Render Target : {DEST_DIR}")
    print("-" * 60)

    os.makedirs(DEST_DIR, exist_ok=True)
    updated_files = []

    # 1. Sync root files
    for item in sorted(os.listdir(SRC_DIR)):
        s = os.path.join(SRC_DIR, item)
        if not os.path.isfile(s) or _should_skip_file(item):
            continue
        _sync_file(s, os.path.join(DEST_DIR, item), item, updated_files)

    # 2. Recursively sync all application, static, docs, scripts, and test directories
    for folder in INCLUDE_DIRS:
        src_root = os.path.join(SRC_DIR, folder)
        if not os.path.isdir(src_root):
            continue
        for root, dirs, files in os.walk(src_root):
            dirs[:] = [d for d in sorted(dirs) if d not in EXCLUDE_DIRS]
            for file in sorted(files):
                if _should_skip_file(file):
                    continue
                s = os.path.join(root, file)
                rel = os.path.relpath(s, SRC_DIR)
                _sync_file(s, os.path.join(DEST_DIR, rel), rel, updated_files)

    # 3. Re-build fresh ZIP archive (excluding secrets/caches)
    print("\n[+] Building fresh ZIP package for GitHub/Render...")
    with zipfile.ZipFile(ZIP_PATH, 'w', zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(DEST_DIR):
            dirs[:] = [d for d in sorted(dirs) if d not in EXCLUDE_DIRS]
            for file in sorted(files):
                if _should_skip_file(file):
                    continue
                if file.endswith('.bat') and 'sync' in file:
                    continue
                full_path = os.path.join(root, file)
                rel_path = os.path.relpath(full_path, DEST_DIR)
                zf.write(full_path, rel_path)

    print("-" * 60)
    if updated_files:
        print(f"[SUCCESS] Found and synchronized {len(updated_files)} updated file(s):")
        for f in updated_files:
            print(f"   -> {f}")
    else:
        print("[INFO] Everything is already 100% up to date! No files modified.")

    print(f"\n[OK] Ready-to-upload folder: {DEST_DIR}")
    print(f"[OK] Ready-to-upload ZIP   : {ZIP_PATH} ({round(os.path.getsize(ZIP_PATH) / 1024, 1)} KB)")
    print("=" * 60)
    print("You can now safely upload these to GitHub to update your Render website.")


if __name__ == '__main__':
    sync()
