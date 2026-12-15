from __future__ import annotations

from shared.schemas import GraphNode, GraphRelationship
from shared.text_utils import is_filler_or_empty, make_stable_id


def resolve_and_deduplicate(
    raw_nodes: list[GraphNode],
    raw_rels: list[GraphRelationship],
) -> tuple[list[GraphNode], list[GraphRelationship]]:
    """Deduplicate nodes by (label, canonical_name), merge aliases and provenance, and remap edges."""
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
            # Merge aliases
            merged_aliases = set(existing.aliases)
            merged_aliases.update(node.aliases)
            existing.aliases = sorted(merged_aliases)[:20]
            # Record additional provenance if from another page/document
            src_ref = {
                "guideline_name": node.guideline_name,
                "source_document": node.source_document,
                "source_page": node.source_page,
                "source_url": node.source_url,
            }
            if (
                src_ref["source_document"] != existing.source_document
                or src_ref["source_page"] != existing.source_page
            ) and src_ref not in existing.additional_sources:
                if len(existing.additional_sources) < 25:
                    existing.additional_sources.append(src_ref)
            # Keep richer description
            if len(node.description) > len(existing.description):
                existing.description = node.description

    resolved_nodes = list(node_map.values())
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
        f"[Resolution] Deduplicated to {len(resolved_nodes)} unique nodes, "
        f"{len(resolved_rels)} unique relationships"
    )
    return resolved_nodes, resolved_rels
