import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import AssistantMessage from "../components/AssistantMessage.jsx";
import { LogoMark, PlusIcon, SendIcon } from "../icons.jsx";

const SUGGESTIONS = [
  { title: "STEMI", prompt: "What are the red flags and initial management for STEMI?" },
  { title: "COPD", prompt: "How is COPD managed and what drugs are recommended?" },
  { title: "Paediatric diarrhoea", prompt: "What is the treatment workflow for paediatric diarrhea?" },
  { title: "Severe acute malnutrition", prompt: "How is severe acute malnutrition (SAM) managed in paediatrics?" },
];

export default function AssistantSection({ kgVersion }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const threadRef = useRef(null);

  useEffect(() => {
    threadRef.current?.scrollTo({ top: threadRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, loading]);

  async function send(text) {
    const q = (text ?? input).trim();
    if (!q || loading) return;
    setInput("");
    setMessages((m) => [...m, { role: "user", text: q }]);
    setLoading(true);
    try {
      const data = await api.ask(q);
      setMessages((m) => [...m, { role: "assistant", data }]);
    } catch (err) {
      setMessages((m) => [...m, { role: "error", text: err.message }]);
    } finally {
      setLoading(false);
    }
  }

  function onKeyDown(e) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  }

  const empty = messages.length === 0;

  return (
    <div className="chat">
      <header className="section-bar">
        <div>
          <h1>Assistant</h1>
          <p>Answers grounded only in official ICMR Standard Treatment Workflows</p>
        </div>
        {!empty && (
          <button type="button" className="ghost-btn" onClick={() => setMessages([])}>
            <PlusIcon /> New chat
          </button>
        )}
      </header>

      <div className="thread" ref={threadRef}>
        {empty ? (
          <div className="empty">
            <LogoMark />
            <h2>What clinical question can I help with?</h2>
            <p>Every answer cites the guideline, page and official ICMR source link.</p>
            <div className="suggestions">
              {SUGGESTIONS.map((s) => (
                <button key={s.title} type="button" className="suggestion" onClick={() => send(s.prompt)}>
                  <span className="suggestion-title">{s.title}</span>
                  <span className="suggestion-text">{s.prompt}</span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="thread-inner">
            {messages.map((m, i) => {
              if (m.role === "user") {
                return (
                  <div key={i} className="msg user">
                    <div className="bubble">{m.text}</div>
                  </div>
                );
              }
              if (m.role === "error") {
                return (
                  <div key={i} className="msg assistant">
                    <div className="avatar"><LogoMark /></div>
                    <div className="msg-body error-text">{m.text}</div>
                  </div>
                );
              }
              return <AssistantMessage key={i} response={m.data} />;
            })}
            {loading && (
              <div className="msg assistant">
                <div className="avatar"><LogoMark /></div>
                <div className="msg-body typing">
                  <span /><span /><span />
                  <em>Searching the knowledge graph…</em>
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      <div className="composer-wrap">
        <form
          className="composer"
          onSubmit={(e) => {
            e.preventDefault();
            send();
          }}
        >
          <textarea
            rows={1}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={onKeyDown}
            placeholder="Ask about a condition, investigation, drug dose or referral criteria…"
          />
          <button type="submit" className="send-btn" disabled={!input.trim() || loading} aria-label="Send">
            <SendIcon />
          </button>
        </form>
        <p className="disclaimer">
          KG {kgVersion || "—"} · For clinical decision support only — always apply professional judgement.
        </p>
      </div>
    </div>
  );
}
