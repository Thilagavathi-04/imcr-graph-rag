import { useCallback, useEffect, useState } from "react";
import { api, formatDate } from "../api.js";

const FILTERS = [
  { id: "all", label: "All" },
  { id: "qa_query", label: "Q&A Queries" },
  { id: "refused", label: "Refusals" },
  { id: "kg_version_switch", label: "Version Switches" },
  { id: "evaluation_run", label: "Evaluation" },
  { id: "ingestion_run", label: "Ingestion" },
];

const EVENT_LABELS = {
  qa_query: "Q&A Query",
  kg_version_switch: "KG Switch",
  evaluation_run: "Evaluation",
  ingestion_run: "Ingestion",
};

function statusClass(status) {
  if (status === "success") return "ok";
  if (status === "refused") return "warn";
  return "err";
}

export default function AuditLogsSection() {
  const [filter, setFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  const fetchLogs = useCallback((activeFilter, activeSearch) => {
    const params = { limit: 150 };
    if (activeFilter === "refused") {
      params.refused_only = true;
    } else if (activeFilter !== "all") {
      params.event_type = activeFilter;
    }
    if (activeSearch.trim()) {
      params.search = activeSearch.trim();
    }
    return api
      .auditLogs(params)
      .then((res) => {
        setError("");
        setData(res);
      })
      .catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    fetchLogs(filter, search);
  }, [fetchLogs, filter, search]);

  const counts = data?.counts_by_type || {};
  const entries = data?.entries || [];

  return (
    <div className="page">
      <header className="section-bar">
        <div>
          <h1>Audit Logs</h1>
          <p>Append-only provenance trail of clinical queries, refusals, version switches, and pipeline runs</p>
        </div>
        <div className="audit-actions">
          <button type="button" className="ghost-btn" onClick={() => fetchLogs(filter, search)}>
            Refresh
          </button>
          <a className="ghost-btn" href={api.auditExportUrl} download="icmr_audit_logs.jsonl">
            Export JSONL
          </a>
        </div>
      </header>

      <div className="page-body">
        {error && <div className="notice">{error}</div>}

        <div className="stat-row">
          <div className="stat">
            <span className="stat-val">{(data?.total_all ?? 0).toLocaleString()}</span>
            <span className="stat-lbl">Total Events</span>
          </div>
          <div className="stat">
            <span className="stat-val">{(counts.qa_query ?? 0).toLocaleString()}</span>
            <span className="stat-lbl">Q&amp;A Queries</span>
          </div>
          <div className="stat">
            <span className="stat-val warn-text">{(counts.refused ?? 0).toLocaleString()}</span>
            <span className="stat-lbl">Safe Refusals</span>
          </div>
          <div className="stat">
            <span className="stat-val">{(counts.kg_version_switch ?? 0).toLocaleString()}</span>
            <span className="stat-lbl">Version Switches</span>
          </div>
        </div>

        <div className="card">
          <div className="audit-toolbar">
            <div className="segmented">
              {FILTERS.map((f) => (
                <button
                  key={f.id}
                  type="button"
                  className={filter === f.id ? "on" : ""}
                  onClick={() => setFilter(f.id)}
                >
                  {f.label}
                </button>
              ))}
            </div>
            <input
              type="search"
              className="audit-search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Filter logs…"
            />
          </div>

          {entries.length === 0 ? (
            <p className="muted small">No audit log events match the current filter.</p>
          ) : (
            <table className="table">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Event</th>
                  <th>KG</th>
                  <th>Summary</th>
                  <th>Status</th>
                  <th className="right">Latency</th>
                </tr>
              </thead>
              <tbody>
                {entries.map((e) => (
                  <tr key={e.event_id}>
                    <td className="muted small nowrap">{formatDate(e.timestamp)}</td>
                    <td>
                      <span className="event-badge">
                        {EVENT_LABELS[e.event_type] || e.event_type}
                      </span>
                    </td>
                    <td>
                      <span className="version-chip">{e.kg_version}</span>
                    </td>
                    <td>{e.summary}</td>
                    <td>
                      <span className={`status-pill ${statusClass(e.status)}`}>
                        {e.status}
                      </span>
                    </td>
                    <td className="right mono">
                      {e.latency_ms != null ? `${Math.round(e.latency_ms)} ms` : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  );
}
