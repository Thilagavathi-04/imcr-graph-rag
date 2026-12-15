# ICMR Clinical Knowledge Graph Q&A System

A modular, versioned Knowledge Graph & GraphRAG Q&A system built over **official ICMR Standard Treatment Workflows (STWs)**.

## Architecture (Three Independent Concerns)

1. **`backend/ingestion_pipeline/`** — Official PDF discovery & SHA-256 checksums, hybrid PDF extraction (PaddleOCR + PyMuPDF multi-column + pdfplumber tables), structural normalization, clinical entity/relationship extraction, deduplication, provenance validation, versioned snapshot export (`snapshots/kg_v1.0/`), and Neo4j loading.
2. **`backend/qa_pipeline/`** — FastAPI GraphRAG serving pipeline: question understanding & clinical abbreviation expansion, Cypher fulltext + multi-hop subgraph retrieval, provenance evidence assembly, grounded answer generation, and citation/grounding validation.
3. **`backend/evaluation_pipeline/`** — Independent evaluation suite (35 clinical questions including 5+ out-of-scope questions) calling `POST /ask` over HTTP and generating `reports/eval_report_v1.0.json` & `.md`.

They share only `backend/shared/` (schemas, config, Neo4j client, text utilities) and never depend on each other's execution.

## Clean-Machine Setup

### Prerequisites
- Docker & Docker Compose
- Python 3.12+ with [`uv`](https://docs.astral.sh/uv/)
- Node.js 20+

### 1. Start Neo4j
```bash
cp .env.example .env
docker compose up -d neo4j
```

### 2. Install Backend Dependencies
```bash
uv venv backend/.venv --python 3.12
uv pip install --python backend/.venv/bin/python -e backend/
```

### 3. Run Ingestion Pipeline (builds `snapshots/kg_v1.0/` and loads Neo4j)
```bash
PYTHONPATH=backend uv run --no-sync --project backend python -m ingestion_pipeline.run_ingestion
```

### 4. Print Knowledge Graph Counts by Type
```bash
PYTHONPATH=backend uv run --no-sync --project backend python scripts/print_kg_counts.py
```

### 5. Start Q&A API (FastAPI) & Web UI (React)
```bash
# Terminal 1: FastAPI
PYTHONPATH=backend uv run --no-sync --project backend uvicorn qa_pipeline.api:app --host 0.0.0.0 --port 8000

# Terminal 2: React Frontend
cd frontend && npm install && npm run dev
```
Open `http://localhost:5173`.

### 6. Run Independent Evaluation
```bash
PYTHONPATH=backend uv run --no-sync --project backend python -m evaluation_pipeline.run_evaluation --base-url http://localhost:8000
```

## Documentation
- [Architecture & Graph Schema](docs/architecture_and_design.md)
- [Changelog](CHANGELOG.md)
