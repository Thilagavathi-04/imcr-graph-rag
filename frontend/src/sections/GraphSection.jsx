import { useCallback, useEffect, useState } from "react";
import { api, formatDate, pct } from "../api.js";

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

export default function GraphSection({ onVersionChanged }) {
  const [stats, setStats] = useState(null);
  const [manifest, setManifest] = useState(null);
  const [versionsData, setVersionsData] = useState(null);
  const [switchingTo, setSwitchingTo] = useState("");
  const [switchNote, setSwitchNote] = useState("");
  const [error, setError] = useState("");

  const loadAll = useCallback(() => {
    return Promise.all([
      api.graphStats(),
      api.manifest().catch(() => null),
      api.kgVersions().catch(() => null),
    ])
      .then(([liveStats, snapManifest, versionsResp]) => {
        setError("");
        setStats(liveStats);
        setManifest(snapManifest);
        setVersionsData(versionsResp);
      })
      .catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  async function handleSwitch(targetVersion) {
    setSwitchingTo(targetVersion);
    setSwitchNote("");
    setError("");
    try {
      const res = await api.switchVersion(targetVersion);
      setSwitchNote(
        `Switched Neo4j to ${res.switched_to} (${res.total_nodes.toLocaleString()} nodes in ${res.elapsed_seconds}s).`
      );
      await loadAll();
      if (onVersionChanged) await onVersionChanged();
    } catch (e) {
      setError(e.message);
    } finally {
      setSwitchingTo("");
    }
  }

  const activeVer = stats?.kg_version || manifest?.kg_version || versionsData?.active_version || "v1.0";
  const totalNodes = stats?.total_nodes ?? manifest?.total_nodes ?? 0;
  const totalRels = stats?.total_relationships ?? manifest?.total_relationships ?? 0;
  const nodesByLabel = stats?.nodes_by_label ?? manifest?.node_counts_by_label ?? {};
  const relsByType = stats?.relationships_by_type ?? manifest?.relationship_counts_by_type ?? {};
  const versions = versionsData?.versions || [];

  return (
    <div className="page">
      <header className="section-bar">
        <div>
          <h1>Knowledge Graph</h1>
          <p>Live Neo4j graph counts, versioned snapshots, and instant rollback</p>
        </div>
        <span className="version-chip lg">{activeVer}</span>
      </header>

      <div className="page-body">
        {error && <div className="notice">{error}</div>}
        {switchNote && <div className="notice ok-notice">{switchNote}</div>}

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
                Active snapshot {activeVer} · built {formatDate(manifest.created_at)} · checksum {manifest.snapshot_checksum.slice(0, 12)}
              </p>
            )}

            {versions.length > 0 && (
              <div className="card">
                <div className="card-head">
                  <h3>Graph Versions &amp; Rollback</h3>
                  <span className="muted small">Switch active Neo4j snapshot anytime</span>
                </div>
                <table className="table">
                  <thead>
                    <tr>
                      <th>Version</th>
                      <th>Nodes</th>
                      <th>Edges</th>
                      <th>Eval (Cond / Cite / Refusal)</th>
                      <th>Built</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {versions.map((v) => {
                      const es = v.eval_summary;
                      const evalText = es
                        ? `${pct(es.guideline_retrieval_accuracy)} / ${pct(es.citation_accuracy)} / ${pct(es.refusal_accuracy)}`
                        : "Not evaluated";
                      const isBusy = switchingTo === v.kg_version;
                      return (
                        <tr key={v.kg_version}>
                          <td>
                            <span className="version-chip">{v.kg_version}</span>
                            {v.active && <span className="active-pill">Active</span>}
                          </td>
                          <td>{v.total_nodes.toLocaleString()}</td>
                          <td>{v.total_relationships.toLocaleString()}</td>
                          <td className="muted small">{evalText}</td>
                          <td className="muted small">{formatDate(v.created_at)}</td>
                          <td className="right">
                            {v.active ? (
                              <span className="muted small">Loaded</span>
                            ) : (
                              <button
                                type="button"
                                className="switch-btn"
                                disabled={Boolean(switchingTo)}
                                onClick={() => handleSwitch(v.kg_version)}
                              >
                                {isBusy ? "Switching…" : `Switch to ${v.kg_version}`}
                              </button>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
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
