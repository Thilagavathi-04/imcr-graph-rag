from __future__ import annotations

from shared.schemas import AnswerItem, AnswerSection, AskResponse
from qa_pipeline.step1_question_understanding import ParsedQuestion
from qa_pipeline.step3_evidence_assembly import AssembledEvidence
from qa_pipeline.step4_answer_generation import StructuredAnswer


def _refusal(parsed: ParsedQuestion, answer: str, reason: str, kg_version: str) -> AskResponse:
    return AskResponse(
        question=parsed.raw_question,
        answer=answer,
        summary=reason,
        refused=True,
        refusal_reason=reason,
        identified_entities=parsed.key_terms,
        kg_version=kg_version,
    )


def validate_citation_and_grounding(
    parsed: ParsedQuestion,
    evidence: AssembledEvidence,
    structured: StructuredAnswer,
    kg_version: str,
) -> AskResponse:
    """Verify every citation has full provenance and every answer bullet is backed by a valid citation."""
    if not evidence.sufficient:
        return _refusal(parsed, structured.answer_text, evidence.refusal_reason, kg_version)

    # 1. Keep only citations with complete provenance; remap 1-based ids accordingly
    id_remap: dict[int, int] = {}
    valid_citations = []
    for old_idx, c in enumerate(structured.citations, start=1):
        if c.guideline_name and c.source_document and c.page >= 1 and c.source_url.startswith("http"):
            valid_citations.append(c)
            id_remap[old_idx] = len(valid_citations)

    if not valid_citations:
        return _refusal(
            parsed,
            "I can't provide a verified answer because no traceable ICMR citation (document, page and link) was found.",
            "Missing verifiable provenance citations.",
            kg_version,
        )

    # 2. Drop any bullet that is not backed by at least one valid citation
    total_items = 0
    grounded_items = 0
    sections: list[AnswerSection] = []
    for sec in structured.sections:
        items: list[AnswerItem] = []
        for it in sec.items:
            total_items += 1
            ids = [id_remap[i] for i in it.citation_ids if i in id_remap]
            if ids:
                grounded_items += 1
                items.append(AnswerItem(text=it.text, citation_ids=ids))
        if items:
            sections.append(AnswerSection(title=sec.title, items=items))

    # 3. Grounding score = share of grounded bullets, blended with graph-path support
    item_ratio = (grounded_items / total_items) if total_items else 0.5
    path_support = min(1.0, len(evidence.graph_paths) / 5.0) if evidence.graph_paths else 0.3
    grounding_score = round(0.7 * item_ratio + 0.3 * path_support, 3)

    return AskResponse(
        question=parsed.raw_question,
        answer=structured.answer_text,
        summary=structured.summary,
        primary_guideline=structured.primary_guideline,
        primary_source_document=structured.primary_source_document,
        sections=sections,
        refused=False,
        refusal_reason="",
        identified_entities=parsed.key_terms,
        matched_guidelines=structured.matched_guidelines,
        citations=valid_citations,
        graph_paths=evidence.graph_paths,
        grounding_score=grounding_score,
        kg_version=kg_version,
    )
