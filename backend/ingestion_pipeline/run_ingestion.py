from __future__ import annotations

import argparse
import json
from pathlib import Path

from shared.config import settings
from shared.schemas import SourceDocumentMeta
from ingestion_pipeline.step1_discovery import run_discovery
from ingestion_pipeline.step2_extraction import run_extraction
from ingestion_pipeline.step3_normalization import run_normalization
from ingestion_pipeline.step4_entity_extraction import run_entity_extraction
from ingestion_pipeline.step5_resolution import resolve_and_deduplicate
from ingestion_pipeline.step6_validation_and_load import (
    export_versioned_snapshot,
    load_snapshot_to_neo4j,
    load_to_neo4j,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ICMR KG Ingestion Pipeline")
    parser.add_argument(
        "--from-snapshot",
        action="store_true",
        help="Load tracked snapshots/kg_<version>/ directly into Neo4j (<3s)",
    )
    parser.add_argument("--snapshot-dir", type=Path, default=None, help="Custom snapshot directory")
    parser.add_argument("--skip-download", action="store_true", help="Use cached PDFs & manifest")
    parser.add_argument("--no-ocr", action="store_true", help="Disable PaddleOCR fallback")
    parser.add_argument("--ocr-all", action="store_true", help="Run PaddleOCR on every page")
    parser.add_argument("--skip-neo4j", action="store_true", help="Export snapshot without loading Neo4j")
    args = parser.parse_args()

    if args.from_snapshot:
        load_snapshot_to_neo4j(snapshot_dir=args.snapshot_dir)
        return

    if args.skip_download and (settings.raw_pdfs_dir / "manifest_sources.json").exists():
        metas = [
            SourceDocumentMeta(**x)
            for x in json.loads((settings.raw_pdfs_dir / "manifest_sources.json").read_text(encoding="utf-8"))
        ]
    else:
        metas = run_discovery()

    run_extraction(use_paddle_ocr=not args.no_ocr, ocr_all_pages=args.ocr_all)
    run_normalization()
    raw_nodes, raw_rels = run_entity_extraction()
    nodes, rels = resolve_and_deduplicate(raw_nodes, raw_rels)
    manifest = export_versioned_snapshot(nodes, rels, metas)

    if not manifest.validation_passed:
        print(f"[Validation] Warnings/Errors: {manifest.validation_errors[:5]}")

    if not args.skip_neo4j:
        load_to_neo4j(nodes, rels)


if __name__ == "__main__":
    main()
