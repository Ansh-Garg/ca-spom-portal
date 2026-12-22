"""Verify that fresh DB load via data/*.json matches expected row counts in data/manifest.json."""
from __future__ import annotations

import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def main():
    tmp_dir = tempfile.mkdtemp(prefix="pl_seed_verify_")
    os.environ["DATABASE_URL"] = "sqlite"
    os.environ["DIRECT_DATABASE_URL"] = "sqlite"

    import config
    import database
    config.DATABASE_URL = "sqlite"
    config.DIRECT_DATABASE_URL = "sqlite"
    config.IS_POSTGRES = False
    database.DB_FILE = os.path.join(tmp_dir, "verify.db")

    from scripts.load_seed_data import load_all
    load_all(os.path.join(ROOT, "data"))

    manifest = json.load(open(os.path.join(ROOT, "data", "manifest.json"), "r", encoding="utf-8"))
    expected = manifest["counts"]
    conn = database.get_db_connection()
    cur = conn.cursor()
    for tbl, exp_cnt in expected.items():
        cur.execute(f"SELECT COUNT(*) AS c FROM {tbl}")
        actual = dict(cur.fetchone())["c"]
        print(f"  {tbl}: actual={actual} expected>={exp_cnt}")
        assert actual >= exp_cnt, f"{tbl} count {actual} < expected {exp_cnt}"
    conn.close()
    print("SEED DATA COUNT VERIFICATION PASSED!")


if __name__ == "__main__":
    main()
