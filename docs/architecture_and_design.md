# ICMR Knowledge Graph Q&A — Architecture & Design Note

## 1. System Architecture (Three Decoupled Pipelines)

The system separates **Knowledge Ingestion**, **Q&A Serving**, and **Independent Evaluation** into three standalone pipelines that share only `backend/shared/` (Pydantic schemas, configuration, Neo4j client, and clinical text utilities):

```mermaid
flowchart LR
    subgraph Ingestion ["Ingestion Pipeline (Offline / Versioned)"]
        A1["1. Official ICMR Discovery & SHA-256"] --> A2["2. Hybrid PDF Extraction (PaddleOCR + PyMuPDF + pdfplumber)"]
        A2 --> A3["3. Cleaning & Structural Normalization"]
        A3 --> A4["4. Entity & Relationship Extraction"]
        A4 --> A5["5. Entity Resolution & Deduplication"]
        A5 --> A6["6. Schema/Provenance Validation & Neo4j Load"]
    end

    A6 --> SNAP["Versioned Snapshot: snapshots/kg_v1.0/"]
    A6 --> NEO[("Dockerized Neo4j 5.26")]

    subgraph Serving ["QA / GraphRAG Pipeline (FastAPI)"]
        B1["1. Question Understanding & Synonym Expansion"] --> B2["2. Cypher Fulltext + Multi-Hop Retrieval"]
        B2 --> B3["3. Evidence Assembly with Provenance"]
        B3 --> B4["4. Grounded Answer Generation"]
        B4 --> B5["5. Citation & Grounding Validation"]
    end

    NEO <--> B2
    B5 --> UI["React Web UI / REST API"]

    subgraph Eval ["Evaluation Pipeline (Independent)"]
        C1["35-Question Dataset (incl. 5+ Out-of-Scope)"] --> C2["HTTP POST /ask"]
        C2 --> C3["Retrieval, Citation & Refusal Metrics"]
    end

    C2 -.-> Serving
```

## 2. Knowledge Graph Schema

Every node and relationship carries mandatory provenance (`guideline_name`, `source_document`, `source_page`, `source_url`, `kg_version`), and filler/empty/duplicate entities are filtered prior to loading.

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
    C -->|MANAGED_AT_CARE_LEVEL| CL["CareLevel"]
    C -->|HAS_RECOMMENDATION| CR["ClinicalRule"]
```

## 3. Technology Choices & Rationale

- **Neo4j 5.26 (Dockerized)**: Native property graph with Cypher multi-hop traversal, uniqueness constraints on `node_id`, B-tree indexes on `canonical_name`, and Lucene-backed `entity_fulltext` indexes for synonym/abbreviation retrieval.
- **PaddleOCR + PyMuPDF + pdfplumber**: ICMR Standard Treatment Workflows (STWs) use multi-column layouts, dense dosing tables, and clinical flowcharts/algorithms. PyMuPDF handles multi-column block sorting, pdfplumber extracts structured tables, and PaddleOCR captures text from flowchart boxes and image-heavy pages.
- **FastAPI + Pydantic v2**: Strongly typed request/response contracts (`AskResponse` with `citations`, `graph_paths`, `refused`, and `grounding_score`), automatic OpenAPI docs, and clean separation from ingestion.
- **React + Vite**: Lightweight clinical Q&A interface displaying the grounded answer, verifiable citations (guideline name, page, official ICMR link), safe refusal state, and the exact graph edges traversed.
