# Changelog

All notable changes to the ICMR Knowledge Graph Q&A System will be documented in this file.
Versioning follows Semantic Versioning (`MAJOR.MINOR.PATCH`).

## [1.0.1] - 2026-12-16
### Added
- `backend/shared/`: Pydantic schemas, config, Neo4j client with fulltext & uniqueness constraints, and clinical abbreviation/filler utilities.
- `backend/ingestion_pipeline/`: Official ICMR STW PDF discovery & SHA-256 checksums, hybrid PDF extraction (PaddleOCR + PyMuPDF multi-column + `pdfplumber` tables), structural normalization, clinical entity/relationship extraction, deduplication, provenance validation, versioned snapshot export (`snapshots/kg_v1.0/`), and Neo4j batch loading.
- `backend/qa_pipeline/`: FastAPI GraphRAG serving pipeline (`/health`, `/ask`, `/graph/stats`, `/guidelines`, `/kg/manifest`) with question understanding, Cypher retrieval, provenance assembly, grounded answer generation, and citation/refusal validation.
- `backend/evaluation_pipeline/`: Independent 35-question evaluation suite (including 5 out-of-scope refusal questions) and report generator.
- `frontend/`: React + Vite clinical Q&A UI displaying answers, citations, safe refusals, and graph paths.
- `scripts/print_kg_counts.py`, `docs/architecture_and_design.md`, `README.md`, `backend/Dockerfile`, `frontend/Dockerfile`, and `backend/tests/test_pipelines.py`.

### Fixed
- Handled non-PDF responses gracefully in PDF discovery/extraction and plural clinical intent patterns in question understanding.

## [1.0.0] - 2026-12-16
### Added
- Initial repository structure, `docker-compose.yml`, `.gitignore`, `.env.example`, and `CHANGELOG.md`.
