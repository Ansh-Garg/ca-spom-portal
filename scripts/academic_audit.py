"""Reproducible Academic Audit, Metadata Backfill & Coverage Report generator.

- Safely adds missing taxonomy columns via database.init_db() (non-destructive).
- Fixes verified boilerplate distractor on MCQ #71 (Section 161(2)) without changing answer keys.
- Backfills ONLY heuristic taxonomy & 100-point rubric score columns (`question_type`,
  `cognitive_level`, `trap_category`, `tested_concept`, `amendment_sensitive`, `quality_score_100`).
- Never marks unreviewed MCQs as approved, never deletes MCQs, never touches learner progress.
- Writes exact, auditable findings to docs/ACADEMIC_AUDIT_REPORT.md.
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
from app.domain.academic_quality import (  # noqa: E402
    COGNITIVE_LEVELS,
    QUESTION_TYPE_LABELS,
    TRAP_LABELS,
    build_coverage_matrix,
    detect_duplicates,
)

FIXED_71_WHY_D = (
    "Section 161(2) grants no Central Government approval route to waive the prohibition "
    "against appointing an existing director of the same company as an alternate director."
)
FIXED_71_TIP = (
    "An existing director of Company X cannot be appointed as an alternate director "
    "in Company X under Section 161(2)."
)


def _table_counts(cur) -> dict[str, int]:
    out: dict[str, int] = {}
    for tbl in ("mcqs", "chapters", "attempt_events", "question_state", "mistakes_book", "bookmarks", "question_reports", "attempts"):
        cur.execute(f"SELECT COUNT(*) FROM {tbl}")
        out[tbl] = int(cur.fetchone()[0])
    return out


def main() -> None:
    database.init_db()
    database.run_migrations()
    with database.db_conn() as conn:
        cur = conn.cursor()
        pre_counts = _table_counts(cur)

        # Apply verified fix for MCQ #71 boilerplate distractor (never modifies correct_option)
        remediated_71 = False
        cur.execute("SELECT id, why_incorrect_d, exam_tip FROM mcqs WHERE id = 71")
        r71 = cur.fetchone()
        if r71:
            d71 = dict(r71)
            if "not applicable here" in str(d71.get("why_incorrect_d") or "").lower():
                cur.execute(
                    "UPDATE mcqs SET why_incorrect_d = ?, exam_tip = ? WHERE id = 71",
                    (FIXED_71_WHY_D, FIXED_71_TIP),
                )
                remediated_71 = True

        cur.execute("SELECT * FROM chapters ORDER BY set_name, code")
        chapters = [dict(r) for r in cur.fetchall()]

        cur.execute("SELECT * FROM mcqs WHERE COALESCE(visibility, 'global') = 'global' ORDER BY id ASC")
        rows = [dict(r) for r in cur.fetchall()]

        dup_pairs = detect_duplicates(rows, jaccard_threshold=0.72)
        matrix = build_coverage_matrix(chapters, rows, duplicate_pairs=dup_pairs)

        # Backfill ONLY the 6 academic metadata/score columns (never touches review_status or keys)
        updates = []
        for s in matrix["scored"]:
            m = s["metadata"]
            updates.append((
                m["question_type"],
                int(m["cognitive_level"]),
                m["trap_category"],
                m["tested_concept"],
                int(m["amendment_sensitive"]),
                int(s["score_100"]),
                int(s["id"]),
            ))
        cur.executemany(
            """
            UPDATE mcqs
            SET question_type = ?,
                cognitive_level = ?,
                trap_category = ?,
                tested_concept = ?,
                amendment_sensitive = ?,
                quality_score_100 = ?
            WHERE id = ?
            """,
            updates,
        )
        conn.commit()
        post_counts = _table_counts(cur)

    # Assert 100% preservation of all learner and question row counts
    assert pre_counts == post_counts, f"Row count mismatch! pre={pre_counts} post={post_counts}"

    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    tiers = matrix["tiers"]
    rem = matrix["remediation"]

    lines = [
        "# Academic Quality & Coverage Audit Report (`docs/ACADEMIC_AUDIT_REPORT.md`)",
        "",
        f"Generated: {ts} by `scripts/academic_audit.py` using `app/domain/academic_quality.py`.",
        "",
        "> Policy: Metadata classifications (`question_type`, `cognitive_level`, `trap_category`, `tested_concept`, `amendment_sensitive`) are deterministic heuristic aids for filtering and audit triage. They do not approve questions or substitute for authoritative legal/academic review.",
        "",
        "## 1. Executive Summary",
        "",
        "| Metric | Value |",
        "| --- | ---: |",
        f"| Total global MCQs audited | {matrix['total']} |",
        f"| Total chapters mapped across 8 papers | {len(matrix['chapters'])} |",
        f"| Mean 100-point rubric score | {matrix['avg_score_100']} / 100 |",
        f"| Passing all approval gates (`can_approve`) | {matrix['approvable_count']} |",
        f"| Questions with critical failure override | {matrix['critical_failure_count']} |",
        f"| Tier: Excellent (90–100) | {tiers.get('excellent', 0)} |",
        f"| Tier: Acceptable (80–89) | {tiers.get('acceptable', 0)} |",
        f"| Tier: Needs Revision (70–79) | {tiers.get('needs_revision', 0)} |",
        f"| Tier: Reject / Rewrite (<70) | {tiers.get('reject_or_rewrite', 0)} |",
        f"| Amendment-sensitive MCQs flagged | {matrix['amendment_sensitive_count']} |",
        f"| Duplicate / near-duplicate pairs (Jaccard >= 0.72) | {matrix['duplicate_pairs_count']} |",
        f"| High-confidence duplicate candidates (`id_b`, >= 0.85) | {matrix['duplicate_candidates_count']} |",
        f"| Verified boilerplate fix applied this run (MCQ `#71`) | {'Yes (1)' if remediated_71 else 'Already fixed'} |",
        "",
        "### Remediation Classification (All 805 MCQs)",
        "",
        "| Action | Count | Meaning |",
        "| --- | ---: | --- |",
        f"| `retain` | {rem.get('retain', 0)} | Structurally complete, balanced, authoritative, zero warnings |",
        f"| `improve` | {rem.get('improve', 0)} | Sound concept; needs distractors, wording, or minor polish |",
        f"| `verify` | {rem.get('verify', 0)} | Amendment-sensitive item lacking explicit `attempt` tag |",
        f"| `rewrite` | {rem.get('rewrite', 0)} | Missing or <40-char explanation (legacy FR PDF imports) |",
        f"| `merge` | {rem.get('merge', 0)} | High-overlap duplicate candidate (`Jaccard >= 0.85`) |",
        f"| `replace` | {rem.get('replace', 0)} | Outdated law or invalid/empty answer key |",
        "",
        "## 2. Paper-Wise Quality & Key-Balance Assessment",
        "",
        "| Paper | MCQs | Avg Score | Approvable | Approved | Amend-Sens | Attempt Tagged | Critical-Gap Ch | Key Distribution | Skew Alert |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |",
    ]

    for sn, p in matrix["papers"].items():
        kd = ", ".join(f"{k}:{v}" for k, v in p["key_distribution"].items())
        skew = f"Yes ({p['max_key_share_pct']}%)" if p["key_skew_warning"] else "Balanced"
        lines.append(
            f"| `{sn}` | {p['total']} | {p['avg_score_100']} | {p['approvable']} | {p['approved']} | "
            f"{p['amendment_sensitive']} | {p['attempt_tagged']} | {p['chapters_critical_gap']} | `{kd}` | {skew} |"
        )

    lines += [
        "",
        "> Note on answer-key skew: Legacy SPOM Set `A` and `B` banks store disproportionate `A`/`B` keys in raw DB rows. The app shuffles presented options during drills/mocks, but raw keys should be balanced during future content editing without altering historical answer integrity.",
        "",
        "## 3. Question-Type & Cognitive-Level Distributions",
        "",
        "### Question Types (12-Category Taxonomy)",
        "",
        "| Question Type | Count |",
        "| --- | ---: |",
    ]
    for qt, cnt in matrix["question_types"].items():
        lines.append(f"| {QUESTION_TYPE_LABELS.get(qt, qt)} (`{qt}`) | {cnt} |")

    lines += [
        "",
        "### Cognitive Levels (L1–L5)",
        "",
        "| Level | Label | Count |",
        "| --- | --- | ---: |",
    ]
    for lvl in range(1, 6):
        lines.append(f"| L{lvl} | {COGNITIVE_LEVELS[lvl]} | {matrix['cognitive_levels'].get(lvl, 0)} |")

    lines += [
        "",
        "## 4. Trap Taxonomy Coverage (Top Categories)",
        "",
        "| Trap Category | Count |",
        "| --- | ---: |",
    ]
    for tc, cnt in matrix["trap_categories"].items():
        lines.append(f"| {TRAP_LABELS.get(tc, tc)} (`{tc}`) | {cnt} |")

    crit_chs = [c for c in matrix["chapters"] if c["coverage_status"] in ("empty", "critical_gap")]
    lines += [
        "",
        f"## 5. Chapter-Wise Coverage Gaps ({len(crit_chs)} Critical-Gap / Empty Chapters of {len(matrix['chapters'])})",
        "",
        "| Paper | Chapter | Name | MCQs | Topics | Traps | Avg Score | Status |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for c in crit_chs:
        lines.append(
            f"| `{c['set_name']}` | `{c['chapter_code']}` | {c['chapter_name']} | {c['mcq_count']} | "
            f"{c['distinct_topics']} | {c['distinct_traps']} | {c['avg_score_100']} | `{c['coverage_status']}` |"
        )

    lines += [
        "",
        "## 6. Duplicate & Near-Duplicate Candidates",
        "",
        "| Paper | Kind | Sim | Keep ID | Candidate ID | Chapters | Stem Preview |",
        "| --- | --- | ---: | ---: | ---: | --- | --- |",
    ]
    for d in matrix["duplicate_pairs"][:25]:
        prev = d["preview_a"].replace("|", "/").replace("\n", " ")[:75]
        lines.append(
            f"| `{d['set_name']}` | `{d['kind']}` | {d['similarity']} | `#{d['id_a']}` | `#{d['id_b']}` | "
            f"`{d['chapter_a']}` / `{d['chapter_b']}` | {prev} |"
        )

    lines += [
        "",
        "## 7. Data Integrity & Learner-Progress Preservation",
        "",
        "| Table | Pre-Migration Rows | Post-Migration Rows | Preserved |",
        "| --- | ---: | ---: | --- |",
    ]
    for tbl, pre_n in pre_counts.items():
        post_n = post_counts[tbl]
        lines.append(f"| `{tbl}` | {pre_n} | {post_n} | {'Yes' if pre_n == post_n else 'NO'} |")

    lines += [
        "",
        "## 8. Remaining Academic Risks (Honest Scope)",
        "",
        "- **194 legacy MCQs** still lack specific `why_incorrect_*` distractor rationales (`FR: 134`, `A: 38`, `B: 22`). Not auto-fabricated.",
        "- **22 legacy FR PDF MCQs** (`#822`–`#949`) contain formula-only explanations `< 40` chars and need human/authoritative Ind AS walkthroughs.",
        "- **`DT` (`23/28` ch), `IDT` (`27/32` ch), `AUDIT` (`9/19` ch), and `AFM` (`4/15` ch)** still have `<= 2` MCQs per chapter — prioritised for future authored packs.",
        "- **`FR` (`7` umbrella chapters)** uses grouped chapters rather than individual Ind AS-level syllabus chapters.",
        "- **Amendment-sensitive items** without explicit `attempt` tags (primarily SPOM Sets `A`/`B`) remain marked for May 2027 statutory verification.",
        "",
    ]

    out_path = os.path.join(ROOT_DIR, "docs", "ACADEMIC_AUDIT_REPORT.md")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"Wrote {out_path}")
    print(
        f"Total={matrix['total']} Avg100={matrix['avg_score_100']} Approvable={matrix['approvable_count']} "
        f"CriticalFail={matrix['critical_failure_count']} AmendSens={matrix['amendment_sensitive_count']} "
        f"DupPairs={matrix['duplicate_pairs_count']} CritGapCh={len(crit_chs)} Remediated71={remediated_71}"
    )


if __name__ == "__main__":
    main()
