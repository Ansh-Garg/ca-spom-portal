"""Restore a PrepLedger backup (redacted JSON or prepledger-enc-v1 encrypted envelope).

Usage:
    python scripts/restore_backup.py path/to/backup.json [--passphrase SECRET] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

import config  # noqa: E402
import database  # noqa: E402
from app.backup_service import decrypt_backup_bytes, list_all_tables  # noqa: E402


def load_backup_payload(path: str, passphrase: str = "") -> dict[str, Any]:
    with open(path, "rb") as f:
        raw = f.read()
    parsed = json.loads(raw.decode("utf-8"))
    if parsed.get("format") == "prepledger-enc-v1":
        if not passphrase:
            raise ValueError("This backup is encrypted. Pass --passphrase.")
        plain = decrypt_backup_bytes(raw, passphrase)
        parsed = json.loads(plain.decode("utf-8"))
    if not isinstance(parsed.get("tables"), dict):
        raise ValueError("Backup file missing 'tables' object.")
    return parsed


def restore_backup(path: str, passphrase: str = "", dry_run: bool = False) -> dict[str, Any]:
    payload = load_backup_payload(path, passphrase=passphrase)
    tables_data: dict[str, list[dict[str, Any]]] = payload["tables"]
    summary: dict[str, int] = {t: len(rows) for t, rows in tables_data.items() if isinstance(rows, list)}
    if dry_run:
        return {"dry_run": True, "redacted": bool(payload.get("redacted", True)), "tables": summary}

    database.init_db()
    restored: dict[str, int] = {}
    with database.db_conn() as conn:
        cur = conn.cursor()
        existing = set(list_all_tables(cur))
        if not config.IS_POSTGRES:
            cur.execute("PRAGMA foreign_keys=OFF")
        try:
            for tbl, rows in tables_data.items():
                if tbl not in existing or not isinstance(rows, list):
                    continue
                q_tbl = f'"{tbl}"' if config.IS_POSTGRES else f"[{tbl}]"
                cur.execute(f"DELETE FROM {q_tbl}")
                if not rows:
                    restored[tbl] = 0
                    continue
                tbl_cols = database._get_table_columns(cur, tbl)
                count = 0
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    cols = [c for c in row.keys() if c in tbl_cols]
                    if not cols:
                        continue
                    col_list = ", ".join(cols)
                    placeholders = ", ".join("?" for _ in cols)
                    cur.execute(
                        f"INSERT INTO {q_tbl} ({col_list}) VALUES ({placeholders})",
                        tuple(row[c] for c in cols),
                    )
                    count += 1
                restored[tbl] = count
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            if not config.IS_POSTGRES:
                cur.execute("PRAGMA foreign_keys=ON")
    return {"dry_run": False, "redacted": bool(payload.get("redacted", True)), "tables": restored}


def main() -> None:
    ap = argparse.ArgumentParser(description="Restore PrepLedger JSON or encrypted backup.")
    ap.add_argument("backup_file", help="Path to backup JSON file")
    ap.add_argument("--passphrase", default="", help="Passphrase for encrypted backups")
    ap.add_argument("--dry-run", action="store_true", help="Validate and inspect without writing")
    args = ap.parse_args()
    res = restore_backup(args.backup_file, passphrase=args.passphrase, dry_run=args.dry_run)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
