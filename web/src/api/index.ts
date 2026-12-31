import { httpApi } from "./client";
import { mockApi } from "./mock";
import type { Api } from "./types";

// VITE_USE_MOCK chooses how much of the UI runs on built-in sample data:
//   "true"   (default) everything; no backend needed
//   "search" only search answers and documents; ingestion, users and
//            evaluation come from the Go API
//   "false"  nothing; everything comes from the Go API
const mode: string = import.meta.env.VITE_USE_MOCK ?? "true";

export const mockSearch = mode !== "false";
export const mockAll = mockSearch && mode !== "search";

export const api: Api = mockAll
  ? mockApi
  : mockSearch
    ? {
      ...httpApi,
      search: mockApi.search,
      getDocument: mockApi.getDocument,
      listDocuments: mockApi.listDocuments,
    }
    : httpApi;

export type * from "./types";
