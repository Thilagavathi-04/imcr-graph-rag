from __future__ import annotations

import json
import time
from pathlib import Path

from shared.config import settings
from shared.neo4j_client import Neo4jClient
from shared.schemas import EntityLabel, GraphNode, GraphRelationship
from shared.versioning import normalize_version_tag, set_active_kg_version


def load_to_neo4j(
    nodes: list[GraphNode],
    rels: list[GraphRelationship],
    clear_existing: bool = True,
    batch_size: int = 5000,
    kg_version: str | None = None,
) -> dict:
    t0 = time.perf_counter()
    client = Neo4jClient()
    client.verify_connectivity()
    client.setup_schema()

    with client.session() as sess:
        if clear_existing:
            while True:
                deleted = sess.run(
                    "MATCH (n) WITH n LIMIT 10000 DETACH DELETE n RETURN count(*) AS c"
                ).single()["c"]
                if deleted == 0:
                    break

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

    elapsed = round(time.perf_counter() - t0, 2)
    counts = client.get_counts_by_type()
    client.close()

    ver = normalize_version_tag(kg_version or (nodes[0].kg_version if nodes else settings.kg_version))
    if (settings.snapshots_dir / f"kg_{ver}" / "build_manifest.json").exists():
        set_active_kg_version(ver)

    print(
        f"[Neo4j] Loaded KG {ver}: {counts['total_nodes']} nodes, "
        f"{counts['total_relationships']} relationships in {elapsed:.2f}s"
    )
    return {"kg_version": ver, "elapsed_seconds": elapsed, **counts}


def load_snapshot_to_neo4j(
    kg_version: str | None = None,
    snapshot_dir: Path | None = None,
    clear_existing: bool = True,
) -> dict:
    ver = normalize_version_tag(kg_version or settings.kg_version)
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
    return load_to_neo4j(nodes, rels, clear_existing=clear_existing, kg_version=ver)
