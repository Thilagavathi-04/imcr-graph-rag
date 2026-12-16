import { useEffect, useState } from "react";
import { api, formatDate, pct } from "../api.js";

function passed(r) {
  return r.expected_refusal ? r.actual_refusal : r.guideline_hit && r.citation_valid && !r.actual_refusal;
}

export default function EvaluationSection() {
  const [report, setReport] = useState(null);
  const [filter, setFilter] = useState("all");
  const [error, setError] = useState("");

  useEffect(() => {
    api.evalReport().then(setReport).catch((e) => setError(e.message));
  }, []);

  const s = report?.summary;
  const results = report?.results || [];
  const failedCount = results.filter((r) => !passed(r)).length;
  const rows = filter === "failed" ? results.filter((r) => !passed(r)) : results;

  return (
    <div className="page">
      <header className="section-bar">
        <div>
          <h1>Evaluation</h1>
          <p>Independent test set run against the Q&amp;A API</p>
        </div>
        {report?.available && <span className="version-chip lg">{report.kg_version}</span>}
      </header>

      <div className="page-body">
        {error && <div className="notice">{error}</div>}
        {report && !report.available && <div className="notice">No evaluation report yet for this graph version.</div>}
        {s && (
          <>
            <div className="stat-row">
              <div className="stat"><span className="stat-val">{pct(s.guideline_retrieval_accuracy)}</span><span className="stat-lbl">Correct guideline retrieved</span></div>
              <div className="stat"><span className="stat-val">{pct(s.citation_accuracy)}</span><span className="stat-lbl">Citation accuracy</span></div>
              <div className="stat"><span className="stat-val">{pct(s.refusal_accuracy)}</span><span className="stat-lbl">Refusal accuracy</span></div>
              <div className="stat"><span className="stat-val">{pct(s.false_refusal_rate)}</span><span className="stat-lbl">False refusal rate</span></div>
            </div>
            <p className="muted small">
              {s.total_questions} questions ({s.answerable_questions} answerable, {s.unanswerable_questions} out of scope) ·
              evaluated {formatDate(report.evaluated_at)}
            </p>

            <div className="card">
              <div className="card-head">
                <h3>Per-question results</h3>
                <div className="segmented">
                  <button type="button" className={filter === "all" ? "on" : ""} onClick={() => setFilter("all")}>
                    All {results.length}
                  </button>
                  <button type="button" className={filter === "failed" ? "on" : ""} onClick={() => setFilter("failed")}>
                    Failed {failedCount}
                  </button>
                </div>
              </div>
              <table className="table">
                <thead>
                  <tr><th>ID</th><th>Question</th><th>Type</th><th>Retrieved guideline</th><th>Result</th></tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.qid}>
                      <td className="mono">{r.qid}</td>
                      <td>{r.question}</td>
                      <td><span className="tag">{r.expected_refusal ? "Out of scope" : "Answerable"}</span></td>
                      <td className="muted small">{r.actual_refusal ? "Refused" : r.primary_guideline || r.matched_guidelines?.[0] || "—"}</td>
                      <td><span className={`result ${passed(r) ? "pass" : "fail"}`}>{passed(r) ? "Pass" : "Fail"}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
