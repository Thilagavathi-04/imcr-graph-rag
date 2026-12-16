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
  kgVersions: () => getJson("/kg/versions"),
  auditExportUrl: `${API_BASE}/audit/logs/export`,
  auditLogs: (params = {}) => {
    const qs = new URLSearchParams();
    if (params.limit) qs.set("limit", String(params.limit));
    if (params.event_type) qs.set("event_type", params.event_type);
    if (params.refused_only) qs.set("refused_only", "true");
    if (params.search) qs.set("search", params.search);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return getJson(`/audit/logs${suffix}`);
  },
  switchVersion: async (kg_version) => {
    const res = await fetch(`${API_BASE}/kg/switch`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kg_version }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `Failed to switch version (${res.status})`);
    }
    return res.json();
  },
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
