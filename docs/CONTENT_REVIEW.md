# Academic Content Review Report (`docs/CONTENT_REVIEW.md`)

Generated: 2026-12-23 09:59 UTC by `scripts/audit_content.py` (rule engine: `app/domain/content_audit.py`).

> Policy: Unreviewed or incomplete questions cannot be approved through `/api/admin/mcq/approve`. No distractor explanations are auto-fabricated.

## Summary

| Metric | Count |
| --- | ---: |
| Total MCQs audited | 483 |
| Backfilled `chapter_id` this run | 0 |
| Currently `approved` | 135 |
| Normalized `needs_review` (incl. legacy `Reviewed`) | 348 |
| Passing all approval gates (`can_approve`) | 286 |
| Invalid / empty answer keys | 0 |
| Missing wrong-distractor reasons (MCQs) | 195 |
| Boilerplate distractor reasons (MCQs) | 1 |
| Short / missing explanations (< 40 chars) | 22 |
| Missing source or section reference | 0 |
| Missing `chapter_id` / `chapter_code` mapping | 1 |
| Potential duplicate stems | 4 |
| Mean quality score (0–100) | 87.4 |

## Missing Distractor Reasons (First 40 MCQs)

| ID | Set | Chapter | Missing Options | Score |
| ---: | --- | --- | --- | ---: |
| 1 | A | `A_DIR` | A, C, D | 70 |
| 2 | A | `A_DIR` | A, C, D | 70 |
| 3 | A | `A_DIR` | A, C, D | 70 |
| 4 | A | `A_DIR` | A, C, D | 70 |
| 5 | A | `A_DIR` | A, B, D | 70 |
| 6 | A | `A_BM` | A, C, D | 70 |
| 7 | A | `A_BM` | A, C, D | 70 |
| 8 | A | `A_BM` | A, C, D | 70 |
| 9 | A | `A_MGR` | A, C, D | 70 |
| 10 | A | `A_MGR` | A, C, D | 70 |
| 11 | A | `A_COMP` | A, C, D | 70 |
| 12 | A | `A_COMP` | A, C, D | 70 |
| 13 | A | `A_OPPR` | B, C, D | 70 |
| 14 | A | `A_WIND` | A, C, D | 70 |
| 15 | A | `A_FOREIGN` | A, C, D | 70 |
| 16 | A | `A_SEBI` | A, C, D | 70 |
| 17 | A | `A_SEBI` | A, C, D | 70 |
| 18 | A | `A_SEBI` | A, C, D | 70 |
| 19 | A | `A_FEMA` | A, C, D | 70 |
| 20 | A | `A_FEMA` | A, C, D | 70 |
| 21 | A | `A_FEMA` | A, C, D | 70 |
| 22 | A | `A_IBC` | A, C, D | 70 |
| 23 | A | `A_IBC` | A, B, C | 70 |
| 24 | A | `A_IBC` | A, C, D | 70 |
| 25 | A | `A_IBC` | A, C, D | 70 |
| 26 | A | `A_PMLA_FCRA` | A, C, D | 70 |
| 27 | A | `A_PMLA_FCRA` | A, C, D | 70 |
| 28 | A | `A_PMLA_FCRA` | A, C, D | 70 |
| 29 | B | `B_SCM` | A, C, D | 70 |
| 30 | B | `B_MBE` | A, C, D | 70 |
| 31 | B | `B_MBE` | A, C, D | 70 |
| 32 | B | `B_MBE` | B, C, D | 70 |
| 33 | B | `B_MBE` | A, C, D | 70 |
| 34 | B | `B_MBE` | A, C, D | 70 |
| 35 | B | `B_COQ` | B, C, D | 70 |
| 36 | B | `B_PRICE` | A, C, D | 70 |
| 37 | B | `B_PRICE` | B, C, D | 70 |
| 38 | B | `B_PERF` | A, C, D | 70 |
| 39 | B | `B_PERF` | A, C, D | 70 |
| 40 | B | `B_EVA_DIV` | A, C, D | 70 |

## Short or Missing Explanations (< 40 chars)

| ID | Set | Chapter | Issues |
| ---: | --- | --- | --- |
| 822 | FR | `FR_INDAS_103_110` | `short_explanation, missing_distractors:A,C,D` |
| 824 | FR | `FR_INDAS_103_110` | `short_explanation, missing_distractors:A,B,D` |
| 826 | FR | `FR_INDAS_103_110` | `short_explanation, missing_distractors:B,C,D` |
| 827 | FR | `FR_INDAS_103_110` | `short_explanation, missing_distractors:B,C,D` |
| 829 | FR | `FR_INDAS_103_110` | `short_explanation, missing_distractors:A,B,C` |
| 830 | FR | `FR_INDAS_103_110` | `short_explanation, missing_distractors:A,B,D` |
| 864 | FR | `FR_INDAS_103_110` | `short_explanation, missing_distractors:A,C,D` |
| 868 | FR | `FR_INDAS_103_110` | `short_explanation, missing_distractors:A,B,D` |
| 872 | FR | `FR_INDAS_103_110` | `short_explanation, missing_distractors:A,B,C` |
| 875 | FR | `FR_INDAS_103_110` | `short_explanation, missing_distractors:A,B,D` |
| 880 | FR | `FR_INDAS_103_110` | `short_explanation, missing_distractors:A,B,D` |
| 908 | FR | `FR_INDAS_103_110` | `short_explanation, missing_distractors:B,C,D` |
| 916 | FR | `FR_INDAS_103_110` | `short_explanation, missing_distractors:B,C,D` |
| 917 | FR | `FR_INDAS_103_110` | `short_explanation, missing_distractors:A,B,D` |
| 919 | FR | `FR_INDAS_116` | `short_explanation, missing_distractors:A,B,D` |
| 921 | FR | `FR_INDAS_116` | `short_explanation, missing_distractors:A,C,D` |
| 933 | FR | `FR_FIN_INST` | `short_explanation, missing_distractors:A,B,C` |
| 934 | FR | `FR_FIN_INST` | `short_explanation, missing_distractors:B,C,D` |
| 942 | FR | `FR_INDAS_103_110` | `short_explanation, missing_distractors:A,C,D` |
| 946 | FR | `FR_INDAS_103_110` | `short_explanation, missing_distractors:B,C,D` |
| 947 | FR | `FR_INDAS_103_110` | `short_explanation, missing_distractors:A,C,D` |
| 949 | FR | `FR_INDAS_103_110` | `short_explanation, missing_distractors:B,C,D` |

## Missing Chapter Mapping

- MCQ `#65` (B / `B_TOC`)

## Potential Duplicate Stems

- `A`: MCQ `#124` duplicates stem of `#28`
- `A`: MCQ `#180` duplicates stem of `#28`
- `A`: MCQ `#192` duplicates stem of `#94`
- `FR`: MCQ `#899` duplicates stem of `#883`

## Boilerplate Distractor Reasons Flagged for Rewrite

- MCQ `#71` (A / `A_DIR`): option(s) `D`
