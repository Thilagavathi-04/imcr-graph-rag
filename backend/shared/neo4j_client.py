from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

from neo4j import Driver, GraphDatabase, Session

from shared.config import settings
from shared.schemas import EntityLabel


class Neo4jClient:
    """Thin Neo4j wrapper shared across pipelines."""

    def __init__(
        self,
        uri: str | None = None,
        user: str | None = None,
        password: str | None = None,
    ) -> None:
        self._uri = uri or settings.neo4j_uri
        self._user = user or settings.neo4j_user
        self._password = password or settings.neo4j_password
        self._driver: Driver | None = None

    @property
    def driver(self) -> Driver:
        if self._driver is None:
            self._driver = GraphDatabase.driver(
                self._uri,
                auth=(self._user, self._password),
            )
        return self._driver

    def close(self) -> None:
        if self._driver is not None:
            self._driver.close()
            self._driver = None

    @contextmanager
    def session(self) -> Iterator[Session]:
        with self.driver.session() as sess:
            yield sess

    def verify_connectivity(self) -> bool:
        self.driver.verify_connectivity()
        return True

    def setup_schema(self) -> None:
        """Create shared :Entity uniqueness constraint, per-label indexes, and fulltext index."""
        with self.session() as sess:
            existing_constraints = {
                r["name"] for r in sess.run("SHOW CONSTRAINTS YIELD name").data()
            }
            existing_indexes = {
                r["name"] for r in sess.run("SHOW INDEXES YIELD name").data()
            }
            if "entity_node_id" in existing_constraints and "entity_fulltext" in existing_indexes:
                return

            sess.run(
                "CREATE CONSTRAINT entity_node_id IF NOT EXISTS "
                "FOR (n:Entity) REQUIRE n.node_id IS UNIQUE"
            )
            for label in EntityLabel:
                sess.run(
                    f"CREATE CONSTRAINT IF NOT EXISTS FOR (n:`{label.value}`) REQUIRE n.node_id IS UNIQUE"
                )
                sess.run(
                    f"CREATE INDEX IF NOT EXISTS FOR (n:`{label.value}`) ON (n.canonical_name)"
                )
                sess.run(
                    f"CREATE INDEX IF NOT EXISTS FOR (n:`{label.value}`) ON (n.guideline_name)"
                )

            labels_union = "|".join(f"`{lbl.value}`" for lbl in EntityLabel)
            sess.run(
                f"CREATE FULLTEXT INDEX entity_fulltext IF NOT EXISTS "
                f"FOR (n:{labels_union}) ON EACH [n.name, n.canonical_name, n.description, n.guideline_name, n.aliases_text]"
            )

    def get_counts_by_type(self) -> dict[str, Any]:
        with self.session() as sess:
            node_rows = sess.run(
                "MATCH (n) UNWIND labels(n) AS label "
                "WITH label, n WHERE label <> 'Entity' "
                "RETURN label, count(n) AS count ORDER BY count DESC"
            ).data()
            rel_rows = sess.run(
                "MATCH ()-[r]->() "
                "RETURN type(r) AS rel_type, count(r) AS count ORDER BY count DESC"
            ).data()
            total_nodes = sess.run("MATCH (n) RETURN count(n) AS c").single()["c"]
            total_rels = sess.run("MATCH ()-[r]->() RETURN count(r) AS c").single()["c"]
        return {
            "total_nodes": total_nodes,
            "total_relationships": total_rels,
            "nodes_by_label": {r["label"]: r["count"] for r in node_rows},
            "relationships_by_type": {r["rel_type"]: r["count"] for r in rel_rows},
        }
