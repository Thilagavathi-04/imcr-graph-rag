from __future__ import annotations

from shared.neo4j_client import Neo4jClient
from shared.schemas import AskResponse
from shared.versioning import get_active_kg_version
from qa_pipeline.step1_question_understanding import understand_question
from qa_pipeline.step2_graph_retrieval import retrieve_from_graph
from qa_pipeline.step3_evidence_assembly import assemble_evidence
from qa_pipeline.step4_answer_generation import generate_answer
from qa_pipeline.step5_citation_validation import validate_citation_and_grounding


def answer_question(question: str, top_k: int = 8, client: Neo4jClient | None = None) -> AskResponse:
    own_client = client is None
    neo = client or Neo4jClient()
    try:
        parsed = understand_question(question)
        retrieval = retrieve_from_graph(neo, parsed, top_k=top_k)
        evidence = assemble_evidence(parsed, retrieval)
        draft = generate_answer(parsed, evidence)
        return validate_citation_and_grounding(parsed, evidence, draft, get_active_kg_version())
    finally:
        if own_client:
            neo.close()
