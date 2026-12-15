from __future__ import annotations

from shared.schemas import AskResponse
from qa_pipeline.step1_question_understanding import ParsedQuestion
from qa_pipeline.step3_evidence_assembly import AssembledEvidence


def validate_citation_and_grounding(
    parsed: ParsedQuestion,
    evidence: AssembledEvidence,
    draft_answer: str,
    kg_version: str,
) -> AskResponse:
    """Verify every citation has full provenance and the answer is grounded in graph evidence."""
    if not evidence.sufficient:
        return AskResponse(
            question=parsed.raw_question,
            answer=draft_answer,
            refused=True,
            refusal_reason=evidence.refusal_reason,
            identified_entities=parsed.key_terms,
            matched_guidelines=[],
            citations=[],
            graph_paths=[],
            grounding_score=0.0,
            kg_version=kg_version,
        )

    valid_citations = [
        c for c in evidence.citations
        if c.guideline_name and c.source_document and c.page >= 1 and c.source_url
    ]

    if not valid_citations:
        return AskResponse(
            question=parsed.raw_question,
            answer=(
                "I cannot provide a verified answer because no traceable ICMR guideline citation "
                "(document, page, and source URL) was found."
            ),
            refused=True,
            refusal_reason="Missing verifiable provenance citations.",
            identified_entities=parsed.key_terms,
            matched_guidelines=[],
            citations=[],
            graph_paths=[],
            grounding_score=0.0,
            kg_version=kg_version,
        )

    # Compute grounding score: proportion of citations referenced or supported by graph paths
    answer_lower = draft_answer.lower()
    cited_hits = sum(1 for c in valid_citations if c.guideline_name.lower() in answer_lower)
    path_support = min(1.0, len(evidence.graph_paths) / 5.0) if evidence.graph_paths else 0.3
    grounding_score = round(min(1.0, 0.5 * (cited_hits > 0) + 0.5 * path_support), 3)

    return AskResponse(
        question=parsed.raw_question,
        answer=draft_answer,
        refused=False,
        refusal_reason="",
        identified_entities=parsed.key_terms,
        matched_guidelines=evidence.matched_guidelines,
        citations=valid_citations,
        graph_paths=evidence.graph_paths,
        grounding_score=grounding_score,
        kg_version=kg_version,
    )
