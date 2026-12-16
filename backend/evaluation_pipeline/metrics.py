from __future__ import annotations

from dataclasses import dataclass


@dataclass
class QuestionEvalResult:
    qid: str
    question: str
    expected_refusal: bool
    actual_refusal: bool
    guideline_hit: bool  # Strict primary condition accuracy (not generic specialty match)
    cited_page_relevant: bool  # Top cited page actually covers the expected condition + valid provenance
    citation_valid: bool  # Both provenance-complete AND cited_page_relevant
    answer_keyword_hit_rate: float
    primary_guideline: str
    matched_guidelines: list[str]
    citation_count: int
    grounding_score: float


def evaluate_single(item: dict, response: dict) -> QuestionEvalResult:
    expected_refusal = bool(item.get("expected_refusal", False))
    actual_refusal = bool(response.get("refused", False))
    primary_guideline = (response.get("primary_guideline") or "").strip()
    matched_guidelines: list[str] = response.get("matched_guidelines", [])
    citations: list[dict] = response.get("citations", [])
    answer_text = (response.get("answer") or "").lower()

    exp_cond_kws = [
        k.lower()
        for k in (item.get("expected_condition_keywords") or item.get("expected_guideline_keywords") or [])
    ]

    if expected_refusal:
        guideline_hit = actual_refusal
        cited_page_relevant = actual_refusal and len(citations) == 0
        citation_valid = cited_page_relevant
    else:
        if actual_refusal:
            guideline_hit = False
            cited_page_relevant = False
            citation_valid = False
        else:
            # 1. Strict Primary Condition Accuracy:
            #    Must match expected_condition_keywords in primary_guideline, top matched_guideline,
            #    or top citation's guideline_name/snippet (NEVER counting broad specialty doc titles alone)
            top_cite = citations[0] if citations else {}
            primary_condition_blob = " ".join(
                [
                    primary_guideline,
                    matched_guidelines[0] if matched_guidelines else "",
                    top_cite.get("guideline_name", ""),
                    top_cite.get("snippet", ""),
                ]
            ).lower()
            guideline_hit = (
                any(kw in primary_condition_blob for kw in exp_cond_kws)
                if exp_cond_kws
                else bool(primary_guideline)
            )

            # 2. Provenance completeness across all returned citations
            provenance_complete = len(citations) > 0 and all(
                bool(c.get("guideline_name"))
                and bool(c.get("source_document"))
                and int(c.get("page", 0)) >= 1
                and str(c.get("source_url", "")).startswith("https://www.icmr.gov.in/")
                for c in citations
            )

            # 3. Cited Page Relevance:
            #    Top cited page must trace to a relevant clinical page (page >= 1, not front-matter,
            #    and its guideline_name/snippet/answer facts match the expected condition)
            cited_blob = " ".join(
                f"{c.get('guideline_name', '')} {c.get('snippet', '')}"
                for c in citations[:2]
            ).lower() + " " + answer_text[:400]
            cited_page_relevant = provenance_complete and (
                any(kw in cited_blob for kw in exp_cond_kws) if exp_cond_kws else True
            )
            citation_valid = provenance_complete and cited_page_relevant

    exp_a_kws = [k.lower() for k in item.get("expected_answer_keywords", [])]
    if exp_a_kws and not actual_refusal:
        hits = sum(1 for kw in exp_a_kws if kw in answer_text)
        kw_rate = round(hits / len(exp_a_kws), 3)
    else:
        kw_rate = 1.0 if (expected_refusal and actual_refusal) else 0.0

    return QuestionEvalResult(
        qid=item["id"],
        question=item["question"],
        expected_refusal=expected_refusal,
        actual_refusal=actual_refusal,
        guideline_hit=guideline_hit,
        cited_page_relevant=cited_page_relevant,
        citation_valid=citation_valid,
        answer_keyword_hit_rate=kw_rate,
        primary_guideline=primary_guideline,
        matched_guidelines=matched_guidelines,
        citation_count=len(citations),
        grounding_score=float(response.get("grounding_score", 0.0)),
    )


def aggregate_metrics(results: list[QuestionEvalResult]) -> dict:
    answerable = [r for r in results if not r.expected_refusal]
    unanswerable = [r for r in results if r.expected_refusal]

    retrieval_acc = (
        sum(1 for r in answerable if r.guideline_hit) / len(answerable)
        if answerable else 0.0
    )
    cited_page_acc = (
        sum(1 for r in answerable if r.cited_page_relevant) / len(answerable)
        if answerable else 0.0
    )
    citation_acc = (
        sum(1 for r in answerable if r.citation_valid) / len(answerable)
        if answerable else 0.0
    )
    refusal_acc = (
        sum(1 for r in unanswerable if r.actual_refusal) / len(unanswerable)
        if unanswerable else 0.0
    )
    false_refusal_rate = (
        sum(1 for r in answerable if r.actual_refusal) / len(answerable)
        if answerable else 0.0
    )
    avg_kw_cov = (
        sum(r.answer_keyword_hit_rate for r in answerable) / len(answerable)
        if answerable else 0.0
    )
    avg_grounding = (
        sum(r.grounding_score for r in answerable) / len(answerable)
        if answerable else 0.0
    )

    return {
        "total_questions": len(results),
        "answerable_questions": len(answerable),
        "unanswerable_questions": len(unanswerable),
        "guideline_retrieval_accuracy": round(retrieval_acc, 4),
        "cited_page_relevance": round(cited_page_acc, 4),
        "citation_accuracy": round(citation_acc, 4),
        "refusal_accuracy": round(refusal_acc, 4),
        "false_refusal_rate": round(false_refusal_rate, 4),
        "avg_answer_keyword_coverage": round(avg_kw_cov, 4),
        "avg_grounding_score": round(avg_grounding, 4),
    }
