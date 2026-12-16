"""Load a versioned Knowledge Graph snapshot (snapshots/kg_<version>/) into Neo4j in <3 seconds."""
from __future__ import annotations

import argparse
from pathlib import Path

from ingestion_pipeline.step6_validation_and_load import load_snapshot_to_neo4j


def main() -> None:
    parser = argparse.ArgumentParser(description="Load versioned KG snapshot into Neo4j")
    parser.add_argument("--version", default=None, help="KG version (defaults to settings.kg_version)")
    parser.add_argument("--snapshot-dir", type=Path, default=None, help="Explicit snapshot folder path")
    args = parser.parse_args()
    load_snapshot_to_neo4j(kg_version=args.version, snapshot_dir=args.snapshot_dir)


if __name__ == "__main__":
    main()
