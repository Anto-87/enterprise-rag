// Sample-data implementation of the API, so the UI runs without a backend.
// Answers here are canned, not produced by search. The app shows a banner
// whenever this is in use.

import type {
  Api,
  Citation,
  DocumentDetail,
  IngestionJob,
  LlmSettings,
  SourceCount,
  User,
} from "./types";

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

const users: User[] = [
  { id: "u-eng", name: "Engineering user", groups: ["engineering"] },
  { id: "u-sales", name: "Sales user", groups: ["sales"] },
  { id: "u-support", name: "Support user", groups: ["support"] },
  { id: "u-admin", name: "Admin (all groups)", groups: ["engineering", "sales", "support"] },
];

interface MockDoc extends DocumentDetail {
  group: string;
  keywords: RegExp;
  answer: string;
  snippet: string;
}

const docs: MockDoc[] = [
  {
    doc_id: "sample-github-uploads",
    title: "Add multipart upload support to OpenAI-compatible endpoints",
    source_type: "github",
    group: "engineering",
    keywords: /upload|multipart|file size|request size/i,
    answer:
      "Multipart uploads on the OpenAI-compatible endpoints default to 10 MiB per file and 50 MiB in total per request [1]. Both limits can be changed through the max_file_size and max_total_request_size settings [1].",
    snippet:
      "Defaults: max_file_size = 10 MiB, max_total_request_size = 50 MiB. Requests above either limit are rejected with 413.",
    content:
      "## Summary\nAdds multipart/form-data support to the OpenAI-compatible API endpoints.\n\n## Limits\nDefaults: max_file_size = 10 MiB, max_total_request_size = 50 MiB. Requests above either limit are rejected with 413.\n\n## Configuration\nBoth values can be overridden per deployment.\n\n(Sample document shown in demo mode.)",
  },
  {
    doc_id: "sample-confluence-runbook",
    title: "Runbook: Deploy / Upgrade / Roll Back perf-canary (Prod)",
    source_type: "confluence",
    group: "engineering",
    keywords: /perf-canary|runbook|roll ?back|canary/i,
    answer:
      "The perf-canary runbook covers how to deploy, upgrade, roll back and safely disable the service across regions [1]. perf-canary is a lightweight, always-on synthetic workload [1].",
    snippet:
      "This runbook describes the operational procedures to deploy, upgrade, roll back, and safely disable the perf-canary service across regions.",
    content:
      "## Purpose\nThis runbook describes the operational procedures to deploy, upgrade, roll back, and safely disable the perf-canary service across regions.\n\nperf-canary is a lightweight, always-on synthetic workload.\n\n(Sample document shown in demo mode.)",
  },
  {
    doc_id: "sample-hubspot-renewal",
    title: "Renewal notes: enterprise onboarding account",
    source_type: "hubspot",
    group: "sales",
    keywords: /renewal|onboarding|account|deal/i,
    answer:
      "The account's renewal notes say onboarding is coordinated with third-party vendors, and the next review is scheduled before the renewal date [1].",
    snippet:
      "Onboarding is being coordinated with third-party vendors. Next review is scheduled ahead of the renewal date.",
    content:
      "Onboarding is being coordinated with third-party vendors. Next review is scheduled ahead of the renewal date.\n\n(Sample document shown in demo mode.)",
  },
];

// Document counts per source in the real subset (data/subset/manifest.json).
const sources: SourceCount[] = [
  { source_type: "slack", documents: 1864 },
  { source_type: "gmail", documents: 903 },
  { source_type: "linear", documents: 412 },
  { source_type: "confluence", documents: 392 },
  { source_type: "google_drive", documents: 356 },
  { source_type: "jira", documents: 302 },
  { source_type: "hubspot", documents: 270 },
  { source_type: "github", documents: 261 },
  { source_type: "fireflies", documents: 239 },
];

const jobs = new Map<string, { job: IngestionJob; startedAt: number }>();
const DOCS_PER_SECOND = 450;

const groupsOf = (userId: string) => users.find((u) => u.id === userId)?.groups ?? [];

const noKey = { key_set: false, key_source: "", key_hint: "" } as const;
const llm: LlmSettings = {
  provider: "",
  model: "",
  ready: false,
  providers: [
    {
      id: "claude",
      label: "Claude",
      key_env: "ANTHROPIC_API_KEY",
      suggested_models: ["claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"],
      ...noKey,
    },
    { id: "openai", label: "OpenAI", key_env: "OPENAI_API_KEY", suggested_models: [], ...noKey },
    { id: "groq", label: "Groq", key_env: "GROQ_API_KEY", suggested_models: [], ...noKey },
  ],
};

export const mockApi: Api = {
  async listUsers() {
    await sleep(150);
    return users;
  },

  async search(userId, question) {
    await sleep(700);
    const timings_ms = { retrieval: 42, rerank: 118, generation: 512, total: 672 };
    const readable = docs.filter((d) => groupsOf(userId).includes(d.group));
    const hit = readable.find((d) => d.keywords.test(question));
    if (!hit) {
      return {
        answer: "I couldn't find an answer to this in the documents you have access to.",
        refused: true,
        citations: [],
        timings_ms: { retrieval: 42, rerank: 118, generation: 0, total: 160 },
      };
    }
    const citation: Citation = {
      marker: 1,
      chunk_id: `${hit.doc_id}:0`,
      doc_id: hit.doc_id,
      title: hit.title,
      source_type: hit.source_type,
      snippet: hit.snippet,
    };
    return {
      answer: hit.answer,
      refused: false,
      citations: [citation],
      timings_ms,
      model: "Sample answer",
    };
  },

  async getDocument(userId, docId) {
    await sleep(200);
    const doc = docs.find((d) => d.doc_id === docId);
    if (!doc || !groupsOf(userId).includes(doc.group)) throw new Error("Document not found");
    const { doc_id, title, source_type, content } = doc;
    return { doc_id, title, source_type, content };
  },

  async listDocuments(userId, { source, query, offset, limit }) {
    await sleep(150);
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    const matches = docs
      .filter((d) => groupsOf(userId).includes(d.group))
      .filter((d) => !source || d.source_type === source)
      .filter((d) => words.every((w) => d.title.toLowerCase().includes(w)))
      .map(({ doc_id, title, source_type, content }) => ({
        doc_id,
        title,
        source_type,
        chars: content.length,
      }));
    return { total: matches.length, documents: matches.slice(offset, offset + limit) };
  },

  async listSources() {
    await sleep(150);
    return sources;
  },

  async startIngestion(sourceTypes) {
    await sleep(200);
    const total = sources
      .filter((s) => sourceTypes.includes(s.source_type))
      .reduce((sum, s) => sum + s.documents, 0);
    const job: IngestionJob = {
      id: `job-${jobs.size + 1}`,
      status: "running",
      source_types: sourceTypes,
      total,
      processed: 0,
      chunks: 0,
      failed: 0,
    };
    jobs.set(job.id, { job, startedAt: Date.now() });
    return { ...job };
  },

  async getIngestionJob(id) {
    await sleep(100);
    const entry = jobs.get(id);
    if (!entry) throw new Error("Job not found");
    const elapsed = (Date.now() - entry.startedAt) / 1000;
    const processed = Math.min(entry.job.total, Math.floor(elapsed * DOCS_PER_SECOND));
    entry.job = {
      ...entry.job,
      processed,
      chunks: processed * 4,
      status: processed >= entry.job.total ? "completed" : "running",
    };
    return { ...entry.job };
  },

  // No invented metrics: the table stays empty until real evaluation runs exist.
  // In demo mode nothing is sent anywhere: the key is only counted, then dropped.
  async getLlm() {
    return structuredClone(llm);
  },
  async setLlm(_userId, { provider, model, apiKey }) {
    const chosen = llm.providers.find((p) => p.id === provider);
    if (!chosen) throw new Error("Unknown provider.");
    if (apiKey) Object.assign(chosen, { key_set: true, key_source: "entered", key_hint: "demo" });
    if (!chosen.key_set) throw new Error("Enter an API key for this provider.");
    Object.assign(llm, { provider, model, ready: true });
    return structuredClone(llm);
  },
  async listLlmModels(_userId, provider) {
    await sleep(300);
    return llm.providers.find((p) => p.id === provider)?.suggested_models ?? [];
  },
  async forgetLlmKey(_userId, provider) {
    const chosen = llm.providers.find((p) => p.id === provider);
    if (chosen) Object.assign(chosen, { key_set: false, key_source: "", key_hint: "" });
    llm.ready = llm.ready && llm.provider !== provider;
    return structuredClone(llm);
  },

  async listEvalResults() {
    await sleep(150);
    return [];
  },
};

export const sampleQuestions = [
  "What are the default upload size limits on the OpenAI-compatible endpoints?",
  "What does the perf-canary runbook cover?",
  "What do the renewal notes say about the onboarding account?",
];
