"""
Off-server Backup & Restore Script for PrepLedger (SQLite & Neon Postgres).
Usage:
  python scripts/backup_restore.py backup [output_dir]
  python scripts/backup_restore.py restore <backup_json_path>
"""
import json
import os
import sys
from datetime import datetime

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

import database  # noqa: E402

BACKUP_TABLES = [
    "chapters", "mcqs", "topics", "handbook_content", "research_records",
    "syllabus_versions", "users", "attempts", "bookmarks", "mistakes_book",
    "question_progress", "flashcard_progress", "topic_revisions", "user_preferences"
]


def backup(out_dir=None):
    database.init_db()
    out_dir = out_dir or os.path.join(ROOT_DIR, "backups")
    os.makedirs(out_dir, exist_ok=True)
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    out_path = os.path.join(out_dir, f"prepledger_backup_{ts}.json")

    conn = database.get_db_connection()
    cur = conn.cursor()
    payload = {"exported_at": datetime.utcnow().isoformat() + "Z", "tables": {}}
    for tbl in BACKUP_TABLES:
        cur.execute(f"SELECT * FROM {tbl}")
        payload["tables"][tbl] = [dict(r) for r in cur.fetchall()]
    conn.close()

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, default=str, ensure_ascii=False)
    print(f"Backup written to {out_path}")
    return out_path


def restore(json_path):
    database.init_db()
    with open(json_path, "r", encoding="utf-8") as f:
        payload = json.load(f)

    conn = database.get_db_connection()
    cur = conn.cursor()
    for tbl, rows in payload.get("tables", {}).items():
        if tbl not in BACKUP_TABLES or not rows:
            continue
        cols = list(rows[0].keys())
        placeholders = ", ".join(["?"] * len(cols))
        col_list = ", ".join(cols)
        for row in rows:
            vals = [row.get(c) for c in cols]
            cur.execute(f"INSERT OR IGNORE INTO {tbl} ({col_list}) VALUES ({placeholders})", vals)
        if database.config.IS_POSTGRES and "id" in cols:
            cur.execute(f"SELECT setval(pg_get_serial_sequence('{tbl}', 'id'), COALESCE((SELECT MAX(id) FROM {tbl}), 1))")
    conn.commit()
    conn.close()
    print(f"Restore completed from {json_path}")


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in ("backup", "restore"):
        print(__doc__)
        sys.exit(1)
    if sys.argv[1] == "backup":
        backup(sys.argv[2] if len(sys.argv) > 2 else None)
    else:
        if len(sys.argv) < 3:
            print("Provide path to backup JSON file.")
            sys.exit(1)
        restore(sys.argv[2])
