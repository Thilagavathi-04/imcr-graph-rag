from __future__ import annotations

from dataclasses import dataclass


@dataclass
class QuestionEvalResult:
    qid: str
    question: str
    expected_refusal: bool
    actual_refusal: bool
    guideline_hit: bool
    citation_valid: bool
    answer_keyword_hit_rate: float
    matched_guidelines: list[str]
    citation_count: int
    grounding_score: float


def evaluate_single(item: dict, response: dict) -> QuestionEvalResult:
    expected_refusal = bool(item.get("expected_refusal", False))
    actual_refusal = bool(response.get("refused", False))
    matched_guidelines: list[str] = response.get("matched_guidelines", [])
    citations: list[dict] = response.get("citations", [])
    answer_text = (response.get("answer") or "").lower()

    # Guideline retrieval accuracy
    exp_g_kws = [k.lower() for k in item.get("expected_guideline_keywords", [])]
    if expected_refusal:
        guideline_hit = actual_refusal
    else:
        haystack = " ".join(matched_guidelines).lower() + " " + " ".join(
            (c.get("guideline_name", "") + " " + c.get("source_document", "")).lower()
            for c in citations
        )
        guideline_hit = any(kw in haystack for kw in exp_g_kws) if exp_g_kws else bool(matched_guidelines)

    # Citation provenance validity
    if expected_refusal:
        citation_valid = actual_refusal and len(citations) == 0
    else:
        citation_valid = len(citations) > 0 and all(
            bool(c.get("guideline_name"))
            and bool(c.get("source_document"))
            and int(c.get("page", 0)) >= 1
            and str(c.get("source_url", "")).startswith("https://")
            for c in citations
        )

    # Answer keyword coverage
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
        citation_valid=citation_valid,
        answer_keyword_hit_rate=kw_rate,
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
        "citation_accuracy": round(citation_acc, 4),
        "refusal_accuracy": round(refusal_acc, 4),
        "false_refusal_rate": round(false_refusal_rate, 4),
        "avg_answer_keyword_coverage": round(avg_kw_cov, 4),
        "avg_grounding_score": round(avg_grounding, 4),
    }
