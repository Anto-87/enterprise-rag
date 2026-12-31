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

export interface Api {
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
