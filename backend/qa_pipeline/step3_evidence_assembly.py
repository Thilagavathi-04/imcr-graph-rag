from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from shared.schemas import Citation, GraphEdgeView
from qa_pipeline.step1_question_understanding import GENERIC_MODIFIERS, ParsedQuestion


@dataclass
class AssembledEvidence:
    sufficient: bool
    refusal_reason: str = ""
    matched_guidelines: list[str] = field(default_factory=list)
    citations: list[Citation] = field(default_factory=list)
    graph_paths: list[GraphEdgeView] = field(default_factory=list)
    facts_by_category: dict[str, list[str]] = field(default_factory=dict)
    structured_facts: dict[str, list[dict]] = field(default_factory=dict)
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

    # Core subject terms (excluding generic clinical modifiers like "disease", "acute", "protocol")
    core_terms = [
        t for t in parsed.expanded_terms
        if t not in GENERIC_MODIFIERS and len(t) >= 2
    ]
    if not core_terms:
        core_terms = parsed.expanded_terms

    # Check lexical/clinical term overlap against top retrieved Guideline / Condition / seed nodes
    top_haystack = " ".join(
        f"{n.get('name', '')} {n.get('guideline_name', '')} {n.get('description', '')}".lower()
        for n in seed_nodes[:5]
    )
    matched_core = [t for t in core_terms if t in top_haystack]

    # Also check if any key_term (excluding generic modifiers) is a specific named entity
    # that has zero presence in top_haystack when score is weak
    core_key_terms = [t for t in parsed.key_terms if t not in GENERIC_MODIFIERS]

    if top_score < 1.2 or len(matched_core) == 0:
        return AssembledEvidence(
            sufficient=False,
            refusal_reason=(
                "The retrieved ICMR Standard Treatment Workflow sources do not contain sufficient "
                "direct evidence to answer this question reliably."
            ),
            top_score=top_score,
        )

    # Check core key-term coverage ratio (prevents 1-word accidental matches on out-of-scope queries)
    core_key_hits = sum(
        1 for kt in core_key_terms
        if kt in top_haystack or any(exp in top_haystack for exp in parsed.expanded_terms if exp != kt and kt in parsed.key_terms)
    )
    # Direct per-key-term match including its abbreviation/synonym expansions
    from shared.text_utils import CLINICAL_ABBREVIATIONS
    matched_key_count = 0
    for kt in core_key_terms:
        candidates = [kt] + CLINICAL_ABBREVIATIONS.get(kt, [])
        if any(c in top_haystack for c in candidates):
            matched_key_count += 1

    coverage_ratio = (matched_key_count / len(core_key_terms)) if core_key_terms else 1.0
    if coverage_ratio < 0.45:
        return AssembledEvidence(
            sufficient=False,
            refusal_reason=(
                "The retrieved ICMR Standard Treatment Workflow sources do not cover all core "
                "clinical concepts in this question."
            ),
            top_score=top_score,
        )

    # Deduplicate guidelines, citations, and graph paths
    guidelines_seen: set[str] = set()
    matched_guidelines: list[str] = []
    citations_map: dict[tuple[str, str, int], Citation] = {}
    graph_paths: list[GraphEdgeView] = []
    facts_by_category: dict[str, list[str]] = defaultdict(list)
    structured_facts: dict[str, list[dict]] = defaultdict(list)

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
            structured_facts[rel_type].append(
                {
                    "text": e["target"],
                    "citation_key": ckey,
                }
            )

    return AssembledEvidence(
        sufficient=True,
        matched_guidelines=matched_guidelines[:5],
        citations=list(citations_map.values()),
        graph_paths=graph_paths[:30],
        facts_by_category=dict(facts_by_category),
        structured_facts=dict(structured_facts),
        top_score=top_score,
    )
