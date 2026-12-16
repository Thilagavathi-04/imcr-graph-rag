from __future__ import annotations

import re
from typing import Any

from shared.neo4j_client import Neo4jClient
from shared.text_utils import CLINICAL_ABBREVIATIONS
from qa_pipeline.step1_question_understanding import GENERIC_MODIFIERS, ParsedQuestion


def _lucene_escape(term: str) -> str:
    return re.sub(r'([+\-&|!(){}\[\]^"~*?:\\/])', r"\\\1", term)


def _word_match(term: str, text: str) -> bool:
    if not term or not text:
        return False
    return bool(re.search(rf"\b{re.escape(term)}\b", text))


def _score_candidate_node(node: dict[str, Any], parsed: ParsedQuestion) -> float:
    """Rank Condition/Guideline/Entity candidates by specific clinical entity overlap (excluding generic modifiers)."""
    canon = (node.get("canonical_name") or "").lower()
    stripped_canon = re.sub(
        r"^(?:icmr\s+(?:stw|consensus\s+guideline|guideline)\s*[-:]\s*|image\s+guided\s+management\s+of\s*|surgical\s+management\s+of\s*)+",
        "",
        canon,
    ).strip()
    gname = (node.get("guideline_name") or "").lower()
    desc = (node.get("description") or "").lower()
    aliases = [a.lower() for a in (node.get("aliases") or [])]
    aliases_blob = " | ".join(aliases)
    label = node.get("label", "")

    primary_text = f"{canon} | {stripped_canon} | {gname} | {aliases_blob}"
    full_text = f"{primary_text} | {desc}"

    score = 0.0

    # 1. Exact or phrase match on specific clinical phrases & abbreviation expansions
    phrase_targets = list(parsed.specific_phrases)
    for st in parsed.specific_terms:
        phrase_targets.extend(CLINICAL_ABBREVIATIONS.get(st, []))

    for ph in dict.fromkeys(phrase_targets):
        if len(ph) < 4:
            continue
        if canon == ph or stripped_canon == ph or gname == ph or ph in aliases:
            score += 14.0
        elif _word_match(ph, stripped_canon) or _word_match(ph, gname) or _word_match(ph, aliases_blob):
            score += 9.0
        elif _word_match(ph, desc):
            score += 3.5

    # 2. Per-concept-group match (only specific non-generic concepts count!)
    matched_groups = 0
    guideline_topic_matches = 0
    for group in parsed.concept_groups:
        if any(_word_match(cand, primary_text) for cand in group):
            score += 6.0
            matched_groups += 1
            if any(_word_match(cand, gname) for cand in group):
                guideline_topic_matches += 1
        elif any(_word_match(cand, full_text) for cand in group):
            score += 2.5
            matched_groups += 1

    # Bonus when the page's own guideline_name directly matches the queried concept(s)
    score += guideline_topic_matches * 4.5

    # 3. Prefer Condition & specific Guideline nodes over deep leaf rules or broad specialty hubs
    if label == "Condition":
        score += 2.5
    elif label == "Guideline":
        # Penalize broad specialty-only titles when a specific topic exists
        stripped = re.sub(r"^icmr\s+(stw|guideline|consensus\s+guideline)\s*[-:]\s*", "", canon).strip()
        if stripped in GENERIC_MODIFIERS:
            score -= 2.0
        else:
            score += 2.0

    # 4. Blend small capped tie-breaker from Lucene fulltext score ONLY if at least 1 specific concept matched
    ft_raw = float(node.get("ft_score", 0.0))
    if matched_groups > 0 or score >= 8.0:
        score += min(2.5, ft_raw * 0.25)

    return round(score, 3)


def retrieve_from_graph(
    client: Neo4jClient,
    parsed: ParsedQuestion,
    top_k: int = 8,
) -> dict[str, Any]:
    """Rank specific Condition/Guideline matches and expand 1-2 hops strictly within top page scopes."""
    # Build search terms strictly from specific phrases, specific terms, and their expansions
    search_terms: list[str] = []
    for ph in parsed.specific_phrases:
        if ph not in search_terms:
            search_terms.append(ph)
    for group in parsed.concept_groups:
        for t in group:
            if t not in GENERIC_MODIFIERS and t not in search_terms:
                search_terms.append(t)

    if not search_terms:
        return {"seed_nodes": [], "subgraph_edges": [], "top_scopes": []}

    lucene_parts = []
    for t in search_terms[:14]:
        esc = _lucene_escape(t)
        if " " in t:
            lucene_parts.append(f'"{esc}"^3')
        else:
            lucene_parts.append(f"{esc}^2")
    lucene_query = " OR ".join(lucene_parts)

    candidates_by_id: dict[str, dict[str, Any]] = {}

    with client.session() as sess:
        # 1. Fulltext index search over all entities using ONLY specific terms/phrases
        ft_rows = sess.run(
            """
            CALL db.index.fulltext.queryNodes('entity_fulltext', $q)
            YIELD node, score
            RETURN node.node_id AS node_id,
                   [l IN labels(node) WHERE l <> 'Entity'][0] AS label,
                   node.name AS name,
                   node.canonical_name AS canonical_name,
                   node.aliases AS aliases,
                   node.description AS description,
                   node.guideline_name AS guideline_name,
                   node.source_document AS source_document,
                   node.source_page AS source_page,
                   node.source_url AS source_url,
                   score AS ft_score
            ORDER BY score DESC
            LIMIT 40
            """,
            q=lucene_query,
        ).data()
        for r in ft_rows:
            candidates_by_id[r["node_id"]] = r

        # 2. Fetch ALL Condition & Guideline nodes matching any specific term/phrase (no unranked LIMIT 8!)
        cg_rows = sess.run(
            """
            MATCH (n)
            WHERE (n:Condition OR n:Guideline)
              AND any(term IN $terms WHERE
                n.canonical_name CONTAINS term
                OR toLower(n.guideline_name) CONTAINS term
                OR any(a IN coalesce(n.aliases, []) WHERE a CONTAINS term)
              )
            RETURN n.node_id AS node_id,
                   [l IN labels(n) WHERE l <> 'Entity'][0] AS label,
                   n.name AS name,
                   n.canonical_name AS canonical_name,
                   n.aliases AS aliases,
                   n.description AS description,
                   n.guideline_name AS guideline_name,
                   n.source_document AS source_document,
                   n.source_page AS source_page,
                   n.source_url AS source_url,
                   0.0 AS ft_score
            LIMIT 100
            """,
            terms=search_terms[:14],
        ).data()
        for r in cg_rows:
            if r["node_id"] in candidates_by_id:
                r["ft_score"] = candidates_by_id[r["node_id"]]["ft_score"]
            candidates_by_id[r["node_id"]] = r

        # 3. Rank all candidates by clinical specificity overlap
        scored_candidates: list[dict[str, Any]] = []
        for cand in candidates_by_id.values():
            s = _score_candidate_node(cand, parsed)
            if s > 0:
                cand["score"] = s
                scored_candidates.append(cand)

        scored_candidates.sort(
            key=lambda x: (
                x["score"],
                1 if x["label"] in ("Condition", "Guideline") else 0,
                float(x.get("ft_score", 0.0)),
            ),
            reverse=True,
        )

        seed_nodes = scored_candidates[:top_k]
        if not seed_nodes:
            return {"seed_nodes": [], "subgraph_edges": [], "top_scopes": []}

        # 4. Identify top-ranked specific (source_document, source_page) scopes
        #    so 1-2 hop expansion stays strictly within the matched guideline page(s)
        best_score = seed_nodes[0]["score"]
        top_scopes: list[dict[str, Any]] = []
        seen_scopes: set[tuple[str, int]] = set()
        for sn in seed_nodes:
            if sn["score"] < best_score * 0.65 and len(top_scopes) >= 1:
                break
            skey = (sn["source_document"], int(sn["source_page"]))
            if skey not in seen_scopes:
                seen_scopes.add(skey)
                top_scopes.append({"doc": skey[0], "page": skey[1], "guideline": sn["guideline_name"]})
            if len(top_scopes) >= 2:
                break

        # 5. Page-scoped 1st-hop expansion from Condition/Guideline nodes on the selected page(s)
        subgraph_edges: list[dict[str, Any]] = []
        edge_rows = sess.run(
            """
            UNWIND $scopes AS sc
            MATCH (s)-[r]->(t)
            WHERE (s:Condition OR s:Guideline)
              AND r.source_document = sc.doc
              AND r.source_page = sc.page
            RETURN s.node_id AS source_id,
                   s.name AS source,
                   [l IN labels(s) WHERE l <> 'Entity'][0] AS source_label,
                   type(r) AS relationship,
                   t.node_id AS target_id,
                   t.name AS target,
                   [l IN labels(t) WHERE l <> 'Entity'][0] AS target_label,
                   r.guideline_name AS guideline_name,
                   r.source_document AS source_document,
                   r.source_page AS page,
                   r.source_url AS source_url,
                   r.evidence_text AS evidence_text
            LIMIT 90
            """,
            scopes=top_scopes,
        ).data()
        subgraph_edges.extend(edge_rows)

        # 6. Page-scoped 2nd-hop expansion: Drug -> HAS_DOSE -> Dose AND ClinicalRule -> LEADS_TO -> ClinicalRule
        second_hop_rows = sess.run(
            """
            UNWIND $scopes AS sc
            MATCH (a)-[r:HAS_DOSE|LEADS_TO|REFERRED_TO_CARE_LEVEL]->(b)
            WHERE r.source_document = sc.doc
              AND r.source_page = sc.page
            RETURN a.node_id AS source_id,
                   a.name AS source,
                   [l IN labels(a) WHERE l <> 'Entity'][0] AS source_label,
                   type(r) AS relationship,
                   b.node_id AS target_id,
                   b.name AS target,
                   [l IN labels(b) WHERE l <> 'Entity'][0] AS target_label,
                   r.guideline_name AS guideline_name,
                   r.source_document AS source_document,
                   r.source_page AS page,
                   r.source_url AS source_url,
                   r.evidence_text AS evidence_text
            LIMIT 45
            """,
            scopes=top_scopes,
        ).data()
        subgraph_edges.extend(second_hop_rows)

    return {
        "seed_nodes": seed_nodes,
        "subgraph_edges": subgraph_edges,
        "top_scopes": top_scopes,
    }
