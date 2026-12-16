from __future__ import annotations

import hashlib
import json
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from shared.config import settings
from shared.neo4j_client import Neo4jClient
from shared.schemas import (
    BuildManifest,
    EntityLabel,
    GraphNode,
    GraphRelationship,
    SourceDocumentMeta,
)
from shared.text_utils import is_display_fragment, is_filler_or_empty


def validate_graph(
    nodes: list[GraphNode],
    rels: list[GraphRelationship],
) -> tuple[bool, list[str]]:
    """Validate schema, provenance, uniqueness, and non-filler/non-fragment quality."""
    errors: list[str] = []
    seen_ids: set[str] = set()
    seen_keys: set[tuple[str, str]] = set()

    for n in nodes:
        if n.node_id in seen_ids:
            errors.append(f"Duplicate node_id: {n.node_id}")
        seen_ids.add(n.node_id)

        k = (n.label.value, n.canonical_name)
        if k in seen_keys:
            errors.append(f"Duplicate canonical entity: {k}")
        seen_keys.add(k)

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
) -> BuildManifest:
    ver = kg_version or settings.kg_version
    snap_dir = settings.snapshots_dir / f"kg_{ver}"
    snap_dir.mkdir(parents=True, exist_ok=True)

    valid, errors = validate_graph(nodes, rels)

    nodes_path = snap_dir / "nodes.jsonl"
    rels_path = snap_dir / "relationships.jsonl"
    sources_path = snap_dir / "source_references.json"
    manifest_path = snap_dir / "build_manifest.json"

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


def load_to_neo4j(
    nodes: list[GraphNode],
    rels: list[GraphRelationship],
    clear_existing: bool = True,
    batch_size: int = 5000,
) -> dict:
    t0 = time.perf_counter()
    client = Neo4jClient()
    client.verify_connectivity()
    client.setup_schema()

    with client.session() as sess:
        if clear_existing:
            # Batch-delete to keep transaction memory tiny
            while True:
                deleted = sess.run(
                    "MATCH (n) WITH n LIMIT 10000 DETACH DELETE n RETURN count(*) AS c"
                ).single()["c"]
                if deleted == 0:
                    break

        # Group nodes by label; every node also gets shared :Entity label for O(1) index joins
        by_label: dict[EntityLabel, list[dict]] = {}
        for n in nodes:
            props = {
                "node_id": n.node_id,
                "name": n.name,
                "canonical_name": n.canonical_name,
                "description": n.description,
                "aliases": n.aliases,
                "aliases_text": " | ".join(n.aliases),
                "guideline_name": n.guideline_name,
                "source_document": n.source_document,
                "source_page": n.source_page,
                "source_url": n.source_url,
                "additional_sources_json": json.dumps(n.additional_sources),
                "extraction_method": n.extraction_method,
                "kg_version": n.kg_version,
            }
            by_label.setdefault(n.label, []).append(props)

        for label, rows in by_label.items():
            for i in range(0, len(rows), batch_size):
                batch = rows[i : i + batch_size]
                if clear_existing:
                    sess.run(
                        f"UNWIND $batch AS row "
                        f"CREATE (n:Entity:`{label.value}`) "
                        f"SET n = row",
                        batch=batch,
                    )
                else:
                    sess.run(
                        f"UNWIND $batch AS row "
                        f"MERGE (n:Entity:`{label.value}` {{node_id: row.node_id}}) "
                        f"SET n += row",
                        batch=batch,
                    )

        # Group relationships by rel_type; join on indexed :Entity(node_id)
        by_type: dict[str, list[dict]] = {}
        for r in rels:
            by_type.setdefault(r.rel_type.value, []).append(
                {
                    "rel_id": r.rel_id,
                    "source_id": r.source_id,
                    "target_id": r.target_id,
                    "guideline_name": r.guideline_name,
                    "source_document": r.source_document,
                    "source_page": r.source_page,
                    "source_url": r.source_url,
                    "evidence_text": r.evidence_text,
                    "kg_version": r.kg_version,
                }
            )

        for rtype, rows in by_type.items():
            for i in range(0, len(rows), batch_size):
                batch = rows[i : i + batch_size]
                if clear_existing:
                    sess.run(
                        f"UNWIND $batch AS row "
                        f"MATCH (a:Entity {{node_id: row.source_id}}) "
                        f"MATCH (b:Entity {{node_id: row.target_id}}) "
                        f"CREATE (a)-[r:`{rtype}`]->(b) "
                        f"SET r = row",
                        batch=batch,
                    )
                else:
                    sess.run(
                        f"UNWIND $batch AS row "
                        f"MATCH (a:Entity {{node_id: row.source_id}}) "
                        f"MATCH (b:Entity {{node_id: row.target_id}}) "
                        f"MERGE (a)-[r:`{rtype}` {{rel_id: row.rel_id}}]->(b) "
                        f"SET r += row",
                        batch=batch,
                    )

    elapsed = time.perf_counter() - t0
    counts = client.get_counts_by_type()
    client.close()
    print(
        f"[Neo4j] Loaded {counts['total_nodes']} nodes, "
        f"{counts['total_relationships']} relationships in {elapsed:.2f}s"
    )
    return counts


def load_snapshot_to_neo4j(
    kg_version: str | None = None,
    snapshot_dir: Path | None = None,
    clear_existing: bool = True,
) -> dict:
    ver = kg_version or settings.kg_version
    snap_dir = snapshot_dir or (settings.snapshots_dir / f"kg_{ver}")
    nodes_file = snap_dir / "nodes.jsonl"
    rels_file = snap_dir / "relationships.jsonl"
    if not nodes_file.exists() or not rels_file.exists():
        raise FileNotFoundError(f"Snapshot files missing in {snap_dir}")

    nodes = [
        GraphNode(**json.loads(line))
        for line in nodes_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    rels = [
        GraphRelationship(**json.loads(line))
        for line in rels_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return load_to_neo4j(nodes, rels, clear_existing=clear_existing)
