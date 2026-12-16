import { AuditIcon, ChartIcon, ChatIcon, GraphIcon, LogoMark, PipelineIcon } from "../icons.jsx";

const NAV = [
  { id: "assistant", label: "Assistant", Icon: ChatIcon },
  { id: "graph", label: "Knowledge Graph", Icon: GraphIcon },
  { id: "evaluation", label: "Evaluation", Icon: ChartIcon },
  { id: "pipelines", label: "Pipelines", Icon: PipelineIcon },
  { id: "audit", label: "Audit Logs", Icon: AuditIcon },
];

export default function Sidebar({ active, onSelect, status }) {
  const online = status?.serving?.status === "online";
  return (
    <aside className="sidebar">
      <div className="brand">
        <LogoMark />
        <div>
          <div className="brand-name">ICMR Clinical Q&amp;A</div>
          <div className="brand-sub">GraphRAG over STWs</div>
        </div>
      </div>

      <nav className="nav">
        {NAV.map(({ id, label, Icon }) => (
          <button
            key={id}
            type="button"
            className={`nav-item ${active === id ? "active" : ""}`}
            onClick={() => onSelect(id)}
          >
            <Icon />
            <span>{label}</span>
          </button>
        ))}
      </nav>

      <div className="sidebar-footer">
        <div className="footer-row">
          <span className="muted">Graph version</span>
          <span className="version-chip">{status?.kg_version || "—"}</span>
        </div>
        <div className="footer-row">
          <span className={`dot ${status ? (online ? "ok" : "warn") : "idle"}`} />
          <span className="muted">
            {status ? (online ? "All services online" : "Neo4j unavailable") : "Connecting…"}
          </span>
        </div>
      </div>
    </aside>
  );
}
