from __future__ import annotations

import re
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
    structured_facts: dict[str, list[dict]] = field(default_factory=dict)
    top_score: float = 0.0


def _word_in_blob(term: str, blob: str) -> bool:
    if not term or not blob:
        return False
    return bool(re.search(rf"\b{re.escape(term)}\b", blob))


def assemble_evidence(
    parsed: ParsedQuestion,
    retrieval: dict[str, Any],
) -> AssembledEvidence:
    seed_nodes = retrieval.get("seed_nodes", [])
    edges = retrieval.get("subgraph_edges", [])

    if not seed_nodes or not parsed.concept_groups:
        return AssembledEvidence(
            sufficient=False,
            refusal_reason=(
                "No matching clinical condition, medication, or guideline was found in the "
                "official ICMR Knowledge Graph for this question."
            ),
        )

    top_score = float(seed_nodes[0].get("score", 0.0))

    # Build strict scope evidence blob ONLY from top-ranked seed nodes & their page-scoped edges
    scope_blob = " ".join(
        [
            f"{n.get('name', '')} {n.get('canonical_name', '')} {n.get('guideline_name', '')} "
            f"{' '.join(n.get('aliases') or [])} {n.get('description', '')}"
            for n in seed_nodes[:3]
        ]
        + [
            f"{e.get('source', '')} {e.get('target', '')} {e.get('guideline_name', '')}"
            for e in edges[:60]
        ]
    ).lower()

    # Check how many distinct specific clinical concepts in the question are genuinely covered
    matched_groups = 0
    unmatched_concepts: list[str] = []
    for group in parsed.concept_groups:
        if any(_word_in_blob(cand.lower(), scope_blob) for cand in group):
            matched_groups += 1
        else:
            unmatched_concepts.append(group[0])

    coverage_ratio = matched_groups / len(parsed.concept_groups)

    # Strict refusal gating:
    # - Must have strong specificity score (>= 5.0)
    # - Must cover >= 65% of specific clinical concepts (so 1-of-2 or 1-of-3 accidental word overlaps
    #   like "ivermectin" in "veterinary ivermectin for cattle" or "radiation" in "NASA radiation sickness"
    #   or "encephalitis" in "Japanese encephalitis traveller vaccine" are deterministically refused!)
    # Also verify that at least one specific concept matches the top Guideline/Condition title or aliases
    # (prevents tangential differential-diagnosis mentions like "history of dog bite/rabies" on an AES page
    # from answering an out-of-scope rabies PEP vaccine question!)
    title_blob = " ".join(
        f"{n.get('guideline_name', '')} {n.get('canonical_name', '')} {' '.join(n.get('aliases') or [])}"
        for n in seed_nodes[:4]
        if n.get("label") in ("Condition", "Guideline")
    ).lower()
    if not title_blob:
        title_blob = " ".join(f"{n.get('guideline_name', '')}" for n in seed_nodes[:2]).lower()

    title_concept_hits = sum(
        1 for group in parsed.concept_groups
        if any(_word_in_blob(cand.lower(), title_blob) for cand in group)
    )

    if top_score < 5.0 or matched_groups == 0 or coverage_ratio < 0.65 or title_concept_hits == 0:
        missing_str = ", ".join(unmatched_concepts[:3])
        reason = (
            f"The official ICMR guidelines in this knowledge graph do not cover: {missing_str}."
            if missing_str
            else "The retrieved ICMR sources do not contain direct clinical evidence for this query."
        )
        return AssembledEvidence(
            sufficient=False,
            refusal_reason=reason,
            top_score=top_score,
        )

    # Assemble deduplicated guidelines, page-scoped citations, and graph paths
    guidelines_seen: set[str] = set()
    matched_guidelines: list[str] = []
    citations_map: dict[tuple[str, str, int], Citation] = {}
    graph_paths: list[GraphEdgeView] = []
    facts_by_category: dict[str, list[str]] = defaultdict(list)
    structured_facts: dict[str, list[dict]] = defaultdict(list)

    top_scopes = {(sc["doc"], int(sc["page"])) for sc in retrieval.get("top_scopes", [])}

    for n in seed_nodes:
        skey = (n.get("source_document", ""), int(n.get("source_page", 1)))
        if top_scopes and skey not in top_scopes:
            continue
        gname = n.get("guideline_name", "")
        if gname and gname not in guidelines_seen:
            guidelines_seen.add(gname)
            matched_guidelines.append(gname)
        ckey = (gname, skey[0], skey[1])
        if ckey not in citations_map and gname:
            citations_map[ckey] = Citation(
                guideline_name=gname,
                source_document=skey[0],
                page=skey[1],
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
        doc_name = e.get("source_document", "")
        page = int(e.get("page", 1))
        if gname and gname not in guidelines_seen:
            guidelines_seen.add(gname)
            matched_guidelines.append(gname)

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

        ckey = (gname, doc_name, page)
        if ckey not in citations_map and gname:
            citations_map[ckey] = Citation(
                guideline_name=gname,
                source_document=doc_name,
                page=page,
                source_url=e.get("source_url", ""),
                snippet=(e.get("evidence_text") or e["target"])[:200],
            )

        rel_type = e["relationship"]
        display_fact = (
            f"{e['source']} → {e['target']}"
            if rel_type == "LEADS_TO"
            else e["target"]
        )
        fact_line = f"{display_fact} [{gname}, p. {page}]"
        if fact_line not in facts_by_category[rel_type]:
            facts_by_category[rel_type].append(fact_line)
            structured_facts[rel_type].append(
                {
                    "text": display_fact,
                    "citation_key": ckey,
                }
            )

    return AssembledEvidence(
        sufficient=True,
        matched_guidelines=matched_guidelines[:5],
        citations=list(citations_map.values()),
        graph_paths=graph_paths[:35],
        facts_by_category=dict(facts_by_category),
        structured_facts=dict(structured_facts),
        top_score=top_score,
    )
