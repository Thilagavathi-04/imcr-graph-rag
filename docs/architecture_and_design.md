# ICMR Knowledge Graph Q&A — Architecture & Design Note

## 1. System Architecture (Three Decoupled Pipelines)

The system separates **Knowledge Ingestion**, **Q&A Serving**, and **Independent Evaluation** into three standalone pipelines that share only `backend/shared/` (Pydantic schemas, configuration, Neo4j client, and clinical text utilities):

```mermaid
flowchart LR
    subgraph Ingestion ["Ingestion Pipeline (Offline / Versioned)"]
        A1["1. Non-Overlapping ICMR Discovery & SHA-256"] --> A2["2. Hybrid Extraction (PyMuPDF + Vector Flowcharts + pdfplumber + PaddleOCR)"]
        A2 --> A3["3. Front-Matter/Bibliography Stripping & Normalization"]
        A3 --> A4["4. Strict Clinical Entity, Drug/Dose & Flowchart Extraction"]
        A4 --> A5["5. Canonical Resolution & Multi-Source Provenance Merge"]
        A5 --> A6["6. Schema Validation, Snapshot Export & <3s Neo4j Load"]
    end

    A6 --> SNAP["Tracked Snapshot: snapshots/kg_v1.0/"]
    A6 --> NEO[("Dockerized Neo4j 5.26 (:Entity Indexed)")]
    SNAP -.->|"--from-snapshot (<3s)"| NEO

    subgraph Serving ["QA / GraphRAG Pipeline (FastAPI)"]
        B1["1. Question Understanding & Specific Concept Groups"] --> B2["2. Specificity-Ranked Condition/Guideline Cypher Retrieval"]
        B2 --> B3["3. Page-Scoped 1-2 Hop Subgraph Expansion"]
        B3 --> B4["4. Strict Concept-Coverage Refusal & Structured Synthesis"]
        B4 --> B5["5. Bullet-Level Citation Provenance Validation"]
    end

    NEO <--> B2
    B5 --> UI["React Clinical Chatbot UI / REST API"]

    subgraph Eval ["Evaluation Pipeline (Independent)"]
        C1["38-Question Dataset (30 Clinical + 8 Adversarial Out-of-Scope)"] --> C2["HTTP POST /ask"]
        C2 --> C3["Primary Condition, Cited Page Relevance & Refusal Metrics"]
    end

    C2 -.-> Serving
```

## 2. Knowledge Graph Schema

Every node carries a shared `:Entity` base label (`UNIQUE` constraint on `node_id` for $O(1)$ edge joins) alongside its specific clinical label, plus mandatory provenance (`guideline_name`, `source_document`, `source_page`, `source_url`, `kg_version`). `Guideline` nodes represent official ICMR documents/workflows while `Condition` nodes represent distinct clinical diseases/syndromes.

```mermaid
graph LR
    G["Guideline"] -->|COVERS_CONDITION| C["Condition"]
    C -->|HAS_SYMPTOM| S["Symptom"]
    C -->|REQUIRES_INVESTIGATION| I["Investigation"]
    C -->|TREATED_WITH| D["Drug"]
    D -->|HAS_DOSE| DO["Dose"]
    C -->|REQUIRES_PROCEDURE| P["Procedure"]
    C -->|HAS_RED_FLAG| RF["RedFlag"]
    C -->|HAS_REFERRAL_CRITERION| RC["ReferralCriterion"]
    RC -->|REFERRED_TO_CARE_LEVEL| CL["CareLevel"]
    C -->|MANAGED_AT_CARE_LEVEL| CL
    C -->|HAS_RECOMMENDATION| CR1["ClinicalRule"]
    CR1 -->|LEADS_TO| CR2["ClinicalRule (Next Flowchart Box)"]
```

## 3. Technology Choices & Design Rationale

- **Neo4j 5.26 (Dockerized)**: Native property graph supporting fast Cypher multi-hop traversal, uniqueness constraints on `:Entity(node_id)` enabling `< 3s` bulk loading of 14,000+ nodes and relationships, B-tree indexes on `canonical_name`, and Lucene `entity_fulltext` indexing.
- **PyMuPDF + Vector Flowchart Parser + `pdfplumber` + PaddleOCR**:
  - ICMR STWs are vector infographic posters containing multi-column layouts, dosing tables, and color-coded flowchart boxes connected by vector arrows.
  - PyMuPDF sorts multi-column blocks and extracts vector rectangles + connector line segments (`page.get_drawings()`) to build box-to-box `LEADS_TO` edges; `pdfplumber` extracts structured tables; PaddleOCR handles scanned/raster pages.
- **Strict Pre-Graph Hygiene**: Publication dates, front-matter/committee pages, bibliographic citations, broken sentence fragments, and non-drug phrases are filtered *before* node creation so all >14,000 nodes represent genuine clinical knowledge.
- **Page-Scoped Retrieval & Concept-Coverage Refusal**: Instead of expanding across specialty-wide hub nodes, 1–2 hop Cypher expansion is scoped to the top-ranked `Condition`/`Guideline` page(s), and queries whose specific non-generic clinical concepts are missing from ICMR sources (e.g., Ebola/ZMapp, Lecanemab, rabies PEP, cosmetic Ozempic) are deterministically refused rather than answered from single-word overlap.
- **FastAPI + React/Vite**: Decoupled REST API with live Neo4j `/graph/stats`, `/pipelines/status`, `/eval/report`, and a 4-section clinical chatbot UI.
