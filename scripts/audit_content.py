"""Reproducible academic content audit script (Phase 4).

- Safely backfills missing chapter_id when a unique chapter code + set match exists.
- Never fabricates distractor explanations or silently marks unreviewed MCQs as approved.
- Writes an exact, auditable report to docs/CONTENT_REVIEW.md.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

if not os.environ.get("DATABASE_URL"):
    os.environ["DATABASE_URL"] = "sqlite"

import database  # noqa: E402
from app.domain.content_audit import audit_mcq, summarize_content_audit  # noqa: E402


def main() -> None:
    database.init_db()
    backfilled = 0
    with database.db_conn() as conn:
        cur = conn.cursor()
        # Check if any MCQ is missing chapter_id and matches an existing chapter uniquely
        cur.execute("SELECT id, code, set_name FROM chapters")
        chap_map: dict[tuple[str, str], int] = {}
        for c in cur.fetchall():
            d = dict(c)
            chap_map[(str(d.get("set_name") or "").upper(), str(d.get("code") or "").upper())] = int(d["id"])

        cur.execute("SELECT id, set_name, chapter_code, chapter_id FROM mcqs WHERE chapter_id IS NULL")
        for r in cur.fetchall():
            d = dict(r)
            key = (str(d.get("set_name") or "").upper(), str(d.get("chapter_code") or "").upper())
            cid = chap_map.get(key)
            if cid:
                cur.execute("UPDATE mcqs SET chapter_id = ? WHERE id = ?", (cid, int(d["id"])))
                backfilled += 1
        if backfilled:
            conn.commit()

        cur.execute("""
            SELECT id, set_name, chapter_code, chapter_id, subject_id, topic, question,
                   option_a, option_b, option_c, option_d, correct_option, explanation,
                   why_incorrect_a, why_incorrect_b, why_incorrect_c, why_incorrect_d,
                   source_tag, source_url_or_ref, section_ref, review_status
            FROM mcqs
            ORDER BY id ASC
        """)
        rows = [dict(r) for r in cur.fetchall()]

    summary = summarize_content_audit(rows)
    audits = [audit_mcq(r) for r in rows]

    # Group duplicate stems (normalized first 120 chars)
    seen: dict[str, int] = {}
    dups: list[tuple[int, int, str]] = []
    for r in rows:
        norm = " ".join(str(r.get("question") or "").lower().split())[:120]
        if norm in seen:
            dups.append((seen[norm], int(r["id"]), str(r.get("set_name") or "")))
        else:
            seen[norm] = int(r["id"])

    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "# Academic Content Review Report (`docs/CONTENT_REVIEW.md`)",
        "",
        f"Generated: {ts} by `scripts/audit_content.py` (rule engine: `app/domain/content_audit.py`).",
        "",
        "> Policy: Unreviewed or incomplete questions cannot be approved through `/api/admin/mcq/approve`. No distractor explanations are auto-fabricated.",
        "",
        "## Summary",
        "",
        "| Metric | Count |",
        "| --- | ---: |",
        f"| Total MCQs audited | {summary['total']} |",
        f"| Backfilled `chapter_id` this run | {backfilled} |",
        f"| Currently `approved` | {summary['by_status']['approved']} |",
        f"| Normalized `needs_review` (incl. legacy `Reviewed`) | {summary['by_status']['needs_review']} |",
        f"| Passing all approval gates (`can_approve`) | {summary['approvable']} |",
        f"| Invalid / empty answer keys | {summary['bad_key_count']} |",
        f"| Missing wrong-distractor reasons (MCQs) | {summary['missing_distractors_count']} |",
        f"| Boilerplate distractor reasons (MCQs) | {summary['boilerplate_distractors_count']} |",
        f"| Short / missing explanations (< 40 chars) | {summary['short_explanation_count']} |",
        f"| Missing source or section reference | {summary['missing_source_ref_count']} |",
        f"| Missing `chapter_id` / `chapter_code` mapping | {summary['missing_chapter_map_count']} |",
        f"| Potential duplicate stems | {len(dups)} |",
        f"| Mean quality score (0–100) | {summary['avg_quality_score']} |",
        "",
        "## Missing Distractor Reasons (First 40 MCQs)",
        "",
        "| ID | Set | Chapter | Missing Options | Score |",
        "| ---: | --- | --- | --- | ---: |",
    ]
    miss_rows = [a for a in audits if a["missing_distractors"]][:40]
    for a in miss_rows:
        lines.append(f"| {a['id']} | {a['set_name']} | `{a['chapter_code']}` | {', '.join(a['missing_distractors'])} | {a['quality_score']} |")

    short_rows = [a for a in audits if "short_explanation" in a["issues"] or "missing_explanation" in a["issues"]]
    lines += [
        "",
        "## Short or Missing Explanations (< 40 chars)",
        "",
        "| ID | Set | Chapter | Issues |",
        "| ---: | --- | --- | --- |",
    ]
    for a in short_rows[:40]:
        lines.append(f"| {a['id']} | {a['set_name']} | `{a['chapter_code']}` | `{', '.join(a['issues'])}` |")

    miss_ch_rows = [a for a in audits if not a["has_chapter_map"]]
    lines += [
        "",
        "## Missing Chapter Mapping",
        "",
    ]
    if miss_ch_rows:
        for a in miss_ch_rows:
            lines.append(f"- MCQ `#{a['id']}` ({a['set_name']} / `{a['chapter_code']}`)")
    else:
        lines.append("- None. Every MCQ has a valid `chapter_id` and `chapter_code`.")

    lines += [
        "",
        "## Potential Duplicate Stems",
        "",
    ]
    if dups:
        for orig_id, dup_id, sn in dups:
            lines.append(f"- `{sn}`: MCQ `#{dup_id}` duplicates stem of `#{orig_id}`")
    else:
        lines.append("- None detected.")

    boiler_rows = [a for a in audits if a["boilerplate_distractors"]]
    lines += [
        "",
        "## Boilerplate Distractor Reasons Flagged for Rewrite",
        "",
    ]
    if boiler_rows:
        for a in boiler_rows:
            lines.append(f"- MCQ `#{a['id']}` ({a['set_name']} / `{a['chapter_code']}`): option(s) `{', '.join(a['boilerplate_distractors'])}`")
    else:
        lines.append("- None detected.")

    lines += [""]
    out_path = os.path.join(ROOT_DIR, "docs", "CONTENT_REVIEW.md")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"Wrote {out_path}")
    print(f"Total={summary['total']} Backfilled={backfilled} Approvable={summary['approvable']} BadKeys={summary['bad_key_count']} MissingDistractors={summary['missing_distractors_count']} ShortExpl={summary['short_explanation_count']} MissingCh={summary['missing_chapter_map_count']} Dups={len(dups)}")


if __name__ == "__main__":
    main()
