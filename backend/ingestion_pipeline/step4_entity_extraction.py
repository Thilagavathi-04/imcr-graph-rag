from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from shared.config import settings
from shared.schemas import (
    EntityLabel,
    GraphNode,
    GraphRelationship,
    RelationshipType,
)
from shared.text_utils import (
    canonicalize_entity_name,
    expand_clinical_terms,
    is_filler_or_empty,
    make_stable_id,
    normalize_whitespace,
)
from ingestion_pipeline.step3_normalization import NormalizedPage

_DOSE_PATTERN = re.compile(
    r"\b(\d+(?:\.\d+)?(?:\s*-\s*\d+(?:\.\d+)?)?\s*(?:mg|g|gm|mcg|µg|ug|ml|l|iu|units?|tablets?|tabs?|caps?|puffs?|drops?)"
    r"(?:/(?:kg|day|dose|hr|h|m2|min))?(?:\s*(?:od|bd|tds|qid|iv|im|po|sc|prn|stat|once daily|twice daily|thrice daily|daily|hourly|for\s+\d+\s*(?:days?|weeks?|months?)))*)\b",
    re.I,
)

_PAREN_ABBR_RE = re.compile(r"([A-Za-z][A-Za-z0-9\s\-]{3,60})\s*\(([A-Z]{2,10}(?:-[A-Z]{1,4})?)\)")

_CARE_LEVEL_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("Primary Care (PHC / Sub-centre)", re.compile(r"\b(primary\s*(?:health\s*)?care|phc|sub[\s-]?cent(?:re|er)|hwc)\b", re.I)),
    ("Secondary Care (CHC / District Hospital)", re.compile(r"\b(secondary\s*care|chc|community\s*health\s*cent(?:re|er)|district\s*hospital|dh)\b", re.I)),
    ("Tertiary Care (Medical College / Specialist)", re.compile(r"\b(tertiary\s*care|medical\s*college|apex\s*cent(?:re|er)|specialist\s*cent(?:re|er)|icu|nicu|picu)\b", re.I)),
]


def _extract_aliases(text: str) -> list[str]:
    aliases = set(expand_clinical_terms(text))
    for full, abbr in _PAREN_ABBR_RE.findall(text):
        aliases.add(canonicalize_entity_name(full))
        aliases.add(abbr.lower())
    norm = canonicalize_entity_name(text)
    aliases.discard(norm)
    return sorted(a for a in aliases if len(a) >= 2)[:15]


def _split_clauses(item: str) -> list[str]:
    """Split dense clinical lines into atomic clauses without creating tiny fragments."""
    parts = re.split(r";|\.(?=\s+[A-Z])", item)
    out = []
    for p in parts:
        np = normalize_whitespace(p.strip(" .;:-"))
        if not is_filler_or_empty(np) and len(np) >= 4:
            out.append(np)
    return out


def _make_node(
    label: EntityLabel,
    name: str,
    page: NormalizedPage,
    description: str = "",
    extra_aliases: list[str] | None = None,
) -> GraphNode | None:
    clean_name = normalize_whitespace(name)
    if is_filler_or_empty(clean_name):
        return None
    # Cap overly long node names cleanly while keeping full text in description
    display_name = clean_name[:140] if len(clean_name) > 140 else clean_name
    canon = canonicalize_entity_name(display_name)
    if is_filler_or_empty(canon):
        return None

    aliases = _extract_aliases(clean_name)
    if extra_aliases:
        for a in extra_aliases:
            ca = canonicalize_entity_name(a)
            if ca and ca != canon and ca not in aliases:
                aliases.append(ca)

    node_id = make_stable_id(label.value.lower(), canon)
    return GraphNode(
        node_id=node_id,
        label=label,
        name=display_name,
        canonical_name=canon,
        description=normalize_whitespace(description or clean_name)[:500],
        aliases=aliases,
        guideline_name=page.guideline_name,
        source_document=page.title,
        source_page=page.page_number,
        source_url=page.source_url,
        extraction_method=page.extraction_method,
        kg_version=settings.kg_version,
    )


def _make_rel(
    source: GraphNode,
    target: GraphNode,
    rel_type: RelationshipType,
    page: NormalizedPage,
    evidence: str = "",
) -> GraphRelationship:
    rel_id = make_stable_id("rel", source.node_id, rel_type.value, target.node_id)
    return GraphRelationship(
        rel_id=rel_id,
        source_id=source.node_id,
        target_id=target.node_id,
        rel_type=rel_type,
        guideline_name=page.guideline_name,
        source_document=page.title,
        source_page=page.page_number,
        source_url=page.source_url,
        evidence_text=normalize_whitespace(evidence)[:300],
        kg_version=settings.kg_version,
    )


def extract_from_page(page: NormalizedPage) -> tuple[list[GraphNode], list[GraphRelationship]]:
    nodes: list[GraphNode] = []
    rels: list[GraphRelationship] = []

    # 1. Guideline node & primary Condition node for this page
    g_node = _make_node(
        EntityLabel.GUIDELINE,
        page.guideline_name,
        page,
        description=f"{page.title} — {page.guideline_name}",
    )
    c_node = _make_node(
        EntityLabel.CONDITION,
        page.guideline_name,
        page,
        description=f"Clinical condition covered by {page.guideline_name} ({page.title})",
    )
    if not g_node or not c_node:
        return nodes, rels

    nodes.extend([g_node, c_node])
    rels.append(_make_rel(g_node, c_node, RelationshipType.COVERS_CONDITION, page, page.guideline_name))

    # 2. Care levels mentioned anywhere on the page
    for level_name, pat in _CARE_LEVEL_RULES:
        if pat.search(page.clean_text):
            cl_node = _make_node(EntityLabel.CARE_LEVEL, level_name, page)
            if cl_node:
                nodes.append(cl_node)
                rels.append(_make_rel(c_node, cl_node, RelationshipType.MANAGED_AT_CARE_LEVEL, page, level_name))

    # 3. Section-based extraction
    sec_map: dict[str, tuple[EntityLabel, RelationshipType]] = {
        "symptoms": (EntityLabel.SYMPTOM, RelationshipType.HAS_SYMPTOM),
        "investigations": (EntityLabel.INVESTIGATION, RelationshipType.REQUIRES_INVESTIGATION),
        "procedures": (EntityLabel.PROCEDURE, RelationshipType.REQUIRES_PROCEDURE),
        "red_flags": (EntityLabel.RED_FLAG, RelationshipType.HAS_RED_FLAG),
        "referral_criteria": (EntityLabel.REFERRAL_CRITERION, RelationshipType.HAS_REFERRAL_CRITERION),
        "recommendations": (EntityLabel.CLINICAL_RULE, RelationshipType.HAS_RECOMMENDATION),
    }

    for sec_key, (lbl, rtype) in sec_map.items():
        for raw_item in page.sections.get(sec_key, []):
            for clause in _split_clauses(raw_item):
                ent = _make_node(lbl, clause, page, description=raw_item)
                if ent:
                    nodes.append(ent)
                    rels.append(_make_rel(c_node, ent, rtype, page, raw_item))

    # 4. Drugs & Doses from 'drugs' and 'general' sections
    drug_lines = page.sections.get("drugs", []) + page.sections.get("general", [])
    for raw_item in drug_lines:
        for clause in _split_clauses(raw_item):
            dose_matches = _DOSE_PATTERN.findall(clause)
            if dose_matches:
                # Extract drug name portion before the dose
                drug_part = _DOSE_PATTERN.split(clause)[0].strip(" :,-(")
                if not is_filler_or_empty(drug_part) and len(drug_part) >= 3:
                    d_node = _make_node(EntityLabel.DRUG, drug_part, page, description=clause)
                    if d_node:
                        nodes.append(d_node)
                        rels.append(_make_rel(c_node, d_node, RelationshipType.TREATED_WITH, page, clause))
                        for dm in dose_matches[:3]:
                            dose_node = _make_node(EntityLabel.DOSE, f"{d_node.name}: {dm}", page, description=clause)
                            if dose_node:
                                nodes.append(dose_node)
                                rels.append(_make_rel(d_node, dose_node, RelationshipType.HAS_DOSE, page, clause))
            elif raw_item in page.sections.get("drugs", []):
                # Clinical management / drug recommendation
                ent = _make_node(EntityLabel.CLINICAL_RULE, clause, page, description=raw_item)
                if ent:
                    nodes.append(ent)
                    rels.append(_make_rel(c_node, ent, RelationshipType.HAS_RECOMMENDATION, page, raw_item))

    # 5. Structured Table Rows
    for row in page.table_rows:
        pairs = row.get("pairs", {})
        cells = row.get("cells", [])
        summary_text = "; ".join(f"{k}: {v}" for k, v in pairs.items()) if pairs else " | ".join(cells)
        if is_filler_or_empty(summary_text):
            continue

        # Check if table row has drug/dose info
        dose_matches = _DOSE_PATTERN.findall(summary_text)
        if dose_matches and cells:
            drug_candidate = cells[0]
            d_node = _make_node(EntityLabel.DRUG, drug_candidate, page, description=summary_text)
            if d_node:
                nodes.append(d_node)
                rels.append(_make_rel(c_node, d_node, RelationshipType.TREATED_WITH, page, summary_text))
                for dm in dose_matches[:2]:
                    dose_node = _make_node(EntityLabel.DOSE, f"{d_node.name}: {dm}", page, description=summary_text)
                    if dose_node:
                        nodes.append(dose_node)
                        rels.append(_make_rel(d_node, dose_node, RelationshipType.HAS_DOSE, page, summary_text))
        else:
            rule_node = _make_node(EntityLabel.CLINICAL_RULE, summary_text, page, description=summary_text)
            if rule_node:
                nodes.append(rule_node)
                rels.append(_make_rel(c_node, rule_node, RelationshipType.HAS_RECOMMENDATION, page, summary_text))

    return nodes, rels


def run_entity_extraction(normalized_path: Path | None = None) -> tuple[list[GraphNode], list[GraphRelationship]]:
    norm_file = normalized_path or (settings.extracted_dir / "all_normalized.jsonl")
    all_nodes: list[GraphNode] = []
    all_rels: list[GraphRelationship] = []

    with norm_file.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            page = NormalizedPage(**json.loads(line))
            n_list, r_list = extract_from_page(page)
            all_nodes.extend(n_list)
            all_rels.extend(r_list)

    print(f"[EntityExtraction] Raw extracted: {len(all_nodes)} nodes, {len(all_rels)} relationships")
    return all_nodes, all_rels
