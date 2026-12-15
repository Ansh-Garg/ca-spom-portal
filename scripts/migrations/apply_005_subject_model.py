"""
Apply and verify Migration 005 (CA Final Syllabus Subject Model) on both SQLite and configured DB.
Usage:
    python scripts/migrations/apply_005_subject_model.py
"""
from __future__ import annotations

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def verify_db(label: str):
    import database

    database.init_db()
    conn = database.get_db_connection()
    cur = conn.cursor()

    cur.execute(
        """
        SELECT id, code, name, paper_number, is_published
        FROM subjects
        ORDER BY paper_number ASC, id ASC
        """
    )
    subjects = cur.fetchall()
    print(f"\n[{label}] Subjects seeded ({len(subjects)}):")
    for row in subjects:
        r = dict(row) if hasattr(row, "keys") else {
            "id": row[0], "code": row[1], "name": row[2], "paper_number": row[3], "is_published": row[4]
        }
        cur.execute("SELECT COUNT(*) AS cnt FROM chapters WHERE subject_id = ?", (r["id"],))
        ch_row = cur.fetchone()
        ch_cnt = ch_row["cnt"] if hasattr(ch_row, "keys") else ch_row[0]
        cur.execute("SELECT COUNT(*) AS cnt FROM mcqs WHERE subject_id = ?", (r["id"],))
        mcq_row = cur.fetchone()
        mcq_cnt = mcq_row["cnt"] if hasattr(mcq_row, "keys") else mcq_row[0]
        print(
            f"  - id={r['id']} code={r['code']} paper={r['paper_number']} "
            f"published={bool(r['is_published'])} chapters={ch_cnt} mcqs={mcq_cnt} name={r['name']}"
        )

    assert len(subjects) == 8, f"[{label}] Expected 8 subjects, got {len(subjects)}"

    # Spot-check 20 MCQs resolve identically under old set and new subject_id / mcq_sets_v
    cur.execute(
        """
        SELECT m.id, m.set_name, m.subject_id, m.question, s.code, v.legacy_set AS view_set_type
        FROM mcqs m
        JOIN subjects s ON s.id = m.subject_id
        JOIN mcq_sets_v v ON v.id = m.id
        ORDER BY m.id ASC
        LIMIT 20
        """
    )
    rows = cur.fetchall()
    if rows:
        for row in rows:
            r = dict(row) if hasattr(row, "keys") else {
                "id": row[0], "set_name": row[1], "subject_id": row[2],
                "question": row[3], "code": row[4], "view_set_type": row[5]
            }
            expected_code = "LAW_SPOM" if r["set_name"] == "A" else "SCPM_SPOM"
            assert r["code"] == expected_code, f"MCQ {r['id']} expected {expected_code}, got {r['code']}"
            assert r["view_set_type"] == r["set_name"], f"View mismatch on MCQ {r['id']}"
            sid, legacy_set, _ = database.resolve_subject_context(subject_id=r["subject_id"])
            assert sid == r["subject_id"] and legacy_set == r["set_name"]
        print(f"[{label}] Spot-checked {len(rows)} MCQs: old set == subject_id == mcq_sets_v.")
    else:
        print(f"[{label}] Empty MCQs table (schema + 8 subjects verified).")
    conn.close()


if __name__ == "__main__":
    # 1. Verify on configured DB (Neon Postgres or local SQLite)
    verify_db("configured")

    # 2. Verify on fresh temporary SQLite DB
    tmp_dir = tempfile.mkdtemp(prefix="spom_m005_")
    tmp_db = os.path.join(tmp_dir, "test_005.db")
    os.environ["DATABASE_URL"] = "sqlite"
    os.environ["DIRECT_DATABASE_URL"] = "sqlite"
    import config
    import database
    config.DATABASE_URL = "sqlite"
    config.DIRECT_DATABASE_URL = "sqlite"
    config.IS_POSTGRES = False
    database.DB_FILE = tmp_db
    verify_db("fresh_sqlite")
    print("\nMigration 005 verification PASSED on both targets.")
