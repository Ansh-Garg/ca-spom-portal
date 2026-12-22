"""Idempotent loader for exported content tables in data/*.json."""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import database

TABLES = ["chapters", "mcqs", "topics", "handbook_content", "research_records", "syllabus_versions"]


def load_all(data_dir: str | None = None) -> dict[str, int]:
    d_dir = data_dir or os.path.join(ROOT, "data")
    database.init_db()
    conn = database.get_db_connection()
    cur = conn.cursor()
    inserted: dict[str, int] = {}
    try:
        for tbl in TABLES:
            path = os.path.join(d_dir, f"{tbl}.json")
            if not os.path.exists(path):
                continue
            rows = json.load(open(path, "r", encoding="utf-8"))
            if not rows:
                inserted[tbl] = 0
                continue
            cols = [c for c in rows[0].keys()]
            placeholders = ", ".join(["?"] * len(cols))
            col_list = ", ".join(cols)
            sql = f"INSERT INTO {tbl} ({col_list}) VALUES ({placeholders}) ON CONFLICT DO NOTHING"
            count_before_cur = conn.cursor()
            count_before_cur.execute(f"SELECT COUNT(*) AS c FROM {tbl}")
            before = dict(count_before_cur.fetchone())["c"]
            for r in rows:
                cur.execute(sql, tuple(r.get(c) for c in cols))
            conn.commit()
            count_before_cur.execute(f"SELECT COUNT(*) AS c FROM {tbl}")
            after = dict(count_before_cur.fetchone())["c"]
            inserted[tbl] = after - before
        return inserted
    finally:
        conn.close()


if __name__ == "__main__":
    res = load_all()
    print("Loaded new rows:", res)
