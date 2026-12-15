from __future__ import annotations

import re
from typing import Any

from shared.neo4j_client import Neo4jClient
from qa_pipeline.step1_question_understanding import ParsedQuestion


def _lucene_escape(term: str) -> str:
    return re.sub(r'([+\-&|!(){}\[\]^"~*?:\\/])', r"\\\1", term)


def retrieve_from_graph(
    client: Neo4jClient,
    parsed: ParsedQuestion,
    top_k: int = 8,
) -> dict[str, Any]:
    """Retrieve matching nodes and 1-2 hop clinical subgraph from Neo4j."""
    if not parsed.expanded_terms:
        return {"seed_nodes": [], "subgraph_edges": []}

    # Build Lucene OR query from expanded terms
    lucene_parts = []
    for t in parsed.expanded_terms[:12]:
        esc = _lucene_escape(t)
        if " " in t:
            lucene_parts.append(f'"{esc}"^2')
        else:
            lucene_parts.append(f"{esc}*")
    lucene_query = " OR ".join(lucene_parts)

    seed_nodes: list[dict[str, Any]] = []
    subgraph_edges: list[dict[str, Any]] = []

    with client.session() as sess:
        # 1. Fulltext search across all clinical entity labels
        ft_rows = sess.run(
            """
            CALL db.index.fulltext.queryNodes('entity_fulltext', $q)
            YIELD node, score
            RETURN node.node_id AS node_id,
                   labels(node)[0] AS label,
                   node.name AS name,
                   node.canonical_name AS canonical_name,
                   node.description AS description,
                   node.guideline_name AS guideline_name,
                   node.source_document AS source_document,
                   node.source_page AS source_page,
                   node.source_url AS source_url,
                   score
            ORDER BY score DESC
            LIMIT $limit
            """,
            q=lucene_query,
            limit=top_k * 2,
        ).data()
        seed_nodes.extend(ft_rows)

        # 2. Exact / alias boost on Guideline and Condition nodes
        exact_rows = sess.run(
            """
            MATCH (n)
            WHERE (n:Condition OR n:Guideline)
              AND any(term IN $terms WHERE
                n.canonical_name CONTAINS term
                OR toLower(n.guideline_name) CONTAINS term
                OR any(a IN coalesce(n.aliases, []) WHERE a CONTAINS term)
              )
            RETURN n.node_id AS node_id,
                   labels(n)[0] AS label,
                   n.name AS name,
                   n.canonical_name AS canonical_name,
                   n.description AS description,
                   n.guideline_name AS guideline_name,
                   n.source_document AS source_document,
                   n.source_page AS source_page,
                   n.source_url AS source_url,
                   5.0 AS score
            LIMIT $limit
            """,
            terms=parsed.expanded_terms[:10],
            limit=top_k,
        ).data()

        seen_ids = {r["node_id"] for r in seed_nodes}
        for er in exact_rows:
            if er["node_id"] not in seen_ids:
                seed_nodes.append(er)
                seen_ids.add(er["node_id"])
            else:
                for sn in seed_nodes:
                    if sn["node_id"] == er["node_id"]:
                        sn["score"] = max(sn["score"], 5.0)

        seed_nodes.sort(key=lambda x: x["score"], reverse=True)
        top_seed_ids = [r["node_id"] for r in seed_nodes[:top_k]]

        if top_seed_ids:
            # 3. Expand 1-2 hops from seed nodes (focusing on Condition/Guideline context)
            edge_rows = sess.run(
                """
                MATCH (s)-[r]->(t)
                WHERE s.node_id IN $ids OR t.node_id IN $ids
                RETURN s.node_id AS source_id,
                       s.name AS source,
                       labels(s)[0] AS source_label,
                       s.description AS source_desc,
                       type(r) AS relationship,
                       t.node_id AS target_id,
                       t.name AS target,
                       labels(t)[0] AS target_label,
                       t.description AS target_desc,
                       r.guideline_name AS guideline_name,
                       r.source_document AS source_document,
                       r.source_page AS page,
                       r.source_url AS source_url,
                       r.evidence_text AS evidence_text
                LIMIT 80
                """,
                ids=top_seed_ids,
            ).data()
            subgraph_edges.extend(edge_rows)

            # Also fetch Drug -> Dose edges for any Drug targets found
            drug_ids = [e["target_id"] for e in edge_rows if e["target_label"] == "Drug"]
            if drug_ids:
                dose_rows = sess.run(
                    """
                    MATCH (d:Drug)-[r:HAS_DOSE]->(dose:Dose)
                    WHERE d.node_id IN $drug_ids
                    RETURN d.node_id AS source_id,
                           d.name AS source,
                           'Drug' AS source_label,
                           d.description AS source_desc,
                           'HAS_DOSE' AS relationship,
                           dose.node_id AS target_id,
                           dose.name AS target,
                           'Dose' AS target_label,
                           dose.description AS target_desc,
                           r.guideline_name AS guideline_name,
                           r.source_document AS source_document,
                           r.source_page AS page,
                           r.source_url AS source_url,
                           r.evidence_text AS evidence_text
                    LIMIT 30
                    """,
                    drug_ids=drug_ids[:15],
                ).data()
                subgraph_edges.extend(dose_rows)

    return {
        "seed_nodes": seed_nodes[:top_k],
        "subgraph_edges": subgraph_edges,
    }
