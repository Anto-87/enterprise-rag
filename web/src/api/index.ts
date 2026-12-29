import { httpApi } from "./client";
import { mockApi } from "./mock";
import type { Api } from "./types";

// Sample data unless VITE_USE_MOCK=false. Flip it once the Go API is running.
export const usingMock = import.meta.env.VITE_USE_MOCK !== "false";
export const api: Api = usingMock ? mockApi : httpApi;

export type * from "./types";
