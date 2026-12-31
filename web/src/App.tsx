import { useEffect, useState } from "react";
import { api, mockAll, mockSearch, type User } from "./api";
import BrowsePage from "./pages/BrowsePage";
import EvaluationPage from "./pages/EvaluationPage";
import IngestionPage from "./pages/IngestionPage";
import { ErrorNote, inputClass } from "./components/ui";
import SearchPage from "./pages/SearchPage";

type Page = "search" | "browse" | "ingestion" | "evaluation";

const pages: { id: Page; label: string }[] = [
  { id: "search", label: "Search" },
  { id: "browse", label: "Browse" },
  { id: "ingestion", label: "Ingestion" },
  { id: "evaluation", label: "Evaluation" },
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
        <div className="bg-zinc-900 px-4 py-1.5 text-center text-xs font-medium text-zinc-200">
          {mockAll
            ? "Demo mode: answers and progress are sample data, not from the search service."
            : "Demo mode: answers are sample data. Ingestion is real."}
        </div>
      )}

      <header className="sticky top-0 z-20 border-b border-zinc-200/80 bg-white/85 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-8 px-6">
          <div className="flex items-center gap-2.5 py-3.5">
            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-zinc-900 text-white">
              <svg viewBox="0 0 16 16" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                <circle cx="7" cy="7" r="4.25" />
                <path d="M10.25 10.25L13.5 13.5" />
              </svg>
            </span>
            <span className="text-[15px] font-semibold tracking-tight text-zinc-900">
              Enterprise RAG
            </span>
          </div>

          <nav className="flex self-stretch" aria-label="Main">
            {pages.map((p) => (
              <button
                key={p.id}
                onClick={() => setPage(p.id)}
                aria-current={page === p.id ? "page" : undefined}
                className={`relative px-3.5 text-sm font-medium transition ${
                  page === p.id ? "text-zinc-900" : "text-zinc-500 hover:text-zinc-900"
                }`}
              >
                {p.label}
                {page === p.id && (
                  <span className="absolute inset-x-3.5 -bottom-px h-0.5 rounded-full bg-zinc-900" />
                )}
              </button>
            ))}
          </nav>

          <label className="ml-auto flex items-center gap-2.5 py-2.5 text-sm text-zinc-500">
            Searching as
            <select
              value={userId}
              onChange={(e) => setUserId(e.target.value)}
              className={`${inputClass} py-1.5 pr-8 font-medium`}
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
      </main>
    </div>
  );
}
