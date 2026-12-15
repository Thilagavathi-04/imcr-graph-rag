import { formatDate } from "../api.js";

const PIPELINES = [
  {
    key: "ingestion",
    name: "Ingestion",
    module: "ingestion_pipeline",
    steps: [
      "Document discovery & checksum",
      "PDF extraction (text, tables, OCR)",
      "Cleaning & normalisation",
      "Entity & relationship extraction",
      "Entity resolution & deduplication",
      "Schema & provenance validation",
    ],
  },
  {
    key: "serving",
    name: "Q&A / GraphRAG",
    module: "qa_pipeline",
    steps: [
      "Question understanding",
      "Graph retrieval (Cypher)",
      "Evidence assembly with provenance",
      "Answer generation",
      "Citation & grounding validation",
    ],
  },
  {
    key: "evaluation",
    name: "Evaluation",
    module: "evaluation_pipeline",
    steps: [
      "Question dataset",
      "Retrieval evaluation",
      "Answer evaluation",
      "Citation verification",
      "Metrics & reports",
    ],
  },
];

const OK_STATES = new Set(["validated", "online", "completed"]);

function detail(key, status) {
  if (!status) return "";
  if (key === "ingestion") {
    const i = status.ingestion;
    return `${i.documents} PDFs · ${i.nodes.toLocaleString()} nodes · built ${formatDate(i.created_at)}`;
  }
  if (key === "serving") {
    const s = status.serving;
    return `Neo4j ${s.neo4j_connected ? "connected" : "offline"} · LLM: ${s.llm_provider === "none" ? "deterministic synthesis" : s.llm_provider}`;
  }
  const e = status.evaluation;
  return `${e.total_questions} questions · run ${formatDate(e.evaluated_at)}`;
}

export default function PipelinesSection({ status }) {
  return (
    <div className="page">
      <header className="section-bar">
        <div>
          <h1>Pipelines</h1>
          <p>Ingestion, serving and evaluation run independently and share only schemas</p>
        </div>
        {status && <span className="version-chip lg">{status.kg_version}</span>}
      </header>

      <div className="page-body">
        {!status && <div className="notice">Waiting for the API…</div>}
        <div className="pipeline-grid">
          {PIPELINES.map((p, idx) => {
            const state = status?.[p.key]?.status || "unknown";
            const ok = OK_STATES.has(state);
            return (
              <div key={p.key} className="card pipeline-card">
                <div className="card-head">
                  <div>
                    <div className="eyebrow">Pipeline {String.fromCharCode(65 + idx)}</div>
                    <h3>{p.name}</h3>
                  </div>
                  <span className={`status-pill ${ok ? "ok" : "warn"}`}>{state.replace("_", " ")}</span>
                </div>
                <p className="muted small">{detail(p.key, status)}</p>
                <ol className="step-list">
                  {p.steps.map((s) => (
                    <li key={s}>{s}</li>
                  ))}
                </ol>
                <code className="module">backend/{p.module}</code>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
