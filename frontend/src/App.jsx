import { useEffect, useState } from "react";
import "./App.css";

const API_BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";

const SAMPLE_QUESTIONS = [
  "What are the red flags and initial management for STEMI?",
  "How is COPD managed and what drugs are recommended?",
  "What is the treatment workflow for paediatric diarrhea?",
  "What are the investigations and management for UTI?",
  "What is the Lecanemab dosing protocol for early Alzheimer's disease?",
];

function stripBold(text) {
  return text.replace(/\*\*(.*?)\*\*/g, "$1");
}

function FormattedAnswer({ text }) {
  const blocks = [];
  let currentBullets = [];

  const flushBullets = (keyPrefix) => {
    if (currentBullets.length > 0) {
      blocks.push(
        <ul key={`${keyPrefix}-ul`} className="answer-bullets">
          {currentBullets.map((item, idx) => (
            <li key={idx}>{stripBold(item)}</li>
          ))}
        </ul>
      );
      currentBullets = [];
    }
  };

  text.split("\n").forEach((rawLine, idx) => {
    const line = rawLine.trim();
    if (!line) {
      flushBullets(`empty-${idx}`);
      return;
    }
    if (line.startsWith("- ")) {
      currentBullets.push(line.slice(2));
      return;
    }
    flushBullets(`line-${idx}`);
    if (line.startsWith("**") && line.endsWith("**")) {
      blocks.push(
        <h3 key={`h-${idx}`} className="answer-heading">
          {stripBold(line)}
        </h3>
      );
    } else {
      blocks.push(
        <p key={`p-${idx}`} className="answer-para">
          {stripBold(line)}
        </p>
      );
    }
  });
  flushBullets("end");

  return <div className="answer-formatted">{blocks}</div>;
}

export default function App() {
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [response, setResponse] = useState(null);
  const [error, setError] = useState("");
  const [pipelineStatus, setPipelineStatus] = useState(null);
  const [evalReport, setEvalReport] = useState(null);

  useEffect(() => {
    Promise.all([
      fetch(`${API_BASE}/pipelines/status`).then((r) => (r.ok ? r.json() : null)).catch(() => null),
      fetch(`${API_BASE}/eval/report`).then((r) => (r.ok ? r.json() : null)).catch(() => null),
    ]).then(([pStatus, eReport]) => {
      if (pStatus) setPipelineStatus(pStatus);
      if (eReport) setEvalReport(eReport);
    });
  }, []);

  async function handleAsk(qText) {
    const q = (qText ?? question).trim();
    if (!q) return;
    setQuestion(q);
    setLoading(true);
    setError("");
    try {
      const res = await fetch(`${API_BASE}/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q, top_k: 8 }),
      });
      if (!res.ok) throw new Error(`API error (${res.status})`);
      const data = await res.json();
      setResponse(data);
    } catch (err) {
      setError(err.message || "Failed to reach Q&A API");
    } finally {
      setLoading(false);
    }
  }

  const summary = evalReport?.available ? evalReport.summary : null;
  const kgVersion = pipelineStatus?.kg_version || evalReport?.kg_version || "v1.0";

  return (
    <div className="app-shell">
      <header className="topbar">
        <div>
          <h1>ICMR Knowledge Graph Q&amp;A</h1>
          <p className="subtitle">Official ICMR Standard Treatment Workflows • GraphRAG</p>
        </div>
        <div className="header-badges">
          <span className="version-badge">KG {kgVersion}</span>
          {pipelineStatus?.ingestion?.nodes > 0 && (
            <span className="count-badge">
              {pipelineStatus.ingestion.nodes.toLocaleString()} nodes •{" "}
              {pipelineStatus.ingestion.relationships.toLocaleString()} edges
            </span>
          )}
        </div>
      </header>

      <section className="overview-grid">
        <div className="panel">
          <div className="panel-title">Pipeline Status</div>
          {pipelineStatus ? (
            <div className="pipeline-list">
              <div className="pipeline-row">
                <span className="pipeline-name">1. Ingestion</span>
                <span className={`status-dot ${pipelineStatus.ingestion.status === "validated" ? "ok" : "warn"}`}>
                  {pipelineStatus.ingestion.status}
                </span>
                <span className="pipeline-meta">{pipelineStatus.ingestion.documents} PDFs</span>
              </div>
              <div className="pipeline-row">
                <span className="pipeline-name">2. Q&amp;A Serving</span>
                <span className={`status-dot ${pipelineStatus.serving.status === "online" ? "ok" : "warn"}`}>
                  {pipelineStatus.serving.status}
                </span>
                <span className="pipeline-meta">
                  {pipelineStatus.serving.neo4j_connected ? "Neo4j connected" : "Neo4j offline"}
                </span>
              </div>
              <div className="pipeline-row">
                <span className="pipeline-name">3. Evaluation</span>
                <span className={`status-dot ${pipelineStatus.evaluation.status === "completed" ? "ok" : "warn"}`}>
                  {pipelineStatus.evaluation.status}
                </span>
                <span className="pipeline-meta">{pipelineStatus.evaluation.total_questions} questions</span>
              </div>
            </div>
          ) : (
            <p className="muted">Connecting to backend…</p>
          )}
        </div>

        <div className="panel">
          <div className="panel-title">Evaluation Scores (KG {kgVersion})</div>
          {summary ? (
            <div className="metrics-grid">
              <div className="metric-box">
                <div className="metric-val">{(summary.guideline_retrieval_accuracy * 100).toFixed(1)}%</div>
                <div className="metric-lbl">Guideline Retrieval</div>
              </div>
              <div className="metric-box">
                <div className="metric-val">{(summary.citation_accuracy * 100).toFixed(1)}%</div>
                <div className="metric-lbl">Citation Accuracy</div>
              </div>
              <div className="metric-box">
                <div className="metric-val">{(summary.refusal_accuracy * 100).toFixed(1)}%</div>
                <div className="metric-lbl">Refusal Accuracy</div>
              </div>
              <div className="metric-box">
                <div className="metric-val">{summary.avg_grounding_score.toFixed(2)}</div>
                <div className="metric-lbl">Avg Grounding</div>
              </div>
            </div>
          ) : (
            <p className="muted">No evaluation report found for {kgVersion}.</p>
          )}
        </div>
      </section>

      <section className="panel query-panel">
        <form
          className="query-form"
          onSubmit={(e) => {
            e.preventDefault();
            handleAsk();
          }}
        >
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask a clinical question (e.g., What are the red flags for STEMI?)"
            disabled={loading}
          />
          <button type="submit" disabled={loading || !question.trim()}>
            {loading ? "Querying…" : "Ask"}
          </button>
        </form>

        <div className="samples">
          {SAMPLE_QUESTIONS.map((sq) => (
            <button
              key={sq}
              type="button"
              className="sample-chip"
              onClick={() => handleAsk(sq)}
              disabled={loading}
            >
              {sq}
            </button>
          ))}
        </div>
      </section>

      {error && <div className="error-banner">{error}</div>}

      {response && (
        <main className="results-layout">
          <section className={`panel answer-panel ${response.refused ? "refused" : ""}`}>
            <div className="section-header">
              <h2>{response.refused ? "Safe Refusal" : "Clinical Answer"}</h2>
              {!response.refused && (
                <span className="grounding-pill">
                  Grounding {(response.grounding_score * 100).toFixed(0)}%
                </span>
              )}
            </div>

            {!response.refused && response.matched_guidelines?.length > 0 && (
              <div className="guideline-row">
                {response.matched_guidelines.slice(0, 3).map((g) => (
                  <span key={g} className="guideline-chip">
                    {g}
                  </span>
                ))}
              </div>
            )}

            <FormattedAnswer text={response.answer} />
          </section>

          <section className="panel">
            <div className="section-header">
              <h2>Citations ({response.citations?.length || 0})</h2>
            </div>
            {response.citations?.length ? (
              <ul className="citation-list">
                {response.citations.map((c, idx) => (
                  <li key={`${c.source_document}-${c.page}-${idx}`} className="citation-card">
                    <div className="citation-head">
                      <strong>{c.guideline_name}</strong>
                      <span className="page-pill">p. {c.page}</span>
                    </div>
                    <div className="citation-source">{c.source_document}</div>
                    <a href={c.source_url} target="_blank" rel="noreferrer">
                      Official ICMR PDF ↗
                    </a>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="muted">No citations (out-of-scope query safely refused).</p>
            )}
          </section>

          {response.graph_paths?.length > 0 && (
            <section className="panel full-span">
              <div className="section-header">
                <h2>Graph Path Used ({response.graph_paths.length} edges)</h2>
              </div>
              <div className="table-wrap">
                <table className="path-table">
                  <thead>
                    <tr>
                      <th>Source</th>
                      <th>Relationship</th>
                      <th>Target</th>
                      <th>Source Page</th>
                    </tr>
                  </thead>
                  <tbody>
                    {response.graph_paths.slice(0, 20).map((edge, i) => (
                      <tr key={i}>
                        <td>
                          <span className="node-lbl">{edge.source_label}</span>
                          {edge.source}
                        </td>
                        <td>
                          <code className="rel-badge">{edge.relationship}</code>
                        </td>
                        <td>
                          <span className="node-lbl">{edge.target_label}</span>
                          {edge.target}
                        </td>
                        <td className="muted-cell">
                          {edge.guideline_name} (p. {edge.page})
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </main>
      )}
    </div>
  );
}
