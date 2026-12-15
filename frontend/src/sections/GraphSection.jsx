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
  const [manifest, setManifest] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.manifest().then(setManifest).catch((e) => setError(e.message));
  }, []);

  return (
    <div className="page">
      <header className="section-bar">
        <div>
          <h1>Knowledge Graph</h1>
          <p>Versioned snapshot built by the ingestion pipeline</p>
        </div>
        {manifest && <span className="version-chip lg">{manifest.kg_version}</span>}
      </header>

      <div className="page-body">
        {error && <div className="notice">{error}</div>}
        {manifest && (
          <>
            <div className="stat-row">
              <div className="stat"><span className="stat-val">{manifest.total_nodes.toLocaleString()}</span><span className="stat-lbl">Nodes</span></div>
              <div className="stat"><span className="stat-val">{manifest.total_relationships.toLocaleString()}</span><span className="stat-lbl">Relationships</span></div>
              <div className="stat"><span className="stat-val">{manifest.source_documents.length}</span><span className="stat-lbl">Source PDFs</span></div>
              <div className="stat">
                <span className={`stat-val ${manifest.validation_passed ? "ok-text" : "warn-text"}`}>
                  {manifest.validation_passed ? "Passed" : "Failed"}
                </span>
                <span className="stat-lbl">Validation</span>
              </div>
            </div>

            <p className="muted small">
              Built {formatDate(manifest.created_at)} · snapshot checksum {manifest.snapshot_checksum.slice(0, 12)}
            </p>

            <div className="two-col">
              <div className="card">
                <h3>Nodes by type</h3>
                <BarList data={manifest.node_counts_by_label} />
              </div>
              <div className="card">
                <h3>Relationships by type</h3>
                <BarList data={manifest.relationship_counts_by_type} />
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
