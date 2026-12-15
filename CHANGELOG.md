# Changelog

All notable changes to the ICMR Knowledge Graph Q&A System will be documented in this file.
Versioning follows Semantic Versioning (`MAJOR.MINOR.PATCH`).

## [1.1.2] - 2026-12-16
### Changed
- Removed the Source documents table from `frontend/src/sections/GraphSection.jsx` to keep the Knowledge Graph section concise and focused on snapshot stats and node/relationship distributions.

## [1.1.1] - 2026-12-16
### Added
- Tracked `frontend/package.json`, `package-lock.json`, `vite.config.js`, `eslint.config.js`, and `public/` assets in Git for clean-machine frontend setup.

## [1.1.0] - 2026-12-16
### Added
- Redesigned multi-section clinical chatbot UI (`frontend/src/components/`, `frontend/src/sections/`, `frontend/src/api.js`, `frontend/src/icons.jsx`) with sidebar navigation separating four focused sections:
  - **Assistant**: Conversational chatbot interface with structured clinical answer sections, clickable inline citation numbers `[1]`, interactive source cards linking to official ICMR PDF pages (`#page=N`), collapsible graph-path disclosure, and safe refusal alerts.
  - **Knowledge Graph**: Versioned snapshot inspector (`KG v1.0`) displaying node/relationship totals, horizontal type distributions, validation state, and SHA-256 checksummed source PDFs.
  - **Evaluation**: Independent 35-question evaluation dashboard with retrieval, citation, refusal, and false-refusal metrics plus filterable per-question pass/fail table.
  - **Pipelines**: Decoupled pipeline status view for Ingestion, Q&A / GraphRAG, and Evaluation.
- Structured answer schema (`AnswerSection`, `AnswerItem` in `backend/shared/schemas.py`), fragment/legend filtering and clean guideline title formatting (`backend/shared/text_utils.py`), and bullet-level citation provenance validation (`backend/qa_pipeline/step4_answer_generation.py`, `step5_citation_validation.py`).

## [1.0.3] - 2026-12-16
### Changed
- Rebuilt `frontend/src/App.jsx` & `App.css` with a cleaner, focused layout: shows current KG version (`KG v1.0`), node/edge counts, live 3-pipeline status (`Ingestion`, `Q&A Serving`, `Evaluation`), evaluation score cards, formatted answers without raw markdown syntax, concise citations, and traversed graph paths.
- Added `GET /eval/report` and `GET /pipelines/status` endpoints to `backend/qa_pipeline/api.py`.

## [1.0.2] - 2026-12-16
### Changed
- Improved `qa_pipeline` out-of-scope refusal logic using core clinical term coverage ratio (`step3_evidence_assembly.py`) and plural-aware clinical intent matching (`step1_question_understanding.py`).
- Improved `ingestion_pipeline` PDF magic-byte validation (`step1_discovery.py`), graceful `pdfplumber` fallback to PyMuPDF table extraction, and PaddleOCR CPU configuration (`step2_extraction.py`).
- Generated `snapshots/kg_v1.0/` (14,199 nodes, 14,693 relationships, `validation_passed: true`) and loaded into Neo4j.
- Generated independent 35-question evaluation report (`reports/eval_report_v1.0.json` and `.md`): 96.7% guideline retrieval accuracy, 96.7% citation accuracy, 80.0% refusal accuracy, 3.3% false refusal rate.

## [1.0.1] - 2026-12-16
### Added
- `backend/shared/`: Shared Pydantic schemas, configuration, Neo4j client, clinical abbreviation/synonym expansion, and filler/duplicate filtering.
- `backend/ingestion_pipeline/`: Official ICMR STW PDF discovery & SHA-256 checksums, hybrid PDF extraction (PaddleOCR + PyMuPDF multi-column + `pdfplumber` tables), structural normalization, clinical entity/relationship extraction, deduplication, provenance validation, versioned snapshot export (`snapshots/kg_v1.0/`), and Neo4j batch loading.
- `backend/qa_pipeline/`: FastAPI GraphRAG serving pipeline (`/health`, `/ask`, `/graph/stats`, `/guidelines`, `/kg/manifest`) with question understanding, Cypher fulltext + multi-hop retrieval, provenance evidence assembly, grounded answer generation, and citation/refusal validation.
- `backend/evaluation_pipeline/`: Independent 35-question evaluation suite (including 5 out-of-scope questions) calling `POST /ask` over HTTP and generating `reports/eval_report_v1.0.json` and `.md`.
- `frontend/src/App.jsx` & `App.css`: Clinical Q&A web interface displaying answers, verifiable citations, safe refusals, and graph paths.
- `scripts/print_kg_counts.py`, `docs/architecture_and_design.md`, `README.md`, `backend/Dockerfile`, `frontend/Dockerfile`, and `backend/tests/test_pipelines.py`.

## [1.0.0] - 2026-12-16
### Added
- Initial repository structure with three decoupled pipelines.
- `docker-compose.yml` for dockerized Neo4j 5.26, FastAPI backend, and React frontend.
- `.gitignore` and `.env.example` for clean-machine reproducibility.
