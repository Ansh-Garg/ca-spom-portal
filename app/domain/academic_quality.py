"""Pure academic quality, taxonomy, duplicate-detection & last-mile revision engine.

Zero database or HTTP imports so every rule is fast, deterministic, and unit-testable.
Never marks unreviewed content as approved and never fabricates statutory references.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

from app.domain.content_audit import is_boilerplate_reason, normalize_review_status

# Canonical 12 question types (Part VI)
QUESTION_TYPES: tuple[str, ...] = (
    "conceptual_application",
    "provision_based",
    "exception_based",
    "distinction_based",
    "condition_based",
    "numerical_application",
    "case_based",
    "integrated",
    "amendment_based",
    "trap_based",
    "assertion_reason",
    "statement_combination",
)

QUESTION_TYPE_LABELS: dict[str, str] = {
    "conceptual_application": "Conceptual Application",
    "provision_based": "Provision-Based",
    "exception_based": "Exception-Based",
    "distinction_based": "Distinction-Based",
    "condition_based": "Condition-Based",
    "numerical_application": "Numerical Application",
    "case_based": "Case-Based",
    "integrated": "Integrated / Cross-Chapter",
    "amendment_based": "Amendment-Based",
    "trap_based": "Trap-Based",
    "assertion_reason": "Assertion / Reason",
    "statement_combination": "Statement Combination",
}

# Canonical 5 cognitive levels (Part VI.7.1)
COGNITIVE_LEVELS: dict[int, str] = {
    1: "Essential Recall",
    2: "Conceptual Understanding",
    3: "Practical Application",
    4: "Analytical Distinction",
    5: "Integrated Exam Application",
}

# Canonical 30-category trap taxonomy (Part VII)
TRAP_TAXONOMY: tuple[str, ...] = (
    "general_vs_exception",
    "condition_vs_consequence",
    "eligibility_vs_disqualification",
    "shall_vs_may",
    "before_vs_after",
    "within_vs_exceeding",
    "min_vs_max_threshold",
    "calendar_vs_working_days",
    "applicable_vs_transaction_date",
    "recognition_vs_measurement",
    "capital_vs_revenue",
    "provision_vs_disclosure",
    "management_vs_auditor_resp",
    "statutory_vs_guidance",
    "general_vs_special_provision",
    "individual_vs_consolidated",
    "domestic_vs_international",
    "taxable_vs_exempt",
    "eligible_vs_blocked_itc",
    "actual_vs_deemed",
    "mandatory_vs_discretionary",
    "formula_vs_application",
    "method_vs_assumption",
    "old_vs_amended",
    "threshold_applicability_vs_calc",
    "principal_vs_proviso",
    "definition_vs_scope",
    "exclusion_vs_exemption",
    "correct_vs_incomplete",
    "red_herring_facts",
)

TRAP_LABELS: dict[str, str] = {
    "general_vs_exception": "General Rule vs Exception",
    "condition_vs_consequence": "Condition vs Consequence",
    "eligibility_vs_disqualification": "Eligibility vs Disqualification",
    "shall_vs_may": "Shall vs May",
    "before_vs_after": "Before vs After",
    "within_vs_exceeding": "Within vs Exceeding",
    "min_vs_max_threshold": "Minimum vs Maximum Threshold",
    "calendar_vs_working_days": "Calendar vs Working Days",
    "applicable_vs_transaction_date": "Applicable vs Transaction Date",
    "recognition_vs_measurement": "Recognition vs Measurement",
    "capital_vs_revenue": "Capital vs Revenue",
    "provision_vs_disclosure": "Provision vs Disclosure",
    "management_vs_auditor_resp": "Management vs Auditor Responsibility",
    "statutory_vs_guidance": "Statutory vs Guidance",
    "general_vs_special_provision": "General vs Special Provision",
    "individual_vs_consolidated": "Individual vs Consolidated",
    "domestic_vs_international": "Domestic vs International",
    "taxable_vs_exempt": "Taxable vs Exempt",
    "eligible_vs_blocked_itc": "Eligible vs Blocked ITC",
    "actual_vs_deemed": "Actual vs Deemed",
    "mandatory_vs_discretionary": "Mandatory vs Discretionary",
    "formula_vs_application": "Formula vs Application",
    "method_vs_assumption": "Method vs Assumption",
    "old_vs_amended": "Old vs Amended Provision",
    "threshold_applicability_vs_calc": "Threshold Applicability vs Calculation",
    "principal_vs_proviso": "Principal Provision vs Proviso",
    "definition_vs_scope": "Definition vs Scope",
    "exclusion_vs_exemption": "Exclusion vs Exemption",
    "correct_vs_incomplete": "Correct vs Incomplete Statement",
    "red_herring_facts": "Red-Herring Facts",
}

# Canonical 8-status academic lifecycle (Part X.11.2)
LIFECYCLE_STATUSES: tuple[str, ...] = (
    "draft",
    "under_review",
    "needs_correction",
    "approved",
    "published",
    "flagged",
    "deprecated",
    "superseded",
)

_AMENDMENT_RE = re.compile(
    r"\b(finance act|fa\s*202[456]|amend(?:ed|ment)|omitted|substituted|inserted|"
    r"w\.e\.f\.?|effective from|cir\.?\s*\d+/\d+|n/n\s*\d+/\d+|income[- ]tax act,\s*2025|"
    r"tax year\s*2026|sunset|new regime|abolished|74a|128a|16\(5\)|rule\s*88a|rule\s*31b)\b",
    re.I,
)

_STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "which", "under", "what",
    "will", "does", "have", "been", "into", "such", "their", "there", "where", "when",
    "then", "than", "only", "also", "must", "shall", "would", "could", "should", "about",
    "following", "correct", "statement", "statements", "company", "limited", "ltd",
})

_TRAP_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("old_vs_amended", _AMENDMENT_RE),
    ("eligible_vs_blocked_itc", re.compile(r"\b(17\(5\)|blocked credit|itc|input tax credit|rule 42|rule 43|reversal)\b", re.I)),
    ("taxable_vs_exempt", re.compile(r"\b(zero[- ]rated|nil[- ]rated|exempt supply|non[- ]taxable|exempted|12/2017)\b", re.I)),
    ("actual_vs_deemed", re.compile(r"\b(deemed|schedule i|fictitious|without consideration|composite|mixed supply)\b", re.I)),
    ("shall_vs_may", re.compile(r"\b(shall vs\.? may|shall|discretionary|mandatoril?y|optional)\b", re.I)),
    ("mandatory_vs_discretionary", re.compile(r"\b(mandatory|compulsory|must obtain|required to|not optional)\b", re.I)),
    ("management_vs_auditor_resp", re.compile(r"\b(management responsibility|auditor'?s? responsibility|sa 200|sa 240|sa 580|tcwg)\b", re.I)),
    ("individual_vs_consolidated", re.compile(r"\b(consolidated|separate financial|cfs|sfs|ind as 110|ind as 27|ind as 103|nci|goodwill)\b", re.I)),
    ("recognition_vs_measurement", re.compile(r"\b(recognis|recogniz|derecogn|measurement basis|fair value|amortised cost|fvoci|fvtpl|carrying amount)\b", re.I)),
    ("capital_vs_revenue", re.compile(r"\b(capital vs\.? revenue|capital receipt|capital expenditure|capitalised|revenue expenditure)\b", re.I)),
    ("provision_vs_disclosure", re.compile(r"\b(disclosure|contingent liabilit|ind as 37|present in|off[- ]balance)\b", re.I)),
    ("eligibility_vs_disqualification", re.compile(r"\b(disqualif|eligib|vacat(?:e|ion)|164|167|ineligib|fit and proper)\b", re.I)),
    ("calendar_vs_working_days", re.compile(r"\b(working days|calendar days|business days)\b", re.I)),
    ("min_vs_max_threshold", re.compile(r"\b(whichever is lower|whichever is higher|maximum|minimum|at least|not exceeding|cap of|ceiling)\b", re.I)),
    ("within_vs_exceeding", re.compile(r"\b(exceeding|exceeds|more than|less than|within \d+\s*(?:days|months|years)|up to)\b", re.I)),
    ("before_vs_after", re.compile(r"\b(prior to|before|after|subsequent to|preceding|retrospective|prospective)\b", re.I)),
    ("principal_vs_proviso", re.compile(r"\b(proviso|explanation to|non[- ]obstante|notwithstanding)\b", re.I)),
    ("exclusion_vs_exemption", re.compile(r"\b(exclusion|excluded from|schedule iii|outside the scope|neither a supply)\b", re.I)),
    ("general_vs_exception", re.compile(r"\b(except|exception|unless|carve[- ]out|save as)\b", re.I)),
    ("general_vs_special_provision", re.compile(r"\b(special provision|override|overriding|specific over general|lex specialis)\b", re.I)),
    ("domestic_vs_international", re.compile(r"\b(non[- ]resident|foreign|cross[- ]border|dtaa|fema|poem|overseas|sez|export|import)\b", re.I)),
    ("applicable_vs_transaction_date", re.compile(r"\b(time of supply|relevant date|cut[- ]off|effective date|date of invoice|date of payment)\b", re.I)),
    ("formula_vs_application", re.compile(r"\b(formula|ratio|duration|var |beta|capm|wacc|eva|irr|npv|put[- ]call|sharpe|throughput)\b", re.I)),
    ("method_vs_assumption", re.compile(r"\b(assumption|emh|method|model|apt|mm |gordon|fisher|h[- ]model|real option)\b", re.I)),
    ("threshold_applicability_vs_calc", re.compile(r"\b(aggregate turnover|turnover limit|threshold|sec 22|44ab|sec 63|10 crore|1 crore|50 lakh)\b", re.I)),
    ("definition_vs_scope", re.compile(r"\b(definition|meaning of|scope of|includes|does not include|construed as)\b", re.I)),
    ("statutory_vs_guidance", re.compile(r"\b(guidance note|code of ethics|sqc 1|ssae|sae|srs|sre|framework)\b", re.I)),
    ("condition_vs_consequence", re.compile(r"\b(consequence|penalty|interest under|void|invalid|liable to|failing which)\b", re.I)),
    ("correct_vs_incomplete", re.compile(r"\b(only|both \(1\) and \(2\)|all of the above|statement i|assertion)\b", re.I)),
)


def normalize_lifecycle_status(raw: Any) -> str:
    s = str(raw or "").strip().lower()
    if s in LIFECYCLE_STATUSES:
        return s
    legacy = normalize_review_status(raw)
    if legacy == "approved":
        return "approved"
    if legacy == "rejected":
        return "flagged"
    if legacy == "draft":
        return "draft"
    return "under_review"


def _norm_text(s: Any) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", str(s or "").lower())).strip()


def _content_tokens(s: Any) -> frozenset[str]:
    return frozenset(w for w in _norm_text(s).split() if len(w) >= 3 and w not in _STOPWORDS)


def _strip_md(s: str) -> str:
    return s.replace("*", "")


def classify_mcq_metadata(row: dict[str, Any]) -> dict[str, Any]:
    """Deterministically infer academic metadata from an MCQ row.

    Outputs are explicitly flagged as heuristic (`auto_classified=True`) so they
    support filtering/auditing without ever substituting for human approval.
    """
    q = str(row.get("question") or "")
    expl = str(row.get("explanation") or "")
    tip = str(row.get("exam_tip") or "")
    sec = str(row.get("section_ref") or "")
    src_tag = str(row.get("source_tag") or "")
    topic = str(row.get("topic") or "")
    set_name = str(row.get("set_name") or "").upper()
    case_on = bool(row.get("is_case_study")) or len(str(row.get("case_scenario") or "").strip()) >= 80
    combined = f"{q} {tip} {sec} {expl[:500]}"

    amendment_sensitive = bool(_AMENDMENT_RE.search(f"{q} {sec} {tip} {row.get('amendment_note') or ''}"))
    has_numbers = bool(re.search(r"(?:₹|rs\.?|usd|€|\$|%)\s*\d|\b\d+(?:\.\d+)?\s*(?:%|crore|lakh|cr\b|m\b|days|months|years)", q, re.I))
    has_calc = bool(re.search(r"\b(compute|calculate|determine|amount of|value of|net present|npv|eva|beta|eps|cost of|tax base|ratio|yield|margin|variance)\b", q, re.I))

    # Question type
    if re.search(r"\bassertion\b", q, re.I) and re.search(r"\breason\b", q, re.I):
        qtype = "assertion_reason"
    elif re.search(r"\bstatement\s*(?:i|1)\b", q, re.I) and re.search(r"\bstatement\s*(?:ii|2)\b", q, re.I):
        qtype = "statement_combination"
    elif set_name == "IBS" or (re.search(r"×|cross[- ]chapter|integrated|ind as .+ gst|sec .+ and sec", f"{topic} {src_tag} {tip}", re.I)):
        qtype = "integrated"
    elif case_on:
        qtype = "case_based"
    elif amendment_sensitive and re.search(r"finance act|fa\s*202[456]|amend|omitted|w\.e\.f|income[- ]tax act,\s*2025", f"{q} {tip}", re.I):
        qtype = "amendment_based"
    elif has_numbers and has_calc:
        qtype = "numerical_application"
    elif re.search(r"\b(distinction|differentiates|unlike|whereas|compared to|contrast|versus|\bvs\.?\b)\b", q, re.I):
        qtype = "distinction_based"
    elif re.search(r"\b(except|exception|unless|carve[- ]out|not eligible|excluded from)\b", q, re.I):
        qtype = "exception_based"
    elif re.search(r"\b(must be satisfied|conditions?|eligib|qualify|disqualif|threshold|prior approval)\b", q, re.I):
        qtype = "condition_based"
    elif src_tag == "Conceptual Framework" or re.search(r"\b(conceptual|underlying principle|philosophy|rationale|why does)\b", f"{q} {src_tag}", re.I):
        qtype = "conceptual_application"
    elif re.search(r"\b(trap|overlook|misleading|pitfall|common error)\b", tip, re.I) and len(q) >= 160:
        qtype = "trap_based"
    else:
        qtype = "provision_based"

    # Cognitive level (1-5)
    diff = str(row.get("difficulty") or "").strip().lower()
    if qtype == "integrated" or (case_on and qtype in ("numerical_application", "statement_combination")):
        level = 5
    elif qtype in ("distinction_based", "exception_based", "assertion_reason", "statement_combination", "amendment_based") or diff == "hard":
        level = 4
    elif qtype in ("case_based", "numerical_application", "condition_based", "trap_based") or (len(q) >= 170 and has_numbers):
        level = 3
    elif qtype == "conceptual_application" or re.search(r"\b(why|explain|reason|distinguish|compare|implies)\b", q, re.I):
        level = 2
    else:
        level = 1

    # Trap category (first specific match across tip+sec+question, fallback to correct_vs_incomplete)
    trap = ""
    search_order = f"{tip} {q} {sec}"
    for cat, pat in _TRAP_PATTERNS:
        if pat.search(search_order):
            trap = cat
            break
    if not trap:
        trap = "correct_vs_incomplete"

    concept = str(row.get("tested_concept") or "").strip()
    if not concept:
        base_topic = re.sub(r"\s+", " ", topic).strip()
        if sec.strip():
            short_sec = sec.split(";")[0].split(",")[0].strip()[:48]
            concept = f"{base_topic} ({short_sec})" if base_topic else short_sec
        else:
            concept = base_topic[:96] or str(row.get("chapter_code") or "")

    return {
        "question_type": qtype,
        "cognitive_level": level,
        "trap_category": trap,
        "tested_concept": concept[:120],
        "amendment_sensitive": 1 if amendment_sensitive else 0,
        "auto_classified": True,
    }


def score_mcq_academic(row: dict[str, Any], *, is_duplicate: bool = False) -> dict[str, Any]:
    """Evaluate one MCQ on the 100-point rubric (Part X.11.1) with critical-failure override.

    Weights:
      - Academic accuracy: 25
      - Syllabus relevance & importance: 15
      - Conceptual & application depth: 15
      - Question & option construction: 15
      - Explanation quality: 15
      - Trap & nuance coverage: 10
      - Source traceability & attempt applicability: 5
    """
    critical_failures: list[str] = []
    warnings: list[str] = []
    meta = classify_mcq_metadata(row)

    key = str(row.get("correct_option") or "").strip().upper()
    opts = {k: str(row.get(f"option_{k.lower()}") or "").strip() for k in ("A", "B", "C", "D")}
    q = str(row.get("question") or "").strip()
    expl = str(row.get("explanation") or "").strip()
    tip = str(row.get("exam_tip") or "").strip()
    sec_ref = str(row.get("section_ref") or "").strip()
    src_ref = str(row.get("source_url_or_ref") or "").strip()
    attempt = str(row.get("attempt") or "").strip()
    is_outdated = bool(row.get("is_outdated_law"))
    has_ch = bool(row.get("chapter_id")) and bool(str(row.get("chapter_code") or "").strip())

    # 1. Academic accuracy (25)
    acc = 25
    if key not in ("A", "B", "C", "D"):
        acc = 0
        critical_failures.append("invalid_answer_key")
    elif not opts.get(key):
        acc = 0
        critical_failures.append("empty_correct_option_text")
    if is_outdated:
        acc = 0
        critical_failures.append("outdated_law_flagged")
    if meta["amendment_sensitive"] and not attempt:
        acc = max(0, acc - 6)
        warnings.append("amendment_missing_attempt")

    # 2. Syllabus relevance & importance (15)
    syl = 15
    if not has_ch:
        syl -= 10
        critical_failures.append("missing_chapter_mapping")
    if not str(row.get("topic") or "").strip():
        syl -= 5
        warnings.append("missing_topic")

    # 3. Conceptual & application depth (15)
    lvl = int(row.get("cognitive_level") or meta["cognitive_level"])
    depth_map = {5: 15, 4: 14, 3: 12, 2: 10, 1: 7}
    depth = depth_map.get(lvl, 8)
    if len(q) < 60 and not row.get("is_case_study"):
        depth = max(0, depth - 4)
        warnings.append("very_short_stem")
    elif len(q) < 90 and not str(row.get("case_scenario") or "").strip():
        depth = max(0, depth - 2)
        warnings.append("short_stem_no_context")

    # 4. Question & option construction (15)
    const = 15
    empty_opts = [k for k in ("A", "B", "C", "D") if not opts[k]]
    if empty_opts:
        const -= min(12, 4 * len(empty_opts))
        critical_failures.append(f"empty_options:{','.join(empty_opts)}")
    else:
        norm_opts = [_norm_text(opts[k]) for k in ("A", "B", "C", "D")]
        if len(set(norm_opts)) < 4:
            const -= 8
            critical_failures.append("duplicate_option_text")
        lens = [len(opts[k]) for k in ("A", "B", "C", "D")]
        if key in opts and min(lens) > 0:
            corr_len = len(opts[key])
            other_avg = sum(lens[i] for i, k in enumerate(("A", "B", "C", "D")) if k != key) / 3.0
            if other_avg > 0 and corr_len > other_avg * 2.4 and corr_len - other_avg >= 60:
                const -= 3
                warnings.append("answer_length_clue")
        if re.search(r"all of the above|none of the above", " ".join(opts.values()), re.I):
            const -= 1
    if "*" in q or "*" in expl:
        const -= 1
        warnings.append("raw_markdown_asterisks")
    if is_duplicate:
        const -= 5
        warnings.append("duplicate_or_near_duplicate")

    # 5. Explanation quality (15)
    expl_score = 15
    missing_dist: list[str] = []
    boiler_dist: list[str] = []
    for k in ("A", "B", "C", "D"):
        if k == key:
            continue
        r = str(row.get(f"why_incorrect_{k.lower()}") or "").strip()
        if not r:
            missing_dist.append(k)
        elif is_boilerplate_reason(r):
            boiler_dist.append(k)
    if not expl:
        expl_score = 0
        critical_failures.append("missing_explanation")
    elif len(expl) < 40:
        expl_score = max(0, expl_score - 8)
        critical_failures.append("short_explanation")
    elif len(expl) < 100:
        expl_score = max(0, expl_score - 2)
        warnings.append("brief_explanation")
    if missing_dist:
        expl_score = max(0, expl_score - min(7, 2 * len(missing_dist) + 1))
        critical_failures.append(f"missing_distractors:{','.join(missing_dist)}")
    if boiler_dist:
        expl_score = max(0, expl_score - 4)
        critical_failures.append(f"boilerplate_distractors:{','.join(boiler_dist)}")

    # 6. Trap & nuance coverage (10)
    trap_score = 10
    if not tip:
        trap_score -= 6
        warnings.append("missing_exam_tip")
    elif len(tip) < 25:
        trap_score -= 3
        warnings.append("brief_exam_tip")
    if not (row.get("trap_category") or meta["trap_category"]):
        trap_score -= 2

    # 7. Source traceability & attempt applicability (5)
    src_score = 5
    if not (sec_ref or src_ref):
        src_score -= 3
        critical_failures.append("missing_source_ref")
    if not attempt:
        src_score -= 2
        warnings.append("unverified_attempt")

    breakdown = {
        "accuracy": max(0, acc),
        "syllabus": max(0, syl),
        "depth": max(0, depth),
        "construction": max(0, const),
        "explanation": max(0, expl_score),
        "trap": max(0, trap_score),
        "source": max(0, src_score),
    }
    total = max(0, min(100, sum(breakdown.values())))

    if total >= 90:
        tier = "excellent"
    elif total >= 80:
        tier = "acceptable"
    elif total >= 70:
        tier = "needs_revision"
    else:
        tier = "reject_or_rewrite"

    can_approve = (not critical_failures) and total >= 80

    # Remediation classification (Part XI.12)
    if is_outdated:
        action = "replace"
    elif is_duplicate:
        action = "merge"
    elif "invalid_answer_key" in critical_failures or "empty_correct_option_text" in critical_failures:
        action = "replace"
    elif "missing_explanation" in critical_failures or "short_explanation" in critical_failures:
        action = "rewrite"
    elif missing_dist or boiler_dist:
        action = "improve"
    elif meta["amendment_sensitive"] and not attempt:
        action = "verify"
    elif warnings:
        action = "improve"
    else:
        action = "retain"

    return {
        "id": row.get("id"),
        "set_name": row.get("set_name"),
        "chapter_code": row.get("chapter_code"),
        "score_100": total,
        "tier": tier,
        "breakdown": breakdown,
        "critical_failures": critical_failures,
        "warnings": warnings,
        "can_approve": can_approve,
        "remediation_action": action,
        "lifecycle_status": normalize_lifecycle_status(row.get("review_status")),
        "metadata": meta,
    }


def detect_duplicates(rows: list[dict[str, Any]], jaccard_threshold: float = 0.72) -> list[dict[str, Any]]:
    """Detect exact prefix duplicates and high-overlap near-duplicates within the same paper.

    Legitimate paired case-study questions referencing the same scenario only trigger when
    the question stems themselves share high token overlap.
    """
    seen_prefix: dict[tuple[str, str], dict[str, Any]] = {}
    pairs: list[dict[str, Any]] = []
    seen_pair_keys: set[tuple[int, int]] = set()
    prepared: list[tuple[int, str, str, frozenset[str], str]] = []

    for r in rows:
        qid = int(r.get("id") or 0)
        sn = str(r.get("set_name") or "").upper()
        ch = str(r.get("chapter_code") or "")
        q_raw = str(r.get("question") or "")
        norm = _norm_text(q_raw)
        if not norm:
            continue
        pref_key = (sn, norm[:120])
        if len(norm) >= 50 and pref_key in seen_prefix:
            prev = seen_prefix[pref_key]
            pair_key = (min(prev["id"], qid), max(prev["id"], qid))
            if pair_key not in seen_pair_keys:
                seen_pair_keys.add(pair_key)
                pairs.append({
                    "kind": "prefix_exact",
                    "similarity": 1.0,
                    "set_name": sn,
                    "id_a": pair_key[0],
                    "id_b": pair_key[1],
                    "chapter_a": prev["chapter_code"],
                    "chapter_b": ch,
                    "preview_a": prev["preview"],
                    "preview_b": q_raw[:120],
                })
        else:
            seen_prefix[pref_key] = {"id": qid, "chapter_code": ch, "preview": q_raw[:120]}
        prepared.append((qid, sn, ch, _content_tokens(q_raw), q_raw[:120]))

    n = len(prepared)
    for i in range(n):
        id1, s1, ch1, t1, p1 = prepared[i]
        if len(t1) < 7:
            continue
        for j in range(i + 1, n):
            id2, s2, ch2, t2, p2 = prepared[j]
            if s1 != s2 or len(t2) < 7:
                continue
            pair_key = (min(id1, id2), max(id1, id2))
            if pair_key in seen_pair_keys:
                continue
            inter = len(t1 & t2)
            if inter < 7:
                continue
            sim = inter / len(t1 | t2)
            if sim >= jaccard_threshold:
                seen_pair_keys.add(pair_key)
                pairs.append({
                    "kind": "near_duplicate",
                    "similarity": round(sim, 3),
                    "set_name": s1,
                    "id_a": pair_key[0],
                    "id_b": pair_key[1],
                    "chapter_a": ch1,
                    "chapter_b": ch2,
                    "preview_a": p1,
                    "preview_b": p2,
                })

    pairs.sort(key=lambda x: (-x["similarity"], x["set_name"], x["id_a"], x["id_b"]))
    return pairs


def build_coverage_matrix(
    chapters: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    *,
    duplicate_pairs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build honest per-chapter & per-paper coverage and quality summary (no fabricated claims)."""
    dups = duplicate_pairs if duplicate_pairs is not None else detect_duplicates(rows)
    # Mark only the later question in exact/high-confidence pairs (>=0.85) as duplicate candidate
    dup_ids: set[int] = {p["id_b"] for p in dups if p["similarity"] >= 0.85}

    scored = [score_mcq_academic(r, is_duplicate=(int(r.get("id") or 0) in dup_ids)) for r in rows]
    scored_by_id = {int(s["id"]): s for s in scored if s.get("id") is not None}

    by_paper_ch: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in rows:
        k = (str(r.get("set_name") or "").upper(), str(r.get("chapter_code") or ""))
        by_paper_ch.setdefault(k, []).append(r)

    chapter_matrix: list[dict[str, Any]] = []
    for ch in sorted(chapters, key=lambda c: (str(c.get("set_name") or ""), str(c.get("code") or ""))):
        sn = str(ch.get("set_name") or "").upper()
        code = str(ch.get("code") or "")
        items = by_paper_ch.get((sn, code), [])
        n_q = len(items)
        distinct_topics = len({str(i.get("topic") or "").strip().lower() for i in items if str(i.get("topic") or "").strip()})
        traps = {scored_by_id[int(i["id"])]["metadata"]["trap_category"] for i in items if int(i.get("id") or 0) in scored_by_id}
        levels = Counter(scored_by_id[int(i["id"])]["metadata"]["cognitive_level"] for i in items if int(i.get("id") or 0) in scored_by_id)
        approvable = sum(1 for i in items if int(i.get("id") or 0) in scored_by_id and scored_by_id[int(i["id"])]["can_approve"])
        avg_sc = round(sum(scored_by_id[int(i["id"])]["score_100"] for i in items if int(i.get("id") or 0) in scored_by_id) / n_q, 1) if n_q else 0.0
        amend_cnt = sum(1 for i in items if int(i.get("id") or 0) in scored_by_id and scored_by_id[int(i["id"])]["metadata"]["amendment_sensitive"])

        if n_q == 0:
            cov = "empty"
        elif n_q <= 2:
            cov = "critical_gap"
        elif n_q <= 5 or distinct_topics < 2:
            cov = "thin"
        elif approvable == n_q and len(traps) >= 3:
            cov = "strong"
        else:
            cov = "adequate"

        chapter_matrix.append({
            "set_name": sn,
            "chapter_code": code,
            "chapter_name": ch.get("name") or code,
            "mcq_count": n_q,
            "distinct_topics": distinct_topics,
            "distinct_traps": len(traps),
            "approvable": approvable,
            "avg_score_100": avg_sc,
            "amendment_sensitive": amend_cnt,
            "cognitive_mix": dict(sorted(levels.items())),
            "coverage_status": cov,
        })

    papers_summary: dict[str, dict[str, Any]] = {}
    for sn in sorted({str(r.get("set_name") or "").upper() for r in rows}):
        sub = [r for r in rows if str(r.get("set_name") or "").upper() == sn]
        scs = [scored_by_id[int(r["id"])] for r in sub if int(r.get("id") or 0) in scored_by_id]
        keys = Counter(str(r.get("correct_option") or "").strip().upper() for r in sub)
        max_share = round(max(keys.values()) / max(1, len(sub)) * 100, 1) if keys else 0.0
        papers_summary[sn] = {
            "total": len(sub),
            "avg_score_100": round(sum(x["score_100"] for x in scs) / max(1, len(scs)), 1),
            "approvable": sum(1 for x in scs if x["can_approve"]),
            "approved": sum(1 for x in scs if x["lifecycle_status"] == "approved"),
            "amendment_sensitive": sum(1 for x in scs if x["metadata"]["amendment_sensitive"]),
            "attempt_tagged": sum(1 for r in sub if str(r.get("attempt") or "").strip()),
            "key_distribution": dict(sorted(keys.items())),
            "key_skew_warning": max_share >= 45.0,
            "max_key_share_pct": max_share,
            "tiers": dict(Counter(x["tier"] for x in scs)),
            "remediation": dict(Counter(x["remediation_action"] for x in scs)),
            "chapters_critical_gap": sum(1 for c in chapter_matrix if c["set_name"] == sn and c["coverage_status"] in ("empty", "critical_gap")),
        }

    return {
        "total": len(rows),
        "avg_score_100": round(sum(s["score_100"] for s in scored) / max(1, len(scored)), 1),
        "tiers": dict(Counter(s["tier"] for s in scored)),
        "remediation": dict(Counter(s["remediation_action"] for s in scored)),
        "question_types": dict(Counter(s["metadata"]["question_type"] for s in scored).most_common()),
        "cognitive_levels": dict(sorted(Counter(s["metadata"]["cognitive_level"] for s in scored).items())),
        "trap_categories": dict(Counter(s["metadata"]["trap_category"] for s in scored).most_common()),
        "amendment_sensitive_count": sum(1 for s in scored if s["metadata"]["amendment_sensitive"]),
        "duplicate_pairs_count": len(dups),
        "duplicate_candidates_count": len(dup_ids),
        "duplicate_pairs": dups[:40],
        "approvable_count": sum(1 for s in scored if s["can_approve"]),
        "critical_failure_count": sum(1 for s in scored if s["critical_failures"]),
        "papers": papers_summary,
        "chapters": chapter_matrix,
        "scored": scored,
    }


def rank_last_mile_mcqs(
    mcqs: list[dict[str, Any]],
    *,
    learner_state_by_id: dict[int, dict[str, Any]] | None = None,
    mistake_ids: set[int] | None = None,
    count: int = 15,
) -> list[dict[str, Any]]:
    """Prioritise MCQs for last-mile exam revision without creating parallel counters.

    Combines single-source-of-truth learner state (`question_state`, `mistakes_book`)
    with academic value (trap taxonomy, amendment sensitivity, cognitive level, quality).
    """
    state_map = learner_state_by_id or {}
    mistakes = mistake_ids or set()
    scored_items: list[tuple[float, int, dict[str, Any]]] = []

    for m in mcqs:
        qid = int(m.get("id") or 0)
        st = state_map.get(qid) or {}
        attempts = int(st.get("attempts") or 0)
        correct = int(st.get("correct") or 0)
        last_result = str(st.get("last_result") or "").lower()
        mastery = str(st.get("mastery") or "")
        last_conf = str(st.get("last_confidence") or "").lower()
        conf_trend = str(st.get("confidence_trend") or "").lower()
        retrievability = st.get("retrievability")
        q_score = float(m.get("quality_score_100") or 0)
        if q_score <= 0:
            q_score = float(score_mcq_academic(m)["score_100"])

        lvl = int(m.get("cognitive_level") or 0) or int(classify_mcq_metadata(m)["cognitive_level"])
        amend = bool(m.get("amendment_sensitive")) or bool(classify_mcq_metadata(m)["amendment_sensitive"])
        trap = str(m.get("trap_category") or "") or classify_mcq_metadata(m)["trap_category"]
        qtype = str(m.get("question_type") or "") or classify_mcq_metadata(m)["question_type"]

        # Learner weakness signal (0..65) from single-source-of-truth question_state + mistakes_book
        pri = 0.0
        if qid in mistakes:
            pri += 35.0
        if attempts == 0:
            pri += 22.0
        elif mastery != "Mastered":
            if "correct" in st:
                acc = correct / max(1, attempts)
                pri += (1.0 - acc) * 28.0
            elif last_result == "incorrect":
                pri += 26.0
            else:
                pri += 14.0
        else:
            pri += 4.0  # Keep small chance for mastered high-yield checks
        if last_conf in ("guess", "unsure") or "guess" in conf_trend or "unsure" in conf_trend:
            pri += 16.0
        if retrievability is not None:
            try:
                r_val = float(retrievability)
                if 0.0 <= r_val < 0.7:
                    pri += (0.7 - r_val) * 20.0
            except (TypeError, ValueError):
                pass

        # Academic exam value signal (0..45)
        pri += min(20.0, q_score * 0.2)
        if amend:
            pri += 10.0
        if qtype in ("exception_based", "distinction_based", "integrated", "amendment_based", "trap_based"):
            pri += 8.0
        if trap in ("old_vs_amended", "general_vs_exception", "eligible_vs_blocked_itc", "shall_vs_may", "min_vs_max_threshold"):
            pri += 5.0
        if lvl in (3, 4, 5):
            pri += 4.0
        if m.get("source_tag") == "Conceptual Framework":
            pri += 6.0

        # Penalise broken/incomplete explanations from dominating last-mile revision
        if len(str(m.get("explanation") or "").strip()) < 40:
            pri -= 30.0

        scored_items.append((round(pri, 3), -qid, m))

    scored_items.sort(key=lambda x: (-x[0], x[1]))
    limit = max(1, int(count or 15))
    return [x[2] for x in scored_items[:limit]]
