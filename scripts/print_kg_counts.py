"""Print Knowledge Graph node and relationship counts by type from Neo4j."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from shared.neo4j_client import Neo4jClient


def main() -> None:
    client = Neo4jClient()
    client.verify_connectivity()
    counts = client.get_counts_by_type()
    client.close()

    print("=" * 56)
    print(f"Total Nodes         : {counts['total_nodes']:,}")
    print(f"Total Relationships : {counts['total_relationships']:,}")
    print("=" * 56)
    print("\nNodes by Label:")
    for label, cnt in counts["nodes_by_label"].items():
        print(f"  {label:<24} {cnt:>8,}")
    print("\nRelationships by Type:")
    for rtype, cnt in counts["relationships_by_type"].items():
        print(f"  {rtype:<24} {cnt:>8,}")
    print("=" * 56)


if __name__ == "__main__":
    main()
