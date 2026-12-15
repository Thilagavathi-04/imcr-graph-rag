from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from shared.schemas import Citation, GraphEdgeView
from qa_pipeline.step1_question_understanding import ParsedQuestion


@dataclass
class AssembledEvidence:
    sufficient: bool
    refusal_reason: str = ""
    matched_guidelines: list[str] = field(default_factory=list)
    citations: list[Citation] = field(default_factory=list)
    graph_paths: list[GraphEdgeView] = field(default_factory=list)
    facts_by_category: dict[str, list[str]] = field(default_factory=dict)
    top_score: float = 0.0


def assemble_evidence(
    parsed: ParsedQuestion,
    retrieval: dict[str, Any],
) -> AssembledEvidence:
    seed_nodes = retrieval.get("seed_nodes", [])
    edges = retrieval.get("subgraph_edges", [])

    if not seed_nodes:
        return AssembledEvidence(
            sufficient=False,
            refusal_reason="No matching clinical entities or guidelines were found in the ICMR Knowledge Graph for this question.",
        )

    top_score = float(seed_nodes[0].get("score", 0.0))

    # Check actual lexical/clinical term overlap between question terms and retrieved nodes
    haystack = " ".join(
        f"{n.get('name', '')} {n.get('guideline_name', '')} {n.get('description', '')}".lower()
        for n in seed_nodes[:5]
    )
    matched_terms = [t for t in parsed.expanded_terms if t in haystack]

    if top_score < 0.8 or len(matched_terms) == 0:
        return AssembledEvidence(
            sufficient=False,
            refusal_reason=(
                "The retrieved ICMR Standard Treatment Workflow sources do not contain sufficient "
                "direct evidence to answer this question reliably."
            ),
            top_score=top_score,
        )

    # Deduplicate guidelines, citations, and graph paths
    guidelines_seen: set[str] = set()
    matched_guidelines: list[str] = []
    citations_map: dict[tuple[str, str, int], Citation] = {}
    graph_paths: list[GraphEdgeView] = []
    facts_by_category: dict[str, list[str]] = defaultdict(list)

    for n in seed_nodes:
        gname = n.get("guideline_name", "")
        if gname and gname not in guidelines_seen:
            guidelines_seen.add(gname)
            matched_guidelines.append(gname)
        ckey = (gname, n.get("source_document", ""), int(n.get("source_page", 1)))
        if ckey not in citations_map and gname:
            citations_map[ckey] = Citation(
                guideline_name=gname,
                source_document=n.get("source_document", ""),
                page=int(n.get("source_page", 1)),
                source_url=n.get("source_url", ""),
                snippet=(n.get("description") or n.get("name") or "")[:200],
            )

    seen_edges: set[tuple[str, str, str]] = set()
    for e in edges:
        ekey = (e["source"], e["relationship"], e["target"])
        if ekey in seen_edges:
            continue
        seen_edges.add(ekey)

        gname = e.get("guideline_name", "")
        page = int(e.get("page", 1))
        graph_paths.append(
            GraphEdgeView(
                source=e["source"],
                source_label=e["source_label"],
                relationship=e["relationship"],
                target=e["target"],
                target_label=e["target_label"],
                guideline_name=gname,
                page=page,
            )
        )

        ckey = (gname, e.get("source_document", ""), page)
        if ckey not in citations_map and gname:
            citations_map[ckey] = Citation(
                guideline_name=gname,
                source_document=e.get("source_document", ""),
                page=page,
                source_url=e.get("source_url", ""),
                snippet=(e.get("evidence_text") or e["target"])[:200],
            )

        rel_type = e["relationship"]
        fact_line = f"{e['target']} [{gname}, p. {page}]"
        if fact_line not in facts_by_category[rel_type]:
            facts_by_category[rel_type].append(fact_line)

    return AssembledEvidence(
        sufficient=True,
        matched_guidelines=matched_guidelines[:5],
        citations=list(citations_map.values())[:8],
        graph_paths=graph_paths[:30],
        facts_by_category=dict(facts_by_category),
        top_score=top_score,
    )
