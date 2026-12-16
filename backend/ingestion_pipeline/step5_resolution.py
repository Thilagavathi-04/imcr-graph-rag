from __future__ import annotations

from shared.schemas import GraphNode, GraphRelationship
from shared.text_utils import is_filler_or_empty, make_stable_id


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


def resolve_and_deduplicate(
    raw_nodes: list[GraphNode],
    raw_rels: list[GraphRelationship],
) -> tuple[list[GraphNode], list[GraphRelationship]]:
    """Deduplicate nodes by (label, canonical_name), promote primary workflow provenance, merge aliases, and remap edges."""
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

            # If incoming node comes from the dedicated primary workflow page for this condition,
            # promote its primary provenance and move the older secondary mention to additional_sources
            if _is_better_primary_source(node, existing):
                old_ref = {
                    "guideline_name": existing.guideline_name,
                    "source_document": existing.source_document,
                    "source_page": existing.source_page,
                    "source_url": existing.source_url,
                }
                existing.guideline_name = node.guideline_name
                existing.source_document = node.source_document
                existing.source_page = node.source_page
                existing.source_url = node.source_url
                existing.metadata["is_primary_topic"] = node.metadata.get("is_primary_topic", False)
                if old_ref not in existing.additional_sources and len(existing.additional_sources) < 25:
                    existing.additional_sources.append(old_ref)
            else:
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

            merged_aliases = set(existing.aliases)
            merged_aliases.update(node.aliases)
            existing.aliases = sorted(merged_aliases)[:20]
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
