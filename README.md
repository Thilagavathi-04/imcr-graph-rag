# ICMR Clinical Knowledge Graph Q&A System

A modular, versioned Knowledge Graph & GraphRAG Q&A system built exclusively over **official ICMR Standard Treatment Workflows (STWs) and Clinical Treatment Guidelines**.

## Demo

<video controls preload="metadata" width="720">
  <source src="docs/icmr_graph_qa_demo.mp4" type="video/mp4">
  <a href="docs/icmr_graph_qa_demo.mp4">Watch the demo video</a>
</video>

## Architecture (Three Independent Concerns)

1. **`backend/ingestion_pipeline/`** — Non-overlapping official ICMR PDF discovery & SHA-256 deduplication, hybrid PDF extraction (PyMuPDF multi-column layout + vector coordinate box-to-box flowchart `LEADS_TO` extraction + `pdfplumber` tables + PaddleOCR for raster/scanned pages), front-matter/date/bibliography stripping, strict clinical entity/drug/dose extraction, entity resolution, provenance validation, versioned snapshot export (`snapshots/kg_v1.0/`), and `< 3s` `:Entity`-indexed Neo4j loading.
2. **`backend/qa_pipeline/`** — FastAPI GraphRAG serving pipeline: question understanding with clinical abbreviation & British/American spelling expansion, specificity-ranked Condition/Guideline Cypher retrieval, page-scoped 1–2 hop subgraph expansion, strict concept-coverage out-of-scope refusal, structured inline-cited answer synthesis, and bullet-level citation validation.
3. **`backend/evaluation_pipeline/`** — Independent 38-question evaluation suite (30 answerable clinical questions + 8 adversarial out-of-scope questions) calling `POST /ask` over HTTP and scoring **Primary Guideline Condition Accuracy**, **Cited Page Relevance**, **Out-of-Scope Refusal Accuracy**, and **False Refusal Rate** (`reports/eval_report_v1.0.json` & `.md`).

They share only `backend/shared/` (Pydantic schemas, config, Neo4j client, clinical text utilities) and never depend on each other's execution.

## Clean-Machine Setup

### Prerequisites
- Docker & Docker Compose
- Python 3.12 with [`uv`](https://docs.astral.sh/uv/)
- Node.js 20+

### 1. Start Dockerized Neo4j
```bash
cp .env.example .env
docker compose up -d neo4j
```

### 2. Install Editable Backend Package
```bash
uv venv backend/.venv --python 3.12
uv pip install --python backend/.venv/bin/python -e "backend/[dev]"
```

### 3. Load Versioned KG Snapshot into Neo4j (< 3 seconds) — OR Rebuild from PDFs
```bash
# Fast path (<3s): load tracked snapshots/kg_v1.0/ directly into Neo4j
uv run --no-sync --project backend python scripts/load_snapshot.py
# Equivalent flag on ingestion CLI:
# uv run --no-sync --project backend python -m ingestion_pipeline.run_ingestion --from-snapshot

# Full rebuild from official ICMR PDFs (downloads, extracts, validates, snapshots, and loads):
uv run --no-sync --project backend python -m ingestion_pipeline.run_ingestion
```

### 4. Print Knowledge Graph Node & Relationship Counts by Type
```bash
uv run --no-sync --project backend python scripts/print_kg_counts.py
```

### 5. Start Q&A API (FastAPI) & Web UI (React)
```bash
# Terminal 1: FastAPI Server
uv run --no-sync --project backend uvicorn qa_pipeline.api:app --host 0.0.0.0 --port 8000

# Terminal 2: React Web UI
cd frontend && npm install && npm run dev
```
Open `http://localhost:5173`.

### 6. Run Independent Evaluation & Unit Tests
```bash
uv run --no-sync --project backend python -m evaluation_pipeline.run_evaluation --base-url http://localhost:8000
uv run --no-sync --project backend pytest backend/tests/test_pipelines.py -v
```

## Documentation & Demo
- [Architecture & Graph Schema](docs/architecture_and_design.md)
- [Demo Video (<= 3 min, voiceover-paced)](docs/icmr_graph_qa_demo.mp4)
- **Audit Logs**: Append-only JSONL provenance trail (`GET /audit/logs`, `GET /audit/logs/export`, and the **Audit Logs** UI section)
- [Changelog](CHANGELOG.md)
