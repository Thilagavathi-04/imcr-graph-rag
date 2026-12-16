import { useEffect, useState } from "react";
import { api, formatDate } from "../api.js";

function BarList({ data }) {
  const entries = Object.entries(data || {}).sort((a, b) => b[1] - a[1]);
  const max = Math.max(1, ...entries.map(([, v]) => v));
  return (
    <ul className="bar-list">
      {entries.map(([k, v]) => (
        <li key={k}>
          <span className="bar-label">{k}</span>
          <span className="bar-track">
            <span className="bar-fill" style={{ width: `${(v / max) * 100}%` }} />
          </span>
          <span className="bar-value">{v.toLocaleString()}</span>
        </li>
      ))}
    </ul>
  );
}

export default function GraphSection() {
  const [stats, setStats] = useState(null);
  const [manifest, setManifest] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([
      api.graphStats(),
      api.manifest().catch(() => null),
    ])
      .then(([liveStats, snapManifest]) => {
        setStats(liveStats);
        setManifest(snapManifest);
      })
      .catch((e) => setError(e.message));
  }, []);

  const totalNodes = stats?.total_nodes ?? manifest?.total_nodes ?? 0;
  const totalRels = stats?.total_relationships ?? manifest?.total_relationships ?? 0;
  const nodesByLabel = stats?.nodes_by_label ?? manifest?.node_counts_by_label ?? {};
  const relsByType = stats?.relationships_by_type ?? manifest?.relationship_counts_by_type ?? {};

  return (
    <div className="page">
      <header className="section-bar">
        <div>
          <h1>Knowledge Graph</h1>
          <p>Live Neo4j graph counts and versioned snapshot validation</p>
        </div>
        {manifest && <span className="version-chip lg">{manifest.kg_version}</span>}
      </header>

      <div className="page-body">
        {error && <div className="notice">{error}</div>}
        {(stats || manifest) && (
          <>
            <div className="stat-row">
              <div className="stat"><span className="stat-val">{totalNodes.toLocaleString()}</span><span className="stat-lbl">Nodes (Neo4j)</span></div>
              <div className="stat"><span className="stat-val">{totalRels.toLocaleString()}</span><span className="stat-lbl">Relationships (Neo4j)</span></div>
              <div className="stat"><span className="stat-val">{manifest ? manifest.source_documents.length : "—"}</span><span className="stat-lbl">Source PDFs</span></div>
              <div className="stat">
                <span className={`stat-val ${manifest?.validation_passed ? "ok-text" : "warn-text"}`}>
                  {manifest ? (manifest.validation_passed ? "Passed" : "Failed") : "Live"}
                </span>
                <span className="stat-lbl">Validation</span>
              </div>
            </div>

            {manifest && (
              <p className="muted small">
                Built {formatDate(manifest.created_at)} · snapshot checksum {manifest.snapshot_checksum.slice(0, 12)}
              </p>
            )}

            <div className="two-col">
              <div className="card">
                <h3>Nodes by type</h3>
                <BarList data={nodesByLabel} />
              </div>
              <div className="card">
                <h3>Relationships by type</h3>
                <BarList data={relsByType} />
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
