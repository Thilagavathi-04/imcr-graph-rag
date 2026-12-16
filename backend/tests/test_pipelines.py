from __future__ import annotations

from pathlib import Path
import pytest

from evaluation_pipeline.metrics import evaluate_single
from ingestion_pipeline.step5_resolution import resolve_and_deduplicate
from ingestion_pipeline.step6_validation_and_load import export_versioned_snapshot, validate_graph
from qa_pipeline.step1_question_understanding import understand_question
from shared.audit_log import read_audit_logs, record_audit_event
from shared.schemas import EntityLabel, GraphNode, GraphRelationship, RelationshipType
from shared.text_utils import (
    canonicalize_entity_name,
    clean_and_validate_drug_name,
    expand_clinical_terms,
    extract_condition_from_title,
    is_bibliography_or_reference,
    is_date_or_front_matter_title,
    is_display_fragment,
    is_filler_or_empty,
    is_front_matter_page,
    is_garbled_text,
)
from shared.versioning import next_kg_version, normalize_version_tag, parse_version


def test_filler_date_garbled_and_bibliography_filtering():
    assert is_filler_or_empty("")
    assert is_filler_or_empty("Page 1 of 2")
    assert is_filler_or_empty("Standard Treatment Workflow")
    assert is_date_or_front_matter_title("October/ 2019")
    assert is_date_or_front_matter_title("ADVISORY COMMITTEE")
    assert is_date_or_front_matter_title("Printed in India")
    assert is_garbled_text("O§ vU j W-§ jUt US O-tU س jjUش")
    assert is_bibliography_or_reference("Byrne RA et al. 2023 ESC guidelines for the management of ACS")
    assert is_display_fragment("recent (within 1")
    assert is_display_fragment("cerebral hemorrhage or stroke of")
    assert not is_filler_or_empty("Amoxicillin 500 mg TDS for 5 days")
    assert not is_display_fragment("Transfer to PCI capable hospital immediately")


def test_strict_drug_and_condition_extraction():
    assert clean_and_validate_drug_name("Tab. Amoxicillin") == "Amoxicillin"
    assert clean_and_validate_drug_name("Add Tiotropium") == "Tiotropium"
    assert clean_and_validate_drug_name("Blood pressure > 100") is None
    assert clean_and_validate_drug_name("Monitor serum creatinine every") is None

    # Condition must NOT 1:1 duplicate Guideline wrapper names
    cond = extract_condition_from_title("ICMR STW - Image Guided Management of Obstructive Jaundice")
    assert cond == "Obstructive Jaundice"
    assert extract_condition_from_title("ICMR STW - Cardiology") is None


def test_abbreviation_and_spelling_expansion():
    terms = expand_clinical_terms("STEMI management at PHC")
    assert "st-elevation myocardial infarction" in terms
    assert "primary health centre" in terms
    assert "diarrhoea" in expand_clinical_terms("paediatric diarrhea")


def test_resolution_and_validation():
    n1 = GraphNode(
        node_id="c_1",
        label=EntityLabel.CONDITION,
        name="Acute Rhinosinusitis",
        canonical_name=canonicalize_entity_name("Acute Rhinosinusitis"),
        guideline_name="Acute Rhinosinusitis",
        source_document="ICMR STW - ENT",
        source_page=8,
        source_url="https://www.icmr.gov.in/example.pdf",
    )
    n2 = GraphNode(
        node_id="c_2",
        label=EntityLabel.CONDITION,
        name="Acute Rhinosinusitis",
        canonical_name=canonicalize_entity_name("Acute Rhinosinusitis"),
        guideline_name="Acute Rhinosinusitis",
        source_document="ICMR STW - ENT",
        source_page=9,
        source_url="https://www.icmr.gov.in/example.pdf",
    )
    d1 = GraphNode(
        node_id="d_1",
        label=EntityLabel.DRUG,
        name="Amoxicillin",
        canonical_name="amoxicillin",
        guideline_name="Acute Rhinosinusitis",
        source_document="ICMR STW - ENT",
        source_page=8,
        source_url="https://www.icmr.gov.in/example.pdf",
    )
    rel = GraphRelationship(
        rel_id="r_1",
        source_id="c_2",
        target_id="d_1",
        rel_type=RelationshipType.TREATED_WITH,
        guideline_name="Acute Rhinosinusitis",
        source_document="ICMR STW - ENT",
        source_page=8,
        source_url="https://www.icmr.gov.in/example.pdf",
    )
    nodes, rels = resolve_and_deduplicate([n1, n2, d1], [rel])
    assert len(nodes) == 2
    assert len(rels) == 1
    assert rels[0].source_id == "c_1"
    valid, errors = validate_graph(nodes, rels)
    assert valid, errors


def test_question_understanding_and_honest_metrics():
    parsed = understand_question("How should Ebola hemorrhagic fever be treated with ZMapp?")
    # Generic words "hemorrhagic" and "fever" must NOT be in specific_terms
    assert "ebola" in parsed.specific_terms
    assert "zmapp" in parsed.specific_terms
    assert "hemorrhagic" not in parsed.specific_terms
    assert "fever" not in parsed.specific_terms

    # Honest primary condition accuracy must reject wrong condition in same specialty
    item = {
        "id": "q02",
        "question": "How is COPD managed?",
        "expected_condition_keywords": ["copd", "chronic obstructive pulmonary"],
        "expected_answer_keywords": ["tiotropium"],
        "expected_refusal": False,
    }
    wrong_page_resp = {
        "refused": False,
        "primary_guideline": "Asthma",
        "matched_guidelines": ["Asthma"],
        "citations": [
            {
                "guideline_name": "Asthma",
                "source_document": "ICMR STW - Pulmonology",
                "page": 9,
                "source_url": "https://www.icmr.gov.in/example.pdf",
                "snippet": "Asthma management",
            }
        ],
        "answer": "Asthma management",
        "grounding_score": 1.0,
    }
    res = evaluate_single(item, wrong_page_resp)
    assert not res.guideline_hit
    assert not res.cited_page_relevant


def test_cross_label_deduplication_and_admin_bio_filtering():
    assert is_filler_or_empty("Mansukh Mandaviya Union Minister of Health & Family Welfare")
    assert is_filler_or_empty("Reeta Rasaily, Scientist G, ICMR, New Delhi")
    assert is_filler_or_empty("Essential Tests")
    assert is_front_matter_page(
        "V Mohan Director, MDRF, Chennai\n"
        "R S Dhaliwal Head, Division of Non Communicable Diseases, ICMR Hqrs., New Delhi\n"
        "Nikhil Tandon Prof. & Head, Department of Endocrinology, AIIMS, New Delhi\n"
        "Concept and Compilation"
    )

    # Same canonical_name across Procedure, RedFlag, and ClinicalRule must merge into highest-priority label (Procedure)
    p_node = GraphNode(
        node_id="proc_hyst",
        label=EntityLabel.PROCEDURE,
        name="Hysterectomy",
        canonical_name="hysterectomy",
        guideline_name="Heavy Menstrual Bleeding",
        source_document="ICMR STW - Obstetrics & Gynaecology",
        source_page=5,
        source_url="https://www.icmr.gov.in/example.pdf",
    )
    rf_node = GraphNode(
        node_id="rf_hyst",
        label=EntityLabel.RED_FLAG,
        name="Hysterectomy",
        canonical_name="hysterectomy",
        guideline_name="Heavy Menstrual Bleeding",
        source_document="ICMR STW - Obstetrics & Gynaecology",
        source_page=5,
        source_url="https://www.icmr.gov.in/example.pdf",
    )
    cr_node = GraphNode(
        node_id="cr_hyst",
        label=EntityLabel.CLINICAL_RULE,
        name="Hysterectomy",
        canonical_name="hysterectomy",
        guideline_name="Uterine Fibroids",
        source_document="ICMR STW - Obstetrics & Gynaecology",
        source_page=7,
        source_url="https://www.icmr.gov.in/example.pdf",
    )
    cond = GraphNode(
        node_id="cond_hmb",
        label=EntityLabel.CONDITION,
        name="Heavy Menstrual Bleeding",
        canonical_name="heavy menstrual bleeding",
        guideline_name="Heavy Menstrual Bleeding",
        source_document="ICMR STW - Obstetrics & Gynaecology",
        source_page=5,
        source_url="https://www.icmr.gov.in/example.pdf",
    )
    rel = GraphRelationship(
        rel_id="r_cr",
        source_id="cond_hmb",
        target_id="cr_hyst",
        rel_type=RelationshipType.REQUIRES_PROCEDURE,
        guideline_name="Heavy Menstrual Bleeding",
        source_document="ICMR STW - Obstetrics & Gynaecology",
        source_page=5,
        source_url="https://www.icmr.gov.in/example.pdf",
    )
    nodes, rels = resolve_and_deduplicate([p_node, rf_node, cr_node, cond], [rel])
    assert len(nodes) == 2
    survivor = next(n for n in nodes if n.canonical_name == "hysterectomy")
    assert survivor.label == EntityLabel.PROCEDURE
    assert rels[0].target_id == "proc_hyst"
    valid, errors = validate_graph(nodes, rels)
    assert valid, errors


def test_versioning_and_immutable_snapshot_protection():
    assert normalize_version_tag("1.1") == "v1.1"
    assert parse_version("v1.1") > parse_version("v1.0")
    assert parse_version(next_kg_version("minor")) > parse_version("v1.0")
    # Existing v1.0 snapshot cannot be overwritten without overwrite=True
    with pytest.raises(FileExistsError):
        export_versioned_snapshot([], [], [], kg_version="v1.0", overwrite=False)


def test_audit_log_recording_and_filtering(tmp_path: Path):
    log_file = tmp_path / "audit.jsonl"
    record_audit_event(
        event_type="qa_query",
        kg_version="v1.1",
        summary="STEMI management -> STEMI (3 citations)",
        status="success",
        latency_ms=42.5,
        details={"question": "STEMI management?"},
        log_path=log_file,
    )
    record_audit_event(
        event_type="qa_query",
        kg_version="v1.1",
        summary="Refused out-of-scope query: Ebola ZMapp",
        status="refused",
        latency_ms=18.2,
        details={"question": "Ebola ZMapp?"},
        log_path=log_file,
    )
    record_audit_event(
        event_type="kg_version_switch",
        kg_version="v1.0",
        summary="Switched active KG from v1.1 to v1.0",
        status="success",
        latency_ms=9100.0,
        log_path=log_file,
    )

    all_logs = read_audit_logs(log_path=log_file)
    assert all_logs["total_all"] == 3
    assert all_logs["counts_by_type"]["qa_query"] == 2
    assert all_logs["counts_by_type"]["refused"] == 1
    assert all_logs["counts_by_type"]["kg_version_switch"] == 1
    assert all_logs["entries"][0]["event_type"] == "kg_version_switch"  # newest first

    refused_only = read_audit_logs(refused_only=True, log_path=log_file)
    assert refused_only["total"] == 1
    assert "Ebola" in refused_only["entries"][0]["summary"]

    searched = read_audit_logs(search="stemi", log_path=log_file)
    assert searched["total"] == 1
    assert searched["entries"][0]["status"] == "success"
