from __future__ import annotations

from shared.schemas import EntityLabel, GraphNode, GraphRelationship
from shared.text_utils import is_filler_or_empty, make_stable_id

# Specificity priority order when the same canonical_name appears under multiple clinical labels
_LABEL_PRIORITY: dict[EntityLabel, int] = {
    EntityLabel.CONDITION: 100,
    EntityLabel.DRUG: 95,
    EntityLabel.DOSE: 90,
    EntityLabel.INVESTIGATION: 85,
    EntityLabel.PROCEDURE: 80,
    EntityLabel.RED_FLAG: 75,
    EntityLabel.REFERRAL_CRITERION: 70,
    EntityLabel.SYMPTOM: 65,
    EntityLabel.CARE_LEVEL: 60,
    EntityLabel.CLINICAL_RULE: 10,
}


def _is_better_primary_source(candidate: GraphNode, existing: GraphNode) -> bool:
    """Prefer dedicated workflow pages where the entity IS the primary topic over secondary mentions."""
    cand_primary = bool(candidate.metadata.get("is_primary_topic"))
    exist_primary = bool(existing.metadata.get("is_primary_topic"))
    if cand_primary and not exist_primary:
        return True
    if exist_primary and not cand_primary:
        return False
    cand_in_title = candidate.canonical_name in candidate.guideline_name.lower()
    exist_in_title = existing.canonical_name in existing.guideline_name.lower()
    if cand_in_title and not exist_in_title:
        return True
    return False


def _merge_provenance(target: GraphNode, donor: GraphNode) -> None:
    if _is_better_primary_source(donor, target):
        old_ref = {
            "guideline_name": target.guideline_name,
            "source_document": target.source_document,
            "source_page": target.source_page,
            "source_url": target.source_url,
        }
        target.guideline_name = donor.guideline_name
        target.source_document = donor.source_document
        target.source_page = donor.source_page
        target.source_url = donor.source_url
        target.metadata["is_primary_topic"] = donor.metadata.get("is_primary_topic", False)
        if old_ref not in target.additional_sources and len(target.additional_sources) < 25:
            target.additional_sources.append(old_ref)
    else:
        src_ref = {
            "guideline_name": donor.guideline_name,
            "source_document": donor.source_document,
            "source_page": donor.source_page,
            "source_url": donor.source_url,
        }
        if (
            src_ref["source_document"] != target.source_document
            or src_ref["source_page"] != target.source_page
        ) and src_ref not in target.additional_sources:
            if len(target.additional_sources) < 25:
                target.additional_sources.append(src_ref)

    merged_aliases = set(target.aliases)
    merged_aliases.update(donor.aliases)
    target.aliases = sorted(merged_aliases)[:20]
    if len(donor.description) > len(target.description):
        target.description = donor.description


def resolve_and_deduplicate(
    raw_nodes: list[GraphNode],
    raw_rels: list[GraphRelationship],
) -> tuple[list[GraphNode], list[GraphRelationship]]:
    """Deduplicate by (label, canonical_name) AND across clinical labels (keeping Guideline separate)."""
    # Pass 1: per-(label, canonical_name) deduplication
    node_map: dict[tuple[str, str], GraphNode] = {}
    id_remap: dict[str, str] = {}

    for node in raw_nodes:
        if is_filler_or_empty(node.name) or is_filler_or_empty(node.canonical_name):
            continue
        key = (node.label.value, node.canonical_name)
        if key not in node_map:
            node_map[key] = node
            id_remap[node.node_id] = node.node_id
        else:
            existing = node_map[key]
            id_remap[node.node_id] = existing.node_id
            _merge_provenance(existing, node)

    # Pass 2: cross-label deduplication for non-Guideline nodes with identical canonical_name
    guideline_nodes: list[GraphNode] = []
    by_canon: dict[str, GraphNode] = {}
    cross_dedup_count = 0

    for node in node_map.values():
        if node.label == EntityLabel.GUIDELINE:
            guideline_nodes.append(node)
            continue
        c = node.canonical_name
        if c not in by_canon:
            by_canon[c] = node
        else:
            cross_dedup_count += 1
            existing = by_canon[c]
            new_prio = _LABEL_PRIORITY.get(node.label, 0)
            old_prio = _LABEL_PRIORITY.get(existing.label, 0)
            if new_prio > old_prio:
                # Promote higher-specificity label as survivor
                _merge_provenance(node, existing)
                id_remap[existing.node_id] = node.node_id
                # Also point any Pass-1 aliases of existing to the promoted survivor
                for orig_id, mapped_id in list(id_remap.items()):
                    if mapped_id == existing.node_id:
                        id_remap[orig_id] = node.node_id
                by_canon[c] = node
            else:
                _merge_provenance(existing, node)
                id_remap[node.node_id] = existing.node_id
                for orig_id, mapped_id in list(id_remap.items()):
                    if mapped_id == node.node_id:
                        id_remap[orig_id] = existing.node_id

    resolved_nodes = guideline_nodes + list(by_canon.values())
    valid_ids = {n.node_id for n in resolved_nodes}

    rel_map: dict[tuple[str, str, str], GraphRelationship] = {}
    for rel in raw_rels:
        src = id_remap.get(rel.source_id, rel.source_id)
        tgt = id_remap.get(rel.target_id, rel.target_id)
        if src not in valid_ids or tgt not in valid_ids or src == tgt:
            continue
        rkey = (src, rel.rel_type.value, tgt)
        if rkey not in rel_map:
            rel.source_id = src
            rel.target_id = tgt
            rel.rel_id = make_stable_id("rel", src, rel.rel_type.value, tgt)
            rel_map[rkey] = rel

    resolved_rels = list(rel_map.values())
    print(
        f"[Resolution] Deduplicated to {len(resolved_nodes)} unique nodes "
        f"(merged {cross_dedup_count} cross-label duplicates), "
        f"{len(resolved_rels)} unique relationships"
    )
    return resolved_nodes, resolved_rels
