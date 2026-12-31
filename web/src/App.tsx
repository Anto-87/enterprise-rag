import { useEffect, useState } from "react";
import { api, mockAll, mockSearch, type User } from "./api";
import BrowsePage from "./pages/BrowsePage";
import EvaluationPage from "./pages/EvaluationPage";
import IngestionPage from "./pages/IngestionPage";
import ModelPage from "./pages/ModelPage";
import { ErrorNote } from "./components/ui";
import SearchPage from "./pages/SearchPage";

type Page = "search" | "browse" | "ingestion" | "evaluation" | "model";

// `icon` is the path of a 16 by 16 line drawing.
const pages: { id: Page; label: string; icon: string }[] = [
  { id: "search", label: "Search", icon: "M7 11.5a4.5 4.5 0 1 0 0-9 4.5 4.5 0 0 0 0 9ZM10.5 10.5 14 14" },
  { id: "browse", label: "Browse", icon: "M2.5 4h11M2.5 8h11M2.5 12h7" },
  { id: "ingestion", label: "Ingestion", icon: "M8 2v8M4.75 7 8 10.25 11.25 7M2.5 13.5h11" },
  { id: "evaluation", label: "Evaluation", icon: "M3 13.5V9M8 13.5V2.5M13 13.5V6" },
  {
    id: "model",
    label: "Model",
    icon: "M8 2l1.4 3.6L13 7l-3.6 1.4L8 12 6.6 8.4 3 7l3.6-1.4L8 2ZM12.5 11v3M11 12.5h3",
  },
];

export default function App() {
  const [page, setPage] = useState<Page>("search");
  const [users, setUsers] = useState<User[]>([]);
  const [userId, setUserId] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api
      .listUsers()
      .then((list) => {
        setUsers(list);
        setUserId(list[0]?.id ?? "");
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  const user = users.find((u) => u.id === userId);

  return (
    <div className="min-h-screen">
      {mockSearch && (
        <div className="bg-zinc-800 px-4 py-1.5 text-center text-xs font-medium text-zinc-200">
          {mockAll
            ? "Demo mode: answers and progress are sample data, not from the search service."
            : "Demo mode: answers are sample data. Ingestion is real."}
        </div>
      )}

      <header className="sticky top-0 z-20 bg-zinc-900 shadow-[0_1px_0_rgb(255_255_255/0.06)_inset,0_8px_24px_-16px_rgb(0_0_0/0.5)]">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-8 gap-y-1 px-6 py-2.5">
          <div className="flex items-center gap-2.5">
            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-white text-zinc-900">
              <svg viewBox="0 0 16 16" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                <circle cx="7" cy="7" r="4.25" />
                <path d="M10.25 10.25L13.5 13.5" />
              </svg>
            </span>
            <span className="text-[15px] font-semibold tracking-tight text-white">
              Enterprise RAG
            </span>
          </div>

          <nav className="flex flex-wrap gap-1" aria-label="Main">
            {pages.map((p) => {
              const current = page === p.id;
              return (
                <button
                  key={p.id}
                  onClick={() => setPage(p.id)}
                  aria-current={current ? "page" : undefined}
                  className={`flex items-center gap-2 rounded-lg px-3 py-1.5 text-sm font-medium transition ${
                    current
                      ? "bg-white text-zinc-900 shadow-sm"
                      : "text-zinc-400 hover:bg-white/10 hover:text-white"
                  }`}
                >
                  <svg
                    viewBox="0 0 16 16"
                    aria-hidden="true"
                    className={`h-4 w-4 ${current ? "text-zinc-900" : "text-zinc-500"}`}
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.5"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  >
                    <path d={p.icon} />
                  </svg>
                  {p.label}
                </button>
              );
            })}
          </nav>

          <label className="ml-auto flex items-center gap-2.5 text-sm text-zinc-400">
            Searching as
            <select
              value={userId}
              onChange={(e) => setUserId(e.target.value)}
              className="rounded-lg border border-white/10 bg-white/10 py-1.5 pl-3 pr-8 text-sm font-medium text-white transition [color-scheme:dark] hover:bg-white/15 focus:border-white/30 focus:outline-none focus:ring-4 focus:ring-white/10"
            >
              {users.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name}
                </option>
              ))}
            </select>
          </label>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-6 py-10">
        {error && (
          <div className="mb-6">
            <ErrorNote>Could not load users: {error}</ErrorNote>
          </div>
        )}
        {page === "search" && user && <SearchPage key={user.id} user={user} />}
        {page === "browse" && user && <BrowsePage key={user.id} user={user} />}
        {page === "ingestion" && <IngestionPage />}
        {page === "evaluation" && <EvaluationPage />}
        {page === "model" && user && <ModelPage user={user} />}
      </main>
    </div>
  );
}
