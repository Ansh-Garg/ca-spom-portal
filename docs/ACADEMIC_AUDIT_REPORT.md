# Academic Quality & Coverage Audit Report (`docs/ACADEMIC_AUDIT_REPORT.md`)

Generated: 2026-12-27 10:25 UTC by `scripts/academic_audit.py` using `app/domain/academic_quality.py`.

> Policy: Metadata classifications (`question_type`, `cognitive_level`, `trap_category`, `tested_concept`, `amendment_sensitive`) are deterministic heuristic aids for filtering and audit triage. They do not approve questions or substitute for authoritative legal/academic review.

## 1. Executive Summary

| Metric | Value |
| --- | ---: |
| Total global MCQs audited | 805 |
| Total chapters mapped across 8 papers | 126 |
| Mean 100-point rubric score | 92.8 / 100 |
| Passing all approval gates (`can_approve`) | 610 |
| Questions with critical failure override | 195 |
| Tier: Excellent (90–100) | 685 |
| Tier: Acceptable (80–89) | 120 |
| Tier: Needs Revision (70–79) | 0 |
| Tier: Reject / Rewrite (<70) | 0 |
| Amendment-sensitive MCQs flagged | 89 |
| Duplicate / near-duplicate pairs (Jaccard >= 0.72) | 21 |
| High-confidence duplicate candidates (`id_b`, >= 0.85) | 3 |
| Verified boilerplate fix applied this run (MCQ `#71`) | Yes (1) |

### Remediation Classification (All 805 MCQs)

| Action | Count | Meaning |
| --- | ---: | --- |
| `retain` | 90 | Structurally complete, balanced, authoritative, zero warnings |
| `improve` | 684 | Sound concept; needs distractors, wording, or minor polish |
| `verify` | 6 | Amendment-sensitive item lacking explicit `attempt` tag |
| `rewrite` | 22 | Missing or <40-char explanation (legacy FR PDF imports) |
| `merge` | 3 | High-overlap duplicate candidate (`Jaccard >= 0.85`) |
| `replace` | 0 | Outdated law or invalid/empty answer key |

## 2. Paper-Wise Quality & Key-Balance Assessment

| Paper | MCQs | Avg Score | Approvable | Approved | Amend-Sens | Attempt Tagged | Critical-Gap Ch | Key Distribution | Skew Alert |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| `A` | 226 | 92.0 | 188 | 0 | 8 | 20 | 0 | `A:84, B:109, C:23, D:10` | Yes (48.2%) |
| `AFM` | 61 | 95.2 | 60 | 0 | 0 | 61 | 4 | `A:17, B:15, C:15, D:14` | Balanced |
| `AUDIT` | 55 | 95.9 | 55 | 0 | 0 | 55 | 9 | `A:14, B:15, C:13, D:13` | Balanced |
| `B` | 158 | 91.9 | 136 | 0 | 0 | 16 | 0 | `A:132, B:17, C:5, D:4` | Yes (83.5%) |
| `DT` | 48 | 96.3 | 48 | 0 | 39 | 48 | 23 | `A:12, B:12, C:13, D:11` | Balanced |
| `FR` | 163 | 89.7 | 29 | 134 | 2 | 163 | 0 | `A:42, B:40, C:41, D:40` | Balanced |
| `IBS` | 23 | 97.5 | 23 | 0 | 5 | 23 | 0 | `A:5, B:6, C:6, D:6` | Balanced |
| `IDT` | 71 | 96.2 | 71 | 0 | 35 | 71 | 27 | `A:18, B:17, C:18, D:18` | Balanced |

> Note on answer-key skew: Legacy SPOM Set `A` and `B` banks store disproportionate `A`/`B` keys in raw DB rows. The app shuffles presented options during drills/mocks, but raw keys should be balanced during future content editing without altering historical answer integrity.

## 3. Question-Type & Cognitive-Level Distributions

### Question Types (12-Category Taxonomy)

| Question Type | Count |
| --- | ---: |
| Case-Based (`case_based`) | 230 |
| Trap-Based (`trap_based`) | 215 |
| Provision-Based (`provision_based`) | 170 |
| Integrated / Cross-Chapter (`integrated`) | 44 |
| Amendment-Based (`amendment_based`) | 43 |
| Numerical Application (`numerical_application`) | 28 |
| Condition-Based (`condition_based`) | 26 |
| Conceptual Application (`conceptual_application`) | 23 |
| Distinction-Based (`distinction_based`) | 17 |
| Exception-Based (`exception_based`) | 6 |
| Statement Combination (`statement_combination`) | 3 |

### Cognitive Levels (L1–L5)

| Level | Label | Count |
| --- | --- | ---: |
| L1 | Essential Recall | 125 |
| L2 | Conceptual Understanding | 6 |
| L3 | Practical Application | 401 |
| L4 | Analytical Distinction | 229 |
| L5 | Integrated Exam Application | 44 |

## 4. Trap Taxonomy Coverage (Top Categories)

| Trap Category | Count |
| --- | ---: |
| Correct vs Incomplete Statement (`correct_vs_incomplete`) | 145 |
| Individual vs Consolidated (`individual_vs_consolidated`) | 108 |
| Old vs Amended Provision (`old_vs_amended`) | 89 |
| Before vs After (`before_vs_after`) | 66 |
| Minimum vs Maximum Threshold (`min_vs_max_threshold`) | 64 |
| Formula vs Application (`formula_vs_application`) | 48 |
| Shall vs May (`shall_vs_may`) | 43 |
| Mandatory vs Discretionary (`mandatory_vs_discretionary`) | 37 |
| Within vs Exceeding (`within_vs_exceeding`) | 26 |
| Statutory vs Guidance (`statutory_vs_guidance`) | 25 |
| Method vs Assumption (`method_vs_assumption`) | 22 |
| Domestic vs International (`domestic_vs_international`) | 19 |
| Recognition vs Measurement (`recognition_vs_measurement`) | 18 |
| Actual vs Deemed (`actual_vs_deemed`) | 17 |
| Eligible vs Blocked ITC (`eligible_vs_blocked_itc`) | 15 |
| Principal Provision vs Proviso (`principal_vs_proviso`) | 11 |
| Eligibility vs Disqualification (`eligibility_vs_disqualification`) | 9 |
| Management vs Auditor Responsibility (`management_vs_auditor_resp`) | 9 |
| Threshold Applicability vs Calculation (`threshold_applicability_vs_calc`) | 7 |
| General Rule vs Exception (`general_vs_exception`) | 6 |
| Condition vs Consequence (`condition_vs_consequence`) | 4 |
| Provision vs Disclosure (`provision_vs_disclosure`) | 4 |
| Taxable vs Exempt (`taxable_vs_exempt`) | 3 |
| Applicable vs Transaction Date (`applicable_vs_transaction_date`) | 3 |
| Exclusion vs Exemption (`exclusion_vs_exemption`) | 2 |
| Calendar vs Working Days (`calendar_vs_working_days`) | 2 |
| Definition vs Scope (`definition_vs_scope`) | 2 |
| Capital vs Revenue (`capital_vs_revenue`) | 1 |

## 5. Chapter-Wise Coverage Gaps (63 Critical-Gap / Empty Chapters of 126)

| Paper | Chapter | Name | MCQs | Topics | Traps | Avg Score | Status |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| `AFM` | `AFM_CH02` | Risk Management | 2 | 2 | 1 | 96.5 | `critical_gap` |
| `AFM` | `AFM_CH07` | Securitization | 1 | 1 | 1 | 94.0 | `critical_gap` |
| `AFM` | `AFM_CH11` | International Financial Management | 2 | 2 | 1 | 93.5 | `critical_gap` |
| `AFM` | `AFM_CH15` | Startup Finance | 2 | 2 | 1 | 96.5 | `critical_gap` |
| `AUDIT` | `AUDIT_CH08` | Specialised Areas | 2 | 2 | 2 | 96.5 | `critical_gap` |
| `AUDIT` | `AUDIT_CH09` | Related Services | 1 | 1 | 1 | 94.0 | `critical_gap` |
| `AUDIT` | `AUDIT_CH10` | Review of Financial Information | 1 | 1 | 1 | 93.0 | `critical_gap` |
| `AUDIT` | `AUDIT_CH12` | Digital Auditing & Assurance | 1 | 1 | 1 | 97.0 | `critical_gap` |
| `AUDIT` | `AUDIT_CH13` | Group Audits | 2 | 2 | 2 | 96.5 | `critical_gap` |
| `AUDIT` | `AUDIT_CH15` | Overview of Audit of Public Sector Undertakings | 2 | 2 | 1 | 97.0 | `critical_gap` |
| `AUDIT` | `AUDIT_CH16` | Internal Audit | 1 | 1 | 1 | 98.0 | `critical_gap` |
| `AUDIT` | `AUDIT_CH17` | Due Diligence, Investigation & Forensic Accounting | 1 | 1 | 1 | 97.0 | `critical_gap` |
| `AUDIT` | `AUDIT_CH18` | Sustainable Development Goals (SDG) & Environment, Social and Governance (ESG) Assurance | 1 | 1 | 1 | 97.0 | `critical_gap` |
| `DT` | `DT_CH01` | Basic Concepts | 2 | 2 | 2 | 97.5 | `critical_gap` |
| `DT` | `DT_CH02` | Incomes which do not form part of Total Income | 1 | 1 | 1 | 96.0 | `critical_gap` |
| `DT` | `DT_CH05` | Income from Other Sources | 1 | 1 | 1 | 99.0 | `critical_gap` |
| `DT` | `DT_CH06` | Income of Other Persons included in Assessee's Total Income | 1 | 1 | 1 | 94.0 | `critical_gap` |
| `DT` | `DT_CH07` | Set Off or Carry Forward of Losses | 1 | 1 | 1 | 94.0 | `critical_gap` |
| `DT` | `DT_CH08` | Deductions from Gross Total Income | 1 | 1 | 1 | 94.0 | `critical_gap` |
| `DT` | `DT_CH09` | Assessment of Various Entities | 2 | 2 | 1 | 96.0 | `critical_gap` |
| `DT` | `DT_CH10` | Assessment of Trusts and Institutions, Political Parties and Other Special Entities | 2 | 2 | 1 | 96.5 | `critical_gap` |
| `DT` | `DT_CH11` | Tax Planning, Tax Avoidance and Tax Evasion | 2 | 2 | 2 | 96.5 | `critical_gap` |
| `DT` | `DT_CH12` | Taxation of Digital Transactions | 1 | 1 | 1 | 94.0 | `critical_gap` |
| `DT` | `DT_CH14` | Income Tax Authorities | 1 | 1 | 1 | 96.0 | `critical_gap` |
| `DT` | `DT_CH15` | Assessment Procedure | 1 | 1 | 1 | 96.0 | `critical_gap` |
| `DT` | `DT_CH16` | Appeals and Revision | 2 | 2 | 1 | 97.5 | `critical_gap` |
| `DT` | `DT_CH17` | Dispute Resolution | 1 | 1 | 1 | 99.0 | `critical_gap` |
| `DT` | `DT_CH18` | Miscellaneous Provisions | 1 | 1 | 1 | 96.0 | `critical_gap` |
| `DT` | `DT_CH19` | Provisions to Counteract Unethical Tax Practices | 1 | 1 | 1 | 96.0 | `critical_gap` |
| `DT` | `DT_CH20` | Tax Audit and Ethical Compliances | 1 | 1 | 1 | 94.0 | `critical_gap` |
| `DT` | `DT_CH22` | Double Taxation Relief | 2 | 2 | 2 | 96.5 | `critical_gap` |
| `DT` | `DT_CH23` | Advance Rulings | 1 | 1 | 1 | 96.0 | `critical_gap` |
| `DT` | `DT_CH25` | Fundamentals of BEPS | 1 | 1 | 1 | 89.0 | `critical_gap` |
| `DT` | `DT_CH26` | Application and Interpretation of Tax Treaties | 1 | 1 | 1 | 96.0 | `critical_gap` |
| `DT` | `DT_CH27` | Overview of Model Tax Conventions | 2 | 2 | 2 | 96.5 | `critical_gap` |
| `DT` | `DT_CH28` | Latest Developments in International Taxation | 2 | 2 | 1 | 95.0 | `critical_gap` |
| `IDT` | `IDT_CH02` | Charge of GST | 2 | 2 | 1 | 95.0 | `critical_gap` |
| `IDT` | `IDT_CH04` | Exemptions from GST | 2 | 2 | 1 | 97.5 | `critical_gap` |
| `IDT` | `IDT_CH05` | Time of Supply | 2 | 2 | 1 | 97.5 | `critical_gap` |
| `IDT` | `IDT_CH08` | Registration | 1 | 1 | 1 | 93.0 | `critical_gap` |
| `IDT` | `IDT_CH09` | Tax Invoice, Credit and Debit Notes | 1 | 1 | 1 | 97.0 | `critical_gap` |
| `IDT` | `IDT_CH10` | Accounts and Records; E-way Bill | 1 | 1 | 1 | 96.0 | `critical_gap` |
| `IDT` | `IDT_CH11` | Payment of Tax | 2 | 2 | 2 | 94.0 | `critical_gap` |
| `IDT` | `IDT_CH12` | Electronic Commerce Transactions | 1 | 1 | 1 | 93.0 | `critical_gap` |
| `IDT` | `IDT_CH13` | Returns | 1 | 1 | 1 | 96.0 | `critical_gap` |
| `IDT` | `IDT_CH14` | Import and Export Under GST | 1 | 1 | 1 | 94.0 | `critical_gap` |
| `IDT` | `IDT_CH15` | Refunds | 2 | 2 | 2 | 95.5 | `critical_gap` |
| `IDT` | `IDT_CH16` | Job Work | 1 | 1 | 1 | 94.0 | `critical_gap` |
| `IDT` | `IDT_CH17` | Assessment and Audit | 1 | 1 | 1 | 94.0 | `critical_gap` |
| `IDT` | `IDT_CH18` | Inspection, Search, Seizure and Arrest | 1 | 1 | 1 | 92.0 | `critical_gap` |
| `IDT` | `IDT_CH20` | Liability to Pay in Certain Cases | 1 | 1 | 1 | 94.0 | `critical_gap` |
| `IDT` | `IDT_CH21` | Offences and Penalties and Ethical Aspects under GST | 1 | 1 | 1 | 94.0 | `critical_gap` |
| `IDT` | `IDT_CH22` | Appeals and Revision | 1 | 1 | 1 | 98.0 | `critical_gap` |
| `IDT` | `IDT_CH23` | Advance Ruling | 1 | 1 | 1 | 94.0 | `critical_gap` |
| `IDT` | `IDT_CH24` | Miscellaneous Provisions | 1 | 1 | 1 | 96.0 | `critical_gap` |
| `IDT` | `IDT_CH25` | Levy of and Exemptions from Customs Duty | 2 | 2 | 2 | 96.0 | `critical_gap` |
| `IDT` | `IDT_CH26` | Types of Duty | 1 | 1 | 1 | 92.0 | `critical_gap` |
| `IDT` | `IDT_CH27` | Classification of Imported and Export Goods | 1 | 1 | 1 | 97.0 | `critical_gap` |
| `IDT` | `IDT_CH28` | Valuation under the Customs Act, 1962 | 1 | 1 | 1 | 97.0 | `critical_gap` |
| `IDT` | `IDT_CH29` | Importation and Exportation of Goods | 2 | 2 | 2 | 95.5 | `critical_gap` |
| `IDT` | `IDT_CH30` | Warehousing | 1 | 1 | 1 | 97.0 | `critical_gap` |
| `IDT` | `IDT_CH31` | Refund (Customs) | 2 | 2 | 2 | 94.0 | `critical_gap` |
| `IDT` | `IDT_CH32` | Foreign Trade Policy (FTP 2023) | 2 | 2 | 2 | 97.0 | `critical_gap` |

## 6. Duplicate & Near-Duplicate Candidates

| Paper | Kind | Sim | Keep ID | Candidate ID | Chapters | Stem Preview |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `A` | `prefix_exact` | 1.0 | `#28` | `#124` | `A_PMLA_FCRA` / `A_PMLA_FCRA` | Under Section 34(3) of the Arbitration and Conciliation Act, 1996, an appli |
| `A` | `prefix_exact` | 1.0 | `#28` | `#180` | `A_PMLA_FCRA` / `A_PMLA_FCRA` | Under Section 34(3) of the Arbitration and Conciliation Act, 1996, an appli |
| `A` | `prefix_exact` | 1.0 | `#94` | `#192` | `A_FEMA` / `A_FEMA` | Under the Foreign Exchange Management (Overseas Investment) Rules, 2022, wh |
| `FR` | `near_duplicate` | 0.846 | `#849` | `#850` | `FR_INDAS_36_38` / `FR_INDAS_36_38` | With respect to point (b), determine the tax base of liability for product  |
| `A` | `near_duplicate` | 0.842 | `#87` | `#173` | `A_WIND` / `A_WIND` | Under Section 271(d) of the Companies Act, 2013, the Tribunal may order win |
| `B` | `near_duplicate` | 0.833 | `#57` | `#727` | `B_MBE` / `B_MBE` | What is the key chronological and operational distinction between 'Target C |
| `FR` | `near_duplicate` | 0.833 | `#836` | `#837` | `FR_INDAS_103_110` / `FR_INDAS_103_110` | With respect to point (a), determine the tax base of property, plant and eq |
| `FR` | `near_duplicate` | 0.833 | `#838` | `#839` | `FR_INDAS_103_110` / `FR_INDAS_103_110` | With respect to point (b), determine the tax base of Product Development Co |
| `FR` | `near_duplicate` | 0.818 | `#840` | `#841` | `FR_INDAS_103_110` / `FR_INDAS_103_110` | With respect to point (c), determine the tax base of Trade Investment for t |
| `FR` | `near_duplicate` | 0.818 | `#840` | `#843` | `FR_INDAS_103_110` / `FR_INDAS_103_110` | With respect to point (c), determine the tax base of Trade Investment for t |
| `FR` | `near_duplicate` | 0.818 | `#841` | `#844` | `FR_INDAS_103_110` / `FR_INDAS_103_110` | With respect to point (c), determine defer tax on Trade Investment for the  |
| `FR` | `near_duplicate` | 0.818 | `#843` | `#844` | `FR_INDAS_103_110` / `FR_INDAS_103_110` | With respect to point (a), determine the tax base of Trade Receivables for  |
| `FR` | `near_duplicate` | 0.818 | `#847` | `#848` | `FR_INDAS_36_38` / `FR_INDAS_36_38` | With respect to point (a), determine the tax base of Government grants for  |
| `FR` | `near_duplicate` | 0.8 | `#845` | `#846` | `FR_INDAS_103_110` / `FR_INDAS_103_110` | With respect to point (b), determine the tax base of Inventories for the ye |
| `FR` | `near_duplicate` | 0.727 | `#840` | `#845` | `FR_INDAS_103_110` / `FR_INDAS_103_110` | With respect to point (c), determine the tax base of Trade Investment for t |
| `FR` | `near_duplicate` | 0.727 | `#841` | `#846` | `FR_INDAS_103_110` / `FR_INDAS_103_110` | With respect to point (c), determine defer tax on Trade Investment for the  |
| `FR` | `near_duplicate` | 0.727 | `#843` | `#845` | `FR_INDAS_103_110` / `FR_INDAS_103_110` | With respect to point (a), determine the tax base of Trade Receivables for  |
| `FR` | `near_duplicate` | 0.727 | `#844` | `#846` | `FR_INDAS_103_110` / `FR_INDAS_103_110` | With respect to point (a), determine defer tax on Trade Receivables for the |
| `FR` | `near_duplicate` | 0.727 | `#845` | `#847` | `FR_INDAS_103_110` / `FR_INDAS_36_38` | With respect to point (b), determine the tax base of Inventories for the ye |
| `FR` | `near_duplicate` | 0.727 | `#846` | `#848` | `FR_INDAS_103_110` / `FR_INDAS_36_38` | With respect to point (b), determine defer tax on Inventories for the year  |
| `FR` | `near_duplicate` | 0.727 | `#882` | `#898` | `FR_INDAS_103_110` / `FR_INDAS_103_110` | At what amount HSL shall carry its investments in NM Limited in its consoli |

## 7. Data Integrity & Learner-Progress Preservation

| Table | Pre-Migration Rows | Post-Migration Rows | Preserved |
| --- | ---: | ---: | --- |
| `mcqs` | 805 | 805 | Yes |
| `chapters` | 126 | 126 | Yes |
| `attempt_events` | 1 | 1 | Yes |
| `question_state` | 72 | 72 | Yes |
| `mistakes_book` | 43 | 43 | Yes |
| `bookmarks` | 0 | 0 | Yes |
| `question_reports` | 0 | 0 | Yes |
| `attempts` | 8 | 8 | Yes |

## 8. Remaining Academic Risks (Honest Scope)

- **194 legacy MCQs** still lack specific `why_incorrect_*` distractor rationales (`FR: 134`, `A: 38`, `B: 22`). Not auto-fabricated.
- **22 legacy FR PDF MCQs** (`#822`–`#949`) contain formula-only explanations `< 40` chars and need human/authoritative Ind AS walkthroughs.
- **`DT` (`23/28` ch), `IDT` (`27/32` ch), `AUDIT` (`9/19` ch), and `AFM` (`4/15` ch)** still have `<= 2` MCQs per chapter — prioritised for future authored packs.
- **`FR` (`7` umbrella chapters)** uses grouped chapters rather than individual Ind AS-level syllabus chapters.
- **Amendment-sensitive items** without explicit `attempt` tags (primarily SPOM Sets `A`/`B`) remain marked for May 2027 statutory verification.
