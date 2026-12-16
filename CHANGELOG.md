# Changelog

All notable changes to the ICMR Knowledge Graph Q&A System will be documented in this file.
Versioning follows Semantic Versioning (`MAJOR.MINOR.PATCH`).

## [1.4.0] - 2026-12-16
### Added
- Shared append-only JSONL audit logger (`backend/shared/audit_log.py`) recording `qa_query` (including safe `refused` status, latency, citations, and grounding score), `kg_version_switch`, `ingestion_run`, and `evaluation_run` events.
- Audit log endpoints `GET /audit/logs` (with `event_type`, `refused_only`, and `search` filters) and `GET /audit/logs/export` (`application/x-ndjson`) in `backend/qa_pipeline/api.py`, plus audit hooks in `ingestion_pipeline/run_ingestion.py` and `evaluation_pipeline/run_evaluation.py`.
- **Audit Logs** sidebar section (`frontend/src/sections/AuditLogsSection.jsx`, `Sidebar.jsx`, `icons.jsx`, `api.js`, `App.jsx`, `App.css`) with KPI cards, filter pills, text search, refresh, and JSONL export.
- Unit test `test_audit_log_recording_and_filtering` in `backend/tests/test_pipelines.py` (8/8 passing).

### Changed
- Updated `scripts/record_demo.py` and re-recorded `docs/icmr_graph_qa_demo.mp4` with slow, voiceover-friendly pacing (~2m45s, `<= 3 min`) covering Q&A, safe refusal, live `v1.0`/`v1.1` version rollback, evaluation metrics, pipelines, and audit logs.

## [1.3.0] - 2026-12-16
### Added
- Shared KG version registry (`backend/shared/versioning.py`) tracking `snapshots/active_version.json`, semantic auto-bumping (`v1.0` -> `v1.1`), and snapshot/evaluation metadata listing.
- Shared Neo4j snapshot loader (`backend/shared/snapshot_loader.py`) used by both ingestion and serving without coupling them.
- `GET /kg/versions` and `POST /kg/switch` API endpoints (`backend/qa_pipeline/api.py`) for instant snapshot switching and rollback.
- Immutable snapshot protection (`--kg-version`, `--bump`, `--force`) in `backend/ingestion_pipeline/run_ingestion.py` and `step6_validation_and_load.py`.
- Version-aware evaluation (`backend/evaluation_pipeline/run_evaluation.py` auto-detects `/health` `kg_version` and writes `reports/eval_report_<version>.*`).
- **Graph Versions & Rollback** comparison and one-click version switcher UI in `frontend/src/sections/GraphSection.jsx` and `App.jsx`.

### Changed
- Eliminated 1,037 cross-label duplicates in `backend/ingestion_pipeline/step5_resolution.py` via specificity-ranked canonical deduplication (`Condition > Drug > Dose > Investigation > Procedure > RedFlag > ReferralCriterion > Symptom > CareLevel > ClinicalRule`).
- Added ministerial/author/committee/affiliation & TOC page filtering in `backend/shared/text_utils.py`, stripping 326+ admin bio noise nodes.
- Built and evaluated `snapshots/kg_v1.1/` (**20,567 unique nodes**, **25,257 relationships**, `0` cross-label duplicates, `0` admin bio noise) alongside preserved `snapshots/kg_v1.0/` (`22,171` nodes).

## [1.2.0] - 2026-12-16
### Added
- `[build-system]` and `[tool.setuptools.packages.find]` in `backend/pyproject.toml` so `shared`, `ingestion_pipeline`, `qa_pipeline`, and `evaluation_pipeline` install cleanly without `PYTHONPATH` overrides.
- Shared `:Entity(node_id)` uniqueness constraint (`backend/shared/neo4j_client.py`), `--from-snapshot` CLI flag (`backend/ingestion_pipeline/run_ingestion.py`), and `scripts/load_snapshot.py` for fast bulk loading of tracked `snapshots/kg_v1.0/nodes.jsonl` and `relationships.jsonl`.
- Vector-coordinate box-to-box flowchart `LEADS_TO` edge extraction (`3,417` edges) in `backend/ingestion_pipeline/step2_extraction.py` and `step4_entity_extraction.py`, plus `REFERRED_TO_CARE_LEVEL` edges.
- `scripts/record_demo.py` and live browser walkthrough video `docs/icmr_graph_qa_demo.mp4` (`<= 2 minutes`).

### Changed
- Deduplicated overlapping compendium vs single-topic PDFs in `backend/ingestion_pipeline/step1_discovery.py` and expanded the official ICMR corpus to 41 non-overlapping PDFs (681 normalized clinical pages), yielding **22,171 unique clinical nodes** and **26,246 relationships** (`validation_passed: true`).
- Eliminated 1:1 `Guideline`/`Condition` duplication and applied strict pre-graph filtering for front-matter pages, publication dates, garbled font encodings, bibliographic citations, sentence fragments, and non-drug phrases before node creation (`backend/shared/text_utils.py`, `step3_normalization.py`, `step4_entity_extraction.py`, `step5_resolution.py`).
- Replaced unranked substring boost with clinical specificity ranking and page-scoped 1–2 hop subgraph expansion (`backend/qa_pipeline/step2_graph_retrieval.py`), plus strict concept-coverage & title-concept out-of-scope refusal (`step3_evidence_assembly.py`).
- Upgraded `backend/evaluation_pipeline/metrics.py` and `dataset.json` (38 questions: 30 clinical + 8 adversarial out-of-scope) to score strict primary guideline condition accuracy (`93.3%`), cited page relevance (`93.3%`), and out-of-scope refusal accuracy (`100.0%`, 8/8).
- Installed `libgl1`, `libglib2.0-0`, and `libgomp1` in `backend/Dockerfile`, and wired `frontend/src/sections/GraphSection.jsx` to live Neo4j `/graph/stats`.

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
