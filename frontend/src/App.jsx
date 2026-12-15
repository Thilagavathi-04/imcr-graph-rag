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

export default function App() {
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [response, setResponse] = useState(null);
  const [error, setError] = useState("");
  const [stats, setStats] = useState(null);

  useEffect(() => {
    fetch(`${API_BASE}/graph/stats`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => data && setStats(data))
      .catch(() => {});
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
      if (!res.ok) {
        throw new Error(`API error (${res.status})`);
      }
      const data = await res.json();
      setResponse(data);
    } catch (err) {
      setError(err.message || "Failed to reach Q&A API");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="app-shell">
      <header className="header">
        <div>
          <h1>ICMR Clinical Knowledge Graph Q&amp;A</h1>
          <p className="subtitle">
            Evidence-grounded answers from official ICMR Standard Treatment Workflows (STWs)
          </p>
        </div>
        {stats && (
          <div className="stats-pill">
            <span>{stats.total_nodes?.toLocaleString()} Nodes</span>
            <span>•</span>
            <span>{stats.total_relationships?.toLocaleString()} Relationships</span>
          </div>
        )}
      </header>

      <section className="query-card">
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
            {loading ? "Searching KG..." : "Ask Guideline"}
          </button>
        </form>

        <div className="samples">
          <span className="samples-label">Try:</span>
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
        <main className="results-grid">
          <section className={`card answer-card ${response.refused ? "refused" : ""}`}>
            <div className="card-header">
              <h2>{response.refused ? "Safe Refusal — Out of Scope" : "Clinical Guideline Answer"}</h2>
              <span className="meta-badge">
                KG {response.kg_version} • Grounding {(response.grounding_score * 100).toFixed(0)}%
              </span>
            </div>

            {response.matched_guidelines?.length > 0 && (
              <div className="guideline-tags">
                {response.matched_guidelines.map((g) => (
                  <span key={g} className="guideline-tag">
                    {g}
                  </span>
                ))}
              </div>
            )}

            <pre className="answer-body">{response.answer}</pre>
          </section>

          <section className="card">
            <h2>Official ICMR Citations ({response.citations?.length || 0})</h2>
            {response.citations?.length ? (
              <ul className="citation-list">
                {response.citations.map((c, idx) => (
                  <li key={`${c.source_document}-${c.page}-${idx}`} className="citation-item">
                    <div className="citation-title">
                      <strong>{c.guideline_name}</strong> — Page {c.page}
                    </div>
                    <div className="citation-doc">{c.source_document}</div>
                    {c.snippet && <p className="citation-snippet">{c.snippet}</p>}
                    <a href={c.source_url} target="_blank" rel="noreferrer">
                      Open Official ICMR PDF ↗
                    </a>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="muted">No citations (question refused or unsupported by sources).</p>
            )}
          </section>

          <section className="card full-width">
            <h2>Knowledge Graph Path Used ({response.graph_paths?.length || 0} edges)</h2>
            {response.graph_paths?.length ? (
              <div className="table-wrap">
                <table className="path-table">
                  <thead>
                    <tr>
                      <th>Source Entity</th>
                      <th>Relationship</th>
                      <th>Target Entity</th>
                      <th>Guideline &amp; Page</th>
                    </tr>
                  </thead>
                  <tbody>
                    {response.graph_paths.map((edge, i) => (
                      <tr key={i}>
                        <td>
                          <span className="label-pill">{edge.source_label}</span> {edge.source}
                        </td>
                        <td>
                          <code className="rel-code">{edge.relationship}</code>
                        </td>
                        <td>
                          <span className="label-pill">{edge.target_label}</span> {edge.target}
                        </td>
                        <td>
                          {edge.guideline_name} (p. {edge.page})
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="muted">No graph path traversed.</p>
            )}
          </section>
        </main>
      )}
    </div>
  );
}
