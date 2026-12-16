from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from shared.audit_log import record_audit_event
from shared.config import settings
from shared.schemas import SourceDocumentMeta
from shared.versioning import next_kg_version, normalize_version_tag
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


def _resolve_target_version(explicit_version: str | None, bump: str, force: bool) -> str:
    if explicit_version:
        return normalize_version_tag(explicit_version)
    default_ver = normalize_version_tag(settings.kg_version)
    default_manifest = settings.snapshots_dir / f"kg_{default_ver}" / "build_manifest.json"
    if default_manifest.exists() and not force:
        return next_kg_version(bump=bump)
    return default_ver


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ICMR KG Ingestion Pipeline")
    parser.add_argument(
        "--from-snapshot",
        action="store_true",
        help="Load a tracked snapshots/kg_<version>/ directly into Neo4j",
    )
    parser.add_argument("--snapshot-dir", type=Path, default=None, help="Custom snapshot directory")
    parser.add_argument("--kg-version", default=None, help="Explicit target KG version (e.g. v1.1)")
    parser.add_argument(
        "--bump",
        choices=["minor", "major", "patch"],
        default="minor",
        help="Auto-bump version if default snapshot already exists (default: minor)",
    )
    parser.add_argument("--force", action="store_true", help="Allow overwriting an existing snapshot version")
    parser.add_argument("--skip-download", action="store_true", help="Use cached PDFs & manifest")
    parser.add_argument("--no-ocr", action="store_true", help="Disable PaddleOCR fallback")
    parser.add_argument("--ocr-all", action="store_true", help="Run PaddleOCR on every page")
    parser.add_argument("--skip-neo4j", action="store_true", help="Export snapshot without loading Neo4j")
    args = parser.parse_args()

    if args.from_snapshot:
        res = load_snapshot_to_neo4j(kg_version=args.kg_version, snapshot_dir=args.snapshot_dir)
        record_audit_event(
            event_type="ingestion_run",
            kg_version=res["kg_version"],
            summary=f"Loaded snapshot {res['kg_version']} into Neo4j ({res['total_nodes']:,} nodes)",
            latency_ms=float(res["elapsed_seconds"]) * 1000.0,
            details={"mode": "from_snapshot", "total_nodes": res["total_nodes"], "total_relationships": res["total_relationships"]},
        )
        return

    t0 = time.perf_counter()
    target_version = _resolve_target_version(args.kg_version, args.bump, args.force)
    print(f"[Ingestion] Target KG version: {target_version}")

    if args.skip_download and (settings.raw_pdfs_dir / "manifest_sources.json").exists():
        metas = [
            SourceDocumentMeta(**x)
            for x in json.loads((settings.raw_pdfs_dir / "manifest_sources.json").read_text(encoding="utf-8"))
        ]
    else:
        metas = run_discovery()

    run_extraction(use_paddle_ocr=not args.no_ocr, ocr_all_pages=args.ocr_all)
    run_normalization()
    raw_nodes, raw_rels = run_entity_extraction(kg_version=target_version)
    nodes, rels = resolve_and_deduplicate(raw_nodes, raw_rels)
    manifest = export_versioned_snapshot(
        nodes,
        rels,
        metas,
        kg_version=target_version,
        overwrite=args.force,
    )

    if not manifest.validation_passed:
        print(f"[Validation] Warnings/Errors: {manifest.validation_errors[:5]}")

    if not args.skip_neo4j:
        load_to_neo4j(nodes, rels, kg_version=target_version)

    record_audit_event(
        event_type="ingestion_run",
        kg_version=target_version,
        summary=f"Ingested {len(metas)} PDFs into {target_version} ({manifest.total_nodes:,} nodes, {manifest.total_relationships:,} edges)",
        status="success" if manifest.validation_passed else "error",
        latency_ms=(time.perf_counter() - t0) * 1000.0,
        details={
            "documents": len(metas),
            "total_nodes": manifest.total_nodes,
            "total_relationships": manifest.total_relationships,
            "validation_passed": manifest.validation_passed,
        },
    )


if __name__ == "__main__":
    main()
