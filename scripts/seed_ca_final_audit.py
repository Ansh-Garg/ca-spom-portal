"""Idempotent seeder for CA Final Paper 3 (AUDIT) — 19 official chapters & 30 high-yield trap MCQs.

Works cleanly on both local SQLite and PostgreSQL (Neon).
Also verifies every seeded MCQ against app.domain.content_audit.audit_mcq()
so zero answer-key, explanation, distractor, or chapter-mapping blockers exist.
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import database
from app.domain.content_audit import audit_mcq


def seed_audit(publish: bool = True) -> dict[str, int]:
    seed_path = os.path.join(ROOT, "data", "ca_final_audit_seed.json")
    with open(seed_path, "r", encoding="utf-8") as f:
        payload = json.load(f)

    database.init_db()
    conn = database.get_db_connection()
    cur = conn.cursor()

    try:
        # Resolve AUDIT subject_id
        cur.execute("SELECT id FROM subjects WHERE UPPER(code) = 'AUDIT'")
        sub_row = cur.fetchone()
        if not sub_row:
            raise RuntimeError("AUDIT subject row not found in subjects table.")
        subject_id = int(dict(sub_row)["id"])

        if publish:
            cur.execute("UPDATE subjects SET is_published = 1 WHERE id = ?", (subject_id,))

        ch_inserted = 0
        ch_id_map: dict[str, int] = {}
        for ch in payload["chapters"]:
            cur.execute("SELECT id FROM chapters WHERE code = ?", (ch["code"],))
            ex = cur.fetchone()
            if ex:
                ch_id = int(dict(ex)["id"])
                ch_id_map[ch["code"]] = ch_id
                cur.execute(
                    "UPDATE chapters SET name = ?, section_group = ?, weightage = ?, description = ?, order_seq = ?, subject_id = ?, set_name = 'AUDIT' WHERE id = ?",
                    (ch["name"], ch["section_group"], ch["weightage"], ch.get("description", ""), ch["order_seq"], subject_id, ch_id),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO chapters (set_name, code, name, section_group, weightage, description, youtube_review_tips, icai_resource_link, order_seq, subject_id)
                    VALUES ('AUDIT', ?, ?, ?, ?, ?, '', 'https://boslive.icai.org/', ?, ?)
                    """,
                    (ch["code"], ch["name"], ch["section_group"], ch["weightage"], ch.get("description", ""), ch["order_seq"], subject_id),
                )
                cur.execute("SELECT id FROM chapters WHERE code = ?", (ch["code"],))
                ch_id_map[ch["code"]] = int(dict(cur.fetchone())["id"])
                ch_inserted += 1

        mcq_inserted = 0
        mcq_skipped = 0
        audit_failures: list[str] = []
        src_label = payload.get("source_label", "ICAI BoS New Scheme Study Material — Paper 3")

        for m in payload["mcqs"]:
            ch_code = m["chapter_code"]
            ch_id = ch_id_map[ch_code]
            ch_name = next((c["name"] for c in payload["chapters"] if c["code"] == ch_code), ch_code)
            sec_group = next((c["section_group"] for c in payload["chapters"] if c["code"] == ch_code), "Paper 3: Advanced Auditing")

            # Verify quality gate BEFORE inserting
            probe = {
                "id": f"seed:{ch_code}:{m['topic']}",
                "set_name": "AUDIT",
                "chapter_code": ch_code,
                "chapter_id": ch_id,
                "option_a": m["option_a"],
                "option_b": m["option_b"],
                "option_c": m["option_c"],
                "option_d": m["option_d"],
                "correct_option": m["correct_option"],
                "explanation": m["explanation"],
                "why_incorrect_a": m.get("why_incorrect_a", ""),
                "why_incorrect_b": m.get("why_incorrect_b", ""),
                "why_incorrect_c": m.get("why_incorrect_c", ""),
                "why_incorrect_d": m.get("why_incorrect_d", ""),
                "section_ref": m.get("section_ref", ""),
                "source_url_or_ref": src_label,
                "review_status": "needs_review",
            }
            chk = audit_mcq(probe)
            if not chk["can_approve"]:
                audit_failures.append(f"{probe['id']}: {chk['issues']}")

            # Idempotent check by (set_name, chapter_code, question)
            cur.execute(
                "SELECT id FROM mcqs WHERE set_name = 'AUDIT' AND chapter_code = ? AND question = ?",
                (ch_code, m["question"]),
            )
            if cur.fetchone():
                mcq_skipped += 1
                continue

            cur.execute(
                """
                INSERT INTO mcqs (
                    set_name, section_group, chapter_code, topic, question,
                    option_a, option_b, option_c, option_d, correct_option,
                    marks, explanation, section_ref, exam_tip, source_tag,
                    difficulty, is_case_study, case_scenario, is_user_uploaded,
                    why_incorrect_a, why_incorrect_b, why_incorrect_c, why_incorrect_d,
                    source_url_or_ref, review_status, visibility, subject_id, chapter_id,
                    source, attempt
                ) VALUES (
                    'AUDIT', ?, ?, ?, ?,
                    ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, 'ICAI BoS New Scheme',
                    ?, 0, '', 0,
                    ?, ?, ?, ?,
                    ?, 'needs_review', 'global', ?, ?,
                    'ICAI', 'May 2027'
                )
                """,
                (
                    sec_group, ch_code, m["topic"], m["question"],
                    m["option_a"], m["option_b"], m["option_c"], m["option_d"], m["correct_option"],
                    int(m.get("marks", 2)), m["explanation"], m.get("section_ref", ""), m.get("exam_tip", ""),
                    m.get("difficulty", "Moderate"),
                    m.get("why_incorrect_a", ""), m.get("why_incorrect_b", ""), m.get("why_incorrect_c", ""), m.get("why_incorrect_d", ""),
                    src_label, subject_id, ch_id,
                ),
            )
            mcq_inserted += 1

        if audit_failures:
            raise ValueError("Seed failed quality audit gates:\n" + "\n".join(audit_failures))

        conn.commit()
        return {
            "subject_id": subject_id,
            "chapters_total": len(payload["chapters"]),
            "chapters_inserted": ch_inserted,
            "mcqs_inserted": mcq_inserted,
            "mcqs_skipped": mcq_skipped,
        }
    finally:
        conn.close()


if __name__ == "__main__":
    result = seed_audit(publish=True)
    print("CA Final Audit seed complete:", result)
