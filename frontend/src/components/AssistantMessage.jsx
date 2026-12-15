import { useState } from "react";
import { ChevronIcon, LinkIcon, LogoMark, ShieldIcon } from "../icons.jsx";

function CitationRef({ id, citation, onFocus }) {
  return (
    <button
      type="button"
      className="cite-ref"
      title={citation ? `${citation.guideline_name} — ${citation.source_document}, p. ${citation.page}` : ""}
      onClick={() => onFocus(id)}
    >
      {id}
    </button>
  );
}

function SourceList({ citations, focused }) {
  return (
    <div className="sources">
      <div className="sources-title">Sources</div>
      <ol className="source-grid">
        {citations.map((c, i) => (
          <li key={`${c.source_document}-${c.page}-${i}`} className={`source-card ${focused === i + 1 ? "focused" : ""}`}>
            <span className="source-num">{i + 1}</span>
            <div className="source-body">
              <div className="source-name">{c.guideline_name}</div>
              <div className="source-meta">
                {c.source_document} · Page {c.page}
              </div>
            </div>
            <a className="source-link" href={`${c.source_url}#page=${c.page}`} target="_blank" rel="noreferrer" aria-label="Open source PDF">
              <LinkIcon />
            </a>
          </li>
        ))}
      </ol>
    </div>
  );
}

function GraphPath({ paths }) {
  const [open, setOpen] = useState(false);
  if (!paths?.length) return null;
  return (
    <div className="graph-path">
      <button type="button" className={`disclosure ${open ? "open" : ""}`} onClick={() => setOpen(!open)}>
        <ChevronIcon />
        Graph path used · {paths.length} edges
      </button>
      {open && (
        <ul className="edge-list">
          {paths.slice(0, 15).map((e, i) => (
            <li key={i} className="edge">
              <span className="node">
                <em>{e.source_label}</em>
                {e.source}
              </span>
              <span className="rel">{e.relationship.replaceAll("_", " ").toLowerCase()}</span>
              <span className="node">
                <em>{e.target_label}</em>
                {e.target}
              </span>
              <span className="edge-page">p. {e.page}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function AssistantMessage({ response }) {
  const [focused, setFocused] = useState(null);

  if (response.refused) {
    return (
      <div className="msg assistant">
        <div className="avatar"><LogoMark /></div>
        <div className="msg-body">
          <div className="refusal">
            <ShieldIcon />
            <div>
              <div className="refusal-title">Not covered by ICMR sources</div>
              <p>
                I couldn't find this in the official ICMR Standard Treatment Workflows, so I won't guess.
                Try rephrasing with a specific condition, or consult the relevant clinical guideline.
              </p>
              {response.refusal_reason && <p className="refusal-reason">{response.refusal_reason}</p>}
            </div>
          </div>
        </div>
      </div>
    );
  }

  const citations = response.citations || [];

  return (
    <div className="msg assistant">
      <div className="avatar"><LogoMark /></div>
      <div className="msg-body">
        {response.primary_guideline && (
          <div className="answer-guideline">
            <span className="guideline-label">Guideline</span>
            {response.primary_guideline}
          </div>
        )}

        <p className="answer-summary">{response.summary}</p>

        {response.sections?.map((sec) => (
          <section key={sec.title} className="answer-section">
            <h4>{sec.title}</h4>
            <ul>
              {sec.items.map((it, idx) => (
                <li key={idx}>
                  {it.text}
                  {it.citation_ids.map((cid) => (
                    <CitationRef key={cid} id={cid} citation={citations[cid - 1]} onFocus={setFocused} />
                  ))}
                </li>
              ))}
            </ul>
          </section>
        ))}

        {citations.length > 0 && <SourceList citations={citations} focused={focused} />}

        <div className="answer-footer">
          <span className="meta-chip">Grounding {Math.round((response.grounding_score || 0) * 100)}%</span>
          <span className="meta-chip">KG {response.kg_version}</span>
        </div>

        <GraphPath paths={response.graph_paths} />
      </div>
    </div>
  );
}
