"""Unified idempotent seeder for all CA Final & SPOM curated trap MCQ banks.

Supports:
- New papers (AFM, IBS with multi-question case scenarios)
- Expanded papers (AUDIT, DT, IDT, FR, SPOM Set A, SPOM Set B)
- Safe legacy data hygiene (B_TOC -> B_MBE re-link, exact zero-attempt duplicate removal)
- Strict pre-insert audit gate via app.domain.content_audit.audit_mcq()
- Dual SQLite / Neon PostgreSQL compatibility (zero lastrowid assumptions)
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import database
from app.domain.content_audit import audit_mcq

SEED_MANIFEST: list[dict[str, Any]] = [
    {"code": "AFM", "subject_code": "AFM", "file": "ca_final_afm_seed.json", "publish": True, "upsert_chapters": True},
    {"code": "IBS", "subject_code": "IBS", "file": "ca_final_ibs_seed.json", "publish": True, "upsert_chapters": True},
    {"code": "AUDIT", "subject_code": "AUDIT", "file": "ca_final_audit_seed.json", "publish": True, "upsert_chapters": True},
    {"code": "DT", "subject_code": "DT", "file": "ca_final_dt_seed.json", "publish": True, "upsert_chapters": True},
    {"code": "IDT", "subject_code": "IDT", "file": "ca_final_idt_seed.json", "publish": True, "upsert_chapters": True},
    {"code": "FR", "subject_code": "FR", "file": "ca_final_fr_expansion_seed.json", "publish": True, "upsert_chapters": False},
    {"code": "A", "subject_code": "LAW_SPOM", "file": "spom_a_expansion_seed.json", "publish": True, "upsert_chapters": False},
    {"code": "B", "subject_code": "SCPM_SPOM", "file": "spom_b_expansion_seed.json", "publish": True, "upsert_chapters": False},
    {"code": "CONCEPTUAL", "multi_paper": True, "file": "conceptual_framework_seed.json", "publish": False, "upsert_chapters": False},
]


def _resolve_subject_id(cur: Any, subject_code: str) -> int:
    cur.execute("SELECT id FROM subjects WHERE UPPER(code) = ?", (subject_code.upper(),))
    row = cur.fetchone()
    if not row:
        raise RuntimeError(f"Subject row not found in subjects table: {subject_code}")
    return int(dict(row)["id"])


def repair_legacy_hygiene(cur: Any) -> dict[str, int]:
    """Fix known legacy chapter-mapping, subject_id backfill, and zero-attempt exact-duplicate anomalies safely."""
    repaired_ch = 0
    backfilled_sub = 0
    deduped = 0

    # 0. Backfill NULL subject_id on legacy SPOM A/B chapters so /api/v1/subjects chapter_count is exact
    for s_set, s_code in (("A", "LAW_SPOM"), ("B", "SCPM_SPOM")):
        cur.execute("SELECT id FROM subjects WHERE UPPER(code) = ?", (s_code,))
        s_row = cur.fetchone()
        if s_row:
            sid = int(dict(s_row)["id"])
            cur.execute("UPDATE chapters SET subject_id = ? WHERE set_name = ? AND subject_id IS NULL", (sid, s_set))
            backfilled_sub += max(0, int(cur.rowcount or 0))

    # 1. Re-link SPOM Set B orphan chapter_code='B_TOC' -> 'B_MBE' (Modern Business Environment & Lean Systems)
    cur.execute("SELECT id FROM chapters WHERE set_name = 'B' AND code = 'B_MBE'")
    mbe_row = cur.fetchone()
    if mbe_row:
        mbe_id = int(dict(mbe_row)["id"])
        cur.execute(
            "UPDATE mcqs SET chapter_code = 'B_MBE', chapter_id = ? WHERE set_name = 'B' AND chapter_code = 'B_TOC'",
            (mbe_id,),
        )
        repaired_ch += max(0, int(cur.rowcount or 0))

    # 1b. Retire superseded outdated-law IDT stems (only if zero attempt_events / question_state)
    superseded_idt_stems = (
        ("IDT", "A manufacturer grants a 5% post-supply year-end turnover discount to a distributor under a clause that was NOT stipulated in any agreement existing at or before the time of supply. The manufacturer issues a GST credit note. Can this discount be deducted from the taxable Value of Supply under Section 15(3)(b)?"),
        ("IDT", "A retail chain sells a multi-purpose gift voucher redeemable across clothing (12%), electronics (18%), and groceries (5%). Under Section 12(4) / 13(4), when is the Time of Supply?"),
    )
    for s_set, old_q in superseded_idt_stems:
        cur.execute("SELECT id FROM mcqs WHERE set_name = ? AND question = ?", (s_set, old_q))
        for sr_row in cur.fetchall():
            old_id = int(dict(sr_row)["id"])
            cur.execute("SELECT COUNT(*) AS c FROM attempt_events WHERE question_id = ?", (old_id,))
            ref_ae = int(dict(cur.fetchone())["c"])
            cur.execute("SELECT COUNT(*) AS c FROM question_state WHERE question_id = ?", (old_id,))
            ref_qs = int(dict(cur.fetchone())["c"])
            if ref_ae == 0 and ref_qs == 0:
                cur.execute("DELETE FROM mcqs WHERE id = ?", (old_id,))
                deduped += max(0, int(cur.rowcount or 0))
            else:
                cur.execute("UPDATE mcqs SET visibility = 'hidden', review_status = 'rejected' WHERE id = ?", (old_id,))

    # 2. Remove exact word-for-word duplicate rows only if the older duplicate has zero attempt_events / question_state
    cur.execute(
        """
        SELECT set_name, question, COUNT(*) AS c
        FROM mcqs
        GROUP BY set_name, question
        HAVING COUNT(*) > 1
        """
    )
    dups = [dict(r) for r in cur.fetchall()]
    for dup in dups:
        cur.execute(
            "SELECT id FROM mcqs WHERE set_name = ? AND question = ? ORDER BY id DESC",
            (dup["set_name"], dup["question"]),
        )
        ids = [int(dict(r)["id"]) for r in cur.fetchall()]
        for old_id in ids[1:]:
            cur.execute("SELECT COUNT(*) AS c FROM attempt_events WHERE question_id = ?", (old_id,))
            ref_ae = int(dict(cur.fetchone())["c"])
            cur.execute("SELECT COUNT(*) AS c FROM question_state WHERE question_id = ?", (old_id,))
            ref_qs = int(dict(cur.fetchone())["c"])
            if ref_ae == 0 and ref_qs == 0:
                cur.execute("DELETE FROM mcqs WHERE id = ?", (old_id,))
                deduped += max(0, int(cur.rowcount or 0))

    return {"repaired_chapters": repaired_ch, "backfilled_subject_ids": backfilled_sub, "deduped_mcqs": deduped}


def seed_single_bank(
    json_filename: str,
    subject_code: str,
    publish: bool = True,
    upsert_chapters: bool = True,
    conn: Any | None = None,
) -> dict[str, Any]:
    seed_path = os.path.join(ROOT, "data", json_filename)
    if not os.path.exists(seed_path):
        return {"file": json_filename, "skipped_missing": True}

    with open(seed_path, "r", encoding="utf-8") as f:
        payload = json.load(f)

    set_name = payload["set_name"]
    owns_conn = conn is None
    if owns_conn:
        database.init_db()
        conn = database.get_db_connection()
    cur = conn.cursor()

    try:
        subject_id = _resolve_subject_id(cur, subject_code)
        if publish:
            cur.execute("UPDATE subjects SET is_published = 1 WHERE id = ?", (subject_id,))

        ch_inserted = 0
        ch_id_map: dict[str, int] = {}

        # Load existing chapters for this set_name
        cur.execute("SELECT id, code, section_group FROM chapters WHERE set_name = ?", (set_name,))
        sec_group_map: dict[str, str] = {}
        for row in cur.fetchall():
            rd = dict(row)
            ch_id_map[rd["code"]] = int(rd["id"])
            sec_group_map[rd["code"]] = rd.get("section_group") or ""

        if upsert_chapters:
            for ch in payload.get("chapters", []):
                sec_group_map[ch["code"]] = ch["section_group"]
                if ch["code"] in ch_id_map:
                    ch_id = ch_id_map[ch["code"]]
                    cur.execute(
                        """
                        UPDATE chapters
                        SET name = ?, section_group = ?, weightage = ?, description = ?, order_seq = ?, subject_id = ?, set_name = ?
                        WHERE id = ?
                        """,
                        (
                            ch["name"],
                            ch["section_group"],
                            ch["weightage"],
                            ch.get("description", ""),
                            ch["order_seq"],
                            subject_id,
                            set_name,
                            ch_id,
                        ),
                    )
                else:
                    cur.execute(
                        """
                        INSERT INTO chapters (set_name, code, name, section_group, weightage, description, youtube_review_tips, icai_resource_link, order_seq, subject_id)
                        VALUES (?, ?, ?, ?, ?, ?, '', 'https://boslive.icai.org/', ?, ?)
                        """,
                        (
                            set_name,
                            ch["code"],
                            ch["name"],
                            ch["section_group"],
                            ch["weightage"],
                            ch.get("description", ""),
                            ch["order_seq"],
                            subject_id,
                        ),
                    )
                    cur.execute("SELECT id FROM chapters WHERE code = ?", (ch["code"],))
                    ch_id_map[ch["code"]] = int(dict(cur.fetchone())["id"])
                    ch_inserted += 1

        # Build case scenario lookup if present (e.g., IBS integrated case studies)
        cases_map: dict[str, str] = {}
        for cs in payload.get("case_studies", []):
            cases_map[cs["id"]] = cs["scenario"]

        mcq_inserted = 0
        mcq_updated = 0
        audit_failures: list[str] = []
        default_src_label = payload.get("source_label", "ICAI BoS New Scheme Study Material, RTP & MTP")
        default_src_tag = payload.get("source_tag", "ICAI BoS SM/RTP/MTP")
        default_attempt = payload.get("attempt", "May 2027")

        for m in payload.get("mcqs", []):
            ch_code = m["chapter_code"]
            if ch_code not in ch_id_map:
                raise KeyError(f"{json_filename}: chapter_code '{ch_code}' not found for set_name='{set_name}'")
            ch_id = ch_id_map[ch_code]
            sec_group = m.get("section_group") or sec_group_map.get(ch_code) or set_name
            case_scenario = m.get("case_scenario") or (cases_map.get(m["case_id"], "") if m.get("case_id") else "")
            is_case_study = 1 if (m.get("is_case_study") or case_scenario) else 0
            src_label = m.get("source_label") or default_src_label
            src_tag = m.get("source_tag") or default_src_tag
            attempt = m.get("attempt") or default_attempt

            probe = {
                "id": f"seed:{set_name}:{ch_code}:{m['topic']}",
                "set_name": set_name,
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

            cur.execute(
                "SELECT id FROM mcqs WHERE set_name = ? AND chapter_code = ? AND question = ?",
                (set_name, ch_code, m["question"]),
            )
            ex = cur.fetchone()
            if ex:
                ex_id = int(dict(ex)["id"])
                cur.execute(
                    """
                    UPDATE mcqs
                    SET topic = ?, section_group = ?, option_a = ?, option_b = ?, option_c = ?, option_d = ?,
                        correct_option = ?, marks = ?, explanation = ?, section_ref = ?, exam_tip = ?,
                        source_tag = ?, difficulty = ?, is_case_study = ?, case_scenario = ?,
                        why_incorrect_a = ?, why_incorrect_b = ?, why_incorrect_c = ?, why_incorrect_d = ?,
                        source_url_or_ref = ?, subject_id = ?, chapter_id = ?, attempt = ?
                    WHERE id = ?
                    """,
                    (
                        m["topic"], sec_group, m["option_a"], m["option_b"], m["option_c"], m["option_d"],
                        m["correct_option"], int(m.get("marks", 2)), m["explanation"], m.get("section_ref", ""),
                        m.get("exam_tip", ""), src_tag, m.get("difficulty", "Moderate"),
                        is_case_study, case_scenario,
                        m.get("why_incorrect_a", ""), m.get("why_incorrect_b", ""),
                        m.get("why_incorrect_c", ""), m.get("why_incorrect_d", ""),
                        src_label, subject_id, ch_id, attempt, ex_id,
                    ),
                )
                mcq_updated += 1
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
                    ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?,
                    ?, ?, ?, 0,
                    ?, ?, ?, ?,
                    ?, 'needs_review', 'global', ?, ?,
                    'ICAI', ?
                )
                """,
                (
                    set_name, sec_group, ch_code, m["topic"], m["question"],
                    m["option_a"], m["option_b"], m["option_c"], m["option_d"], m["correct_option"],
                    int(m.get("marks", 2)), m["explanation"], m.get("section_ref", ""), m.get("exam_tip", ""), src_tag,
                    m.get("difficulty", "Moderate"), is_case_study, case_scenario,
                    m.get("why_incorrect_a", ""), m.get("why_incorrect_b", ""),
                    m.get("why_incorrect_c", ""), m.get("why_incorrect_d", ""),
                    src_label, subject_id, ch_id, attempt,
                ),
            )
            mcq_inserted += 1

        if audit_failures:
            raise ValueError(f"{json_filename} failed quality audit gates:\n" + "\n".join(audit_failures))

        if owns_conn:
            conn.commit()
        return {
            "file": json_filename,
            "set_name": set_name,
            "subject_id": subject_id,
            "chapters_inserted": ch_inserted,
            "mcqs_inserted": mcq_inserted,
            "mcqs_updated": mcq_updated,
        }
    finally:
        if owns_conn and conn is not None:
            conn.close()


def seed_multi_paper_bank(json_filename: str, conn: Any | None = None) -> dict[str, Any]:
    """Seed a cross-paper tagged bank (e.g., Conceptual Framework) where each MCQ names its own set_name/subject_code."""
    seed_path = os.path.join(ROOT, "data", json_filename)
    if not os.path.exists(seed_path):
        return {"file": json_filename, "skipped_missing": True}
    with open(seed_path, "r", encoding="utf-8") as f:
        payload = json.load(f)

    owns_conn = conn is None
    if owns_conn:
        database.init_db()
        conn = database.get_db_connection()
    cur = conn.cursor()

    try:
        sub_cache: dict[str, int] = {}
        ch_cache: dict[tuple[str, str], tuple[int, str]] = {}
        default_src_label = payload.get("source_label", "ICAI Conceptual Frameworks & Core Doctrines")
        default_src_tag = payload.get("source_tag", "Conceptual Framework")
        default_attempt = payload.get("attempt", "May 2027")
        mcq_inserted = 0
        mcq_updated = 0
        audit_failures: list[str] = []

        for m in payload.get("mcqs", []):
            set_name = m["set_name"]
            sub_code = m["subject_code"]
            ch_code = m["chapter_code"]
            if sub_code not in sub_cache:
                sub_cache[sub_code] = _resolve_subject_id(cur, sub_code)
            subject_id = sub_cache[sub_code]
            ck = (set_name, ch_code)
            if ck not in ch_cache:
                cur.execute("SELECT id, section_group FROM chapters WHERE set_name = ? AND code = ?", (set_name, ch_code))
                cr = cur.fetchone()
                if not cr:
                    raise KeyError(f"{json_filename}: chapter {set_name}/{ch_code} not found")
                crd = dict(cr)
                ch_cache[ck] = (int(crd["id"]), crd.get("section_group") or set_name)
            ch_id, sec_group = ch_cache[ck]
            src_tag = m.get("source_tag") or default_src_tag
            src_label = m.get("source_label") or default_src_label
            attempt = m.get("attempt") or default_attempt

            probe = {
                "id": f"seed:{json_filename}:{set_name}:{ch_code}:{m['topic']}",
                "set_name": set_name,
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

            cur.execute(
                "SELECT id FROM mcqs WHERE set_name = ? AND chapter_code = ? AND question = ?",
                (set_name, ch_code, m["question"]),
            )
            ex = cur.fetchone()
            if ex:
                ex_id = int(dict(ex)["id"])
                cur.execute(
                    """
                    UPDATE mcqs
                    SET topic = ?, section_group = ?, option_a = ?, option_b = ?, option_c = ?, option_d = ?,
                        correct_option = ?, marks = ?, explanation = ?, section_ref = ?, exam_tip = ?,
                        source_tag = ?, difficulty = ?, why_incorrect_a = ?, why_incorrect_b = ?,
                        why_incorrect_c = ?, why_incorrect_d = ?, source_url_or_ref = ?,
                        subject_id = ?, chapter_id = ?, attempt = ?
                    WHERE id = ?
                    """,
                    (
                        m["topic"], sec_group, m["option_a"], m["option_b"], m["option_c"], m["option_d"],
                        m["correct_option"], int(m.get("marks", 2)), m["explanation"], m.get("section_ref", ""),
                        m.get("exam_tip", ""), src_tag, m.get("difficulty", "Hard"),
                        m.get("why_incorrect_a", ""), m.get("why_incorrect_b", ""),
                        m.get("why_incorrect_c", ""), m.get("why_incorrect_d", ""),
                        src_label, subject_id, ch_id, attempt, ex_id,
                    ),
                )
                mcq_updated += 1
            else:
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
                        ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?,
                        ?, 0, '', 0,
                        ?, ?, ?, ?,
                        ?, 'needs_review', 'global', ?, ?,
                        'ICAI', ?
                    )
                    """,
                    (
                        set_name, sec_group, ch_code, m["topic"], m["question"],
                        m["option_a"], m["option_b"], m["option_c"], m["option_d"], m["correct_option"],
                        int(m.get("marks", 2)), m["explanation"], m.get("section_ref", ""), m.get("exam_tip", ""), src_tag,
                        m.get("difficulty", "Hard"),
                        m.get("why_incorrect_a", ""), m.get("why_incorrect_b", ""),
                        m.get("why_incorrect_c", ""), m.get("why_incorrect_d", ""),
                        src_label, subject_id, ch_id, attempt,
                    ),
                )
                mcq_inserted += 1

        if audit_failures:
            raise ValueError(f"{json_filename} failed quality audit gates:\n" + "\n".join(audit_failures))
        if owns_conn:
            conn.commit()
        return {"file": json_filename, "multi_paper": True, "mcqs_inserted": mcq_inserted, "mcqs_updated": mcq_updated}
    finally:
        if owns_conn and conn is not None:
            conn.close()


def needs_startup_sync(cur: Any) -> list[dict[str, Any]]:
    """Fast startup probe: return manifest entries that have missing chapters, MCQs, or unpublished flag."""
    pending: list[dict[str, Any]] = []
    for entry in SEED_MANIFEST:
        seed_path = os.path.join(ROOT, "data", entry["file"])
        if not os.path.exists(seed_path):
            continue
        with open(seed_path, "r", encoding="utf-8") as sf:
            meta = json.load(sf)
        if entry.get("multi_paper"):
            cur.execute("SELECT set_name, question FROM mcqs WHERE source_tag = ?", (meta.get("source_tag", "Conceptual Framework"),))
            existing_pairs = {(dict(r)["set_name"], dict(r)["question"]) for r in cur.fetchall()}
            if any((m["set_name"], m["question"]) not in existing_pairs for m in meta.get("mcqs", [])):
                pending.append(entry)
            continue
        set_name = meta["set_name"]
        exp_ch = len(meta.get("chapters") or [])
        exp_mcqs = len(meta.get("mcqs") or [])
        cur.execute("SELECT id, is_published FROM subjects WHERE UPPER(code) = ?", (entry["subject_code"].upper(),))
        sr = cur.fetchone()
        if not sr:
            continue
        is_pub = bool(dict(sr).get("is_published"))
        if entry["publish"] and not is_pub:
            pending.append(entry)
            continue
        if exp_ch:
            cur.execute("SELECT COUNT(*) AS c FROM chapters WHERE set_name = ?", (set_name,))
            if int(dict(cur.fetchone())["c"]) < exp_ch:
                pending.append(entry)
                continue
        if exp_mcqs:
            # Verify all curated stems exist (handles expansions to already-seeded papers cleanly)
            cur.execute("SELECT question FROM mcqs WHERE set_name = ?", (set_name,))
            existing_qs = {dict(r)["question"] for r in cur.fetchall()}
            if any(m["question"] not in existing_qs for m in meta.get("mcqs", [])):
                pending.append(entry)
    return pending


def seed_all(only_pending: bool = False) -> dict[str, Any]:
    database.init_db()
    conn = database.get_db_connection()
    cur = conn.cursor()
    try:
        hygiene = repair_legacy_hygiene(cur)
        targets = needs_startup_sync(cur) if only_pending else SEED_MANIFEST
        results = []
        for entry in targets:
            if entry.get("multi_paper"):
                res = seed_multi_paper_bank(json_filename=entry["file"], conn=conn)
            else:
                res = seed_single_bank(
                    json_filename=entry["file"],
                    subject_code=entry["subject_code"],
                    publish=bool(entry["publish"]),
                    upsert_chapters=bool(entry["upsert_chapters"]),
                    conn=conn,
                )
            results.append(res)
        conn.commit()
        database._invalidate_subject_ctx_cache()
        return {"hygiene": hygiene, "banks": results}
    finally:
        conn.close()


if __name__ == "__main__":
    summary = seed_all(only_pending=False)
    print("Subject bank seed complete:", json.dumps(summary, indent=2))
