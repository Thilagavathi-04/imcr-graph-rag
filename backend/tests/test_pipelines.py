from __future__ import annotations

from shared.schemas import EntityLabel, GraphNode, GraphRelationship, RelationshipType
from shared.text_utils import canonicalize_entity_name, expand_clinical_terms, is_filler_or_empty
from ingestion_pipeline.step5_resolution import resolve_and_deduplicate
from ingestion_pipeline.step6_validation_and_load import validate_graph
from qa_pipeline.step1_question_understanding import understand_question


def test_filler_filtering():
    assert is_filler_or_empty("")
    assert is_filler_or_empty("Page 1 of 2")
    assert is_filler_or_empty("Standard Treatment Workflow")
    assert is_filler_or_empty("12345")
    assert not is_filler_or_empty("Amoxicillin 500 mg TDS")


def test_abbreviation_expansion():
    terms = expand_clinical_terms("STEMI management at PHC")
    assert "st-elevation myocardial infarction" in terms
    assert "primary health centre" in terms


def test_resolution_and_validation():
    n1 = GraphNode(
        node_id="c_1",
        label=EntityLabel.CONDITION,
        name="Acute Rhinosinusitis",
        canonical_name=canonicalize_entity_name("Acute Rhinosinusitis"),
        guideline_name="Acute Rhinosinusitis",
        source_document="ICMR STW - ENT",
        source_page=1,
        source_url="https://www.icmr.gov.in/example.pdf",
    )
    n2 = GraphNode(
        node_id="c_2",
        label=EntityLabel.CONDITION,
        name="Acute Rhinosinusitis",
        canonical_name=canonicalize_entity_name("Acute Rhinosinusitis"),
        guideline_name="Acute Rhinosinusitis",
        source_document="ICMR STW - ENT",
        source_page=2,
        source_url="https://www.icmr.gov.in/example.pdf",
    )
    d1 = GraphNode(
        node_id="d_1",
        label=EntityLabel.DRUG,
        name="Amoxicillin",
        canonical_name="amoxicillin",
        guideline_name="Acute Rhinosinusitis",
        source_document="ICMR STW - ENT",
        source_page=1,
        source_url="https://www.icmr.gov.in/example.pdf",
    )
    rel = GraphRelationship(
        rel_id="r_1",
        source_id="c_2",
        target_id="d_1",
        rel_type=RelationshipType.TREATED_WITH,
        guideline_name="Acute Rhinosinusitis",
        source_document="ICMR STW - ENT",
        source_page=1,
        source_url="https://www.icmr.gov.in/example.pdf",
    )
    nodes, rels = resolve_and_deduplicate([n1, n2, d1], [rel])
    assert len(nodes) == 2
    assert len(rels) == 1
    assert rels[0].source_id == "c_1"
    valid, errors = validate_graph(nodes, rels)
    assert valid, errors


def test_question_understanding():
    parsed = understand_question("What are the red flags for STEMI?")
    assert parsed.intent == "red_flags"
    assert "stemi" in parsed.expanded_terms
    assert "st-elevation myocardial infarction" in parsed.expanded_terms
