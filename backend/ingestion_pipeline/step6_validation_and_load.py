from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import datetime, timezone

from shared.config import settings
from shared.schemas import (
    BuildManifest,
    EntityLabel,
    GraphNode,
    GraphRelationship,
    SourceDocumentMeta,
)
from shared.snapshot_loader import load_snapshot_to_neo4j, load_to_neo4j
from shared.text_utils import is_display_fragment, is_filler_or_empty
from shared.versioning import normalize_version_tag

__all__ = [
    "validate_graph",
    "export_versioned_snapshot",
    "load_to_neo4j",
    "load_snapshot_to_neo4j",
]


def validate_graph(
    nodes: list[GraphNode],
    rels: list[GraphRelationship],
) -> tuple[bool, list[str]]:
    """Validate schema, provenance, uniqueness (within & across clinical labels), and non-filler quality."""
    errors: list[str] = []
    seen_ids: set[str] = set()
    seen_keys: set[tuple[str, str]] = set()
    seen_clinical_canon: set[str] = set()

    for n in nodes:
        if n.node_id in seen_ids:
            errors.append(f"Duplicate node_id: {n.node_id}")
        seen_ids.add(n.node_id)

        k = (n.label.value, n.canonical_name)
        if k in seen_keys:
            errors.append(f"Duplicate canonical entity: {k}")
        seen_keys.add(k)

        if n.label != EntityLabel.GUIDELINE:
            if n.canonical_name in seen_clinical_canon:
                errors.append(f"Cross-label duplicate canonical_name: {n.canonical_name} ({n.label.value})")
            seen_clinical_canon.add(n.canonical_name)

        if is_filler_or_empty(n.name):
            errors.append(f"Filler/empty node name: {n.node_id} ({n.name})")
        if n.label not in (EntityLabel.DOSE, EntityLabel.DRUG) and is_display_fragment(n.name):
            errors.append(f"Fragment node name: {n.node_id} ({n.name})")
        if not n.source_document or n.source_page < 1 or not n.source_url:
            errors.append(f"Missing provenance on node: {n.node_id}")

    for r in rels:
        if r.source_id not in seen_ids or r.target_id not in seen_ids:
            errors.append(f"Dangling relationship {r.rel_id}: {r.source_id} -> {r.target_id}")
        if not r.source_document or r.source_page < 1 or not r.source_url:
            errors.append(f"Missing provenance on relationship: {r.rel_id}")

    return len(errors) == 0, errors[:50]


def export_versioned_snapshot(
    nodes: list[GraphNode],
    rels: list[GraphRelationship],
    source_docs: list[SourceDocumentMeta],
    kg_version: str | None = None,
    overwrite: bool = False,
) -> BuildManifest:
    ver = normalize_version_tag(kg_version or settings.kg_version)
    snap_dir = settings.snapshots_dir / f"kg_{ver}"
    manifest_path = snap_dir / "build_manifest.json"
    if manifest_path.exists() and not overwrite:
        raise FileExistsError(
            f"Snapshot {ver} already exists at {snap_dir}. Use a new --kg-version/--bump or pass --force."
        )
    snap_dir.mkdir(parents=True, exist_ok=True)

    valid, errors = validate_graph(nodes, rels)

    nodes_path = snap_dir / "nodes.jsonl"
    rels_path = snap_dir / "relationships.jsonl"
    sources_path = snap_dir / "source_references.json"

    h = hashlib.sha256()
    with nodes_path.open("w", encoding="utf-8") as nf:
        for n in nodes:
            line = n.model_dump_json() + "\n"
            nf.write(line)
            h.update(line.encode("utf-8"))

    with rels_path.open("w", encoding="utf-8") as rf:
        for r in rels:
            line = r.model_dump_json() + "\n"
            rf.write(line)
            h.update(line.encode("utf-8"))

    sources_path.write_text(
        json.dumps([s.model_dump() for s in source_docs], indent=2),
        encoding="utf-8",
    )

    node_counts = dict(Counter(n.label.value for n in nodes))
    rel_counts = dict(Counter(r.rel_type.value for r in rels))

    manifest = BuildManifest(
        kg_version=ver,
        created_at=datetime.now(timezone.utc).isoformat(),
        source_documents=source_docs,
        total_nodes=len(nodes),
        total_relationships=len(rels),
        node_counts_by_label=node_counts,
        relationship_counts_by_type=rel_counts,
        snapshot_checksum=h.hexdigest(),
        validation_passed=valid,
        validation_errors=errors,
    )
    manifest_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
    print(
        f"[Snapshot] Exported KG {ver} -> {snap_dir} "
        f"(valid={valid}, nodes={len(nodes)}, rels={len(rels)})"
    )
    return manifest
