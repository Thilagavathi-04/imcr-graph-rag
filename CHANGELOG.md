# Changelog

All notable changes to the ICMR Knowledge Graph Q&A System will be documented in this file.
Versioning follows Semantic Versioning (`MAJOR.MINOR.PATCH`).

## [1.0.0] - 2026-12-16
### Added
- Initial repository structure with three decoupled pipelines:
  - Pipeline A: Knowledge Ingestion (`backend/pipeline_a_ingestion`)
  - Pipeline B: Q&A / GraphRAG Serving (`backend/pipeline_b_serving`)
  - Pipeline C: Independent Evaluation (`backend/pipeline_c_evaluation`)
- `docker-compose.yml` for dockerized Neo4j 5.26, FastAPI backend, and React frontend.
- `.gitignore` and `.env.example` for clean-machine reproducibility.
