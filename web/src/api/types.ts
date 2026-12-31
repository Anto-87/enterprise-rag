// The contract between this UI and the Go API. The Go service implements
// these endpoints; the mock in ./mock.ts implements the same interface.

export interface User {
  id: string;
  name: string;
  groups: string[];
}

export interface Citation {
  marker: number; // the [n] used in the answer text
  chunk_id: string;
  doc_id: string;
  title: string;
  source_type: string;
  snippet: string;
}

export interface SearchResponse {
  answer: string;
  refused: boolean;
  citations: Citation[];
  timings_ms: Record<string, number>;
  /** What wrote the answer, for example "Groq · llama-3.3". Empty when no model is set up. */
  model?: string;
}

export interface DocumentDetail {
  doc_id: string;
  title: string;
  source_type: string;
  content: string;
}

export interface DocumentSummary {
  doc_id: string;
  title: string;
  source_type: string;
  chars: number; // length of the content
}

export interface DocumentPage {
  total: number; // documents matching the filter, across all pages
  documents: DocumentSummary[];
}

export interface DocumentFilter {
  source: string; // "" for all sources
  query: string; // words that must be in the title
  offset: number;
  limit: number;
}

export interface SourceCount {
  source_type: string;
  documents: number;
}

export type JobStatus = "queued" | "running" | "completed" | "failed";

export interface IngestionJob {
  id: string;
  status: JobStatus;
  source_types: string[];
  total: number;
  processed: number;
  chunks: number;
  failed: number;
  error?: string;
}

export interface EvalRow {
  config: string;
  recall_at_5: number;
  precision_at_5: number;
  mrr: number;
  factuality: number | null;
  p50_ms: number;
  p95_ms: number;
  chosen: boolean;
}

export interface LlmProvider {
  id: string; // "claude" | "openai" | "groq"
  label: string;
  key_env: string; // the environment variable that can hold the key
  suggested_models: string[];
  key_set: boolean;
  key_source: "" | "entered" | "environment";
  key_hint: string; // the last four characters, to recognise the key by
}

/** The API key is write-only: it can be sent, but is never returned. */
export interface LlmSettings {
  provider: string; // "" until one is chosen
  model: string;
  ready: boolean; // a provider, a model and a key are all set
  providers: LlmProvider[];
}

export interface LlmUpdate {
  provider: string;
  model: string;
  apiKey: string; // "" keeps the key already held
}

export interface Api {
  /** GET /api/llm */
  getLlm(userId: string): Promise<LlmSettings>;
  /** PUT /api/llm */
  setLlm(userId: string, update: LlmUpdate): Promise<LlmSettings>;
  /** POST /api/llm/models */
  listLlmModels(userId: string, provider: string, apiKey: string): Promise<string[]>;
  /** DELETE /api/llm/keys/{provider} */
  forgetLlmKey(userId: string, provider: string): Promise<LlmSettings>;
  /** GET /api/users */
  listUsers(): Promise<User[]>;
  /** POST /api/search */
  search(userId: string, question: string): Promise<SearchResponse>;
  /** GET /api/documents/{id} */
  getDocument(userId: string, docId: string): Promise<DocumentDetail>;
  /** GET /api/documents?source=&q=&offset=&limit= */
  listDocuments(userId: string, filter: DocumentFilter): Promise<DocumentPage>;
  /** GET /api/ingestion/sources */
  listSources(): Promise<SourceCount[]>;
  /** POST /api/ingestion/jobs */
  startIngestion(sourceTypes: string[]): Promise<IngestionJob>;
  /** GET /api/ingestion/jobs/{id} */
  getIngestionJob(id: string): Promise<IngestionJob>;
  /** GET /api/eval/results */
  listEvalResults(): Promise<EvalRow[]>;
}
