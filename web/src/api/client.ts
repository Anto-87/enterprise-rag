import type { Api } from "./types";

// Until real sign-in exists, the selected test user is sent in a header.
// The Go API must replace this with a session before any real deployment.
async function request<T>(path: string, init: RequestInit = {}, userId?: string): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body) headers.set("Content-Type", "application/json");
  if (userId) headers.set("X-User-Id", userId);

  const res = await fetch(`/api${path}`, { ...init, headers });
  if (!res.ok) {
    // The Go API answers errors as {"error": "message"}.
    const body = (await res.json().catch(() => null)) as { error?: string } | null;
    throw new Error(body?.error || `Request failed (${res.status})`);
  }
  return res.json() as Promise<T>;
}

export const httpApi: Api = {
  listUsers: () => request("/users"),
  search: (userId, question) =>
    request("/search", { method: "POST", body: JSON.stringify({ question }) }, userId),
  getDocument: (userId, docId) =>
    request(`/documents/${encodeURIComponent(docId)}`, {}, userId),
  listDocuments: (userId, { source, query, offset, limit }) => {
    const params = new URLSearchParams({ offset: String(offset), limit: String(limit) });
    if (source) params.set("source", source);
    if (query) params.set("q", query);
    return request(`/documents?${params}`, {}, userId);
  },
  listSources: () => request("/ingestion/sources"),
  startIngestion: (sourceTypes) =>
    request("/ingestion/jobs", {
      method: "POST",
      body: JSON.stringify({ source_types: sourceTypes }),
    }),
  getIngestionJob: (id) => request(`/ingestion/jobs/${encodeURIComponent(id)}`),
  listEvalResults: () => request("/eval/results"),
  getLlm: (userId) => request("/llm", {}, userId),
  setLlm: (userId, { provider, model, apiKey }) =>
    request(
      "/llm",
      { method: "PUT", body: JSON.stringify({ provider, model, api_key: apiKey }) },
      userId,
    ),
  listLlmModels: async (userId, provider, apiKey) =>
    (
      await request<{ models: string[] }>(
        "/llm/models",
        { method: "POST", body: JSON.stringify({ provider, api_key: apiKey }) },
        userId,
      )
    ).models,
  forgetLlmKey: (userId, provider) =>
    request(`/llm/keys/${encodeURIComponent(provider)}`, { method: "DELETE" }, userId),
};
