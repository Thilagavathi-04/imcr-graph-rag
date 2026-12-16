const API_BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";

async function getJson(path) {
  const res = await fetch(`${API_BASE}${path}`);
  if (!res.ok) throw new Error(`${path} failed (${res.status})`);
  return res.json();
}

export const api = {
  status: () => getJson("/pipelines/status"),
  graphStats: () => getJson("/graph/stats"),
  evalReport: () => getJson("/eval/report"),
  manifest: () => getJson("/kg/manifest"),
  ask: async (question) => {
    const res = await fetch(`${API_BASE}/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, top_k: 8 }),
    });
    if (!res.ok) throw new Error(`The Q&A service returned an error (${res.status}).`);
    return res.json();
  },
};

export function pct(value, digits = 1) {
  return `${((value || 0) * 100).toFixed(digits)}%`;
}

export function formatDate(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}
