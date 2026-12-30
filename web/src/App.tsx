import { useEffect, useState } from "react";
import { api, mockAll, mockSearch, type User } from "./api";
import EvaluationPage from "./pages/EvaluationPage";
import IngestionPage from "./pages/IngestionPage";
import SearchPage from "./pages/SearchPage";

type Page = "search" | "ingestion" | "evaluation";

const pages: { id: Page; label: string }[] = [
  { id: "search", label: "Search" },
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
        <div className="bg-zinc-800 px-4 py-1.5 text-center text-sm text-zinc-100">
          {mockAll
            ? "Demo mode: answers and progress are sample data, not from the search service."
            : "Demo mode: answers are sample data. Ingestion is real."}
        </div>
      )}

      <header className="border-b border-zinc-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-8 gap-y-3 px-6 py-3">
          <div className="text-lg font-semibold tracking-tight text-zinc-900">Enterprise RAG</div>

          <nav className="flex gap-1" aria-label="Main">
            {pages.map((p) => (
              <button
                key={p.id}
                onClick={() => setPage(p.id)}
                aria-current={page === p.id ? "page" : undefined}
                className={`rounded-md px-3 py-1.5 text-sm font-medium transition ${
                  page === p.id
                    ? "bg-zinc-100 text-zinc-900"
                    : "text-zinc-500 hover:text-zinc-900"
                }`}
              >
                {p.label}
              </button>
            ))}
          </nav>

          <label className="ml-auto flex items-center gap-2 text-sm text-zinc-600">
            Searching as
            <select
              value={userId}
              onChange={(e) => setUserId(e.target.value)}
              className="rounded-md border border-zinc-300 bg-white px-2 py-1.5 text-sm text-zinc-900 focus:border-zinc-500 focus:outline-none focus:ring-2 focus:ring-zinc-200"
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

      <main className="mx-auto max-w-6xl px-6 py-8">
        {error && (
          <p className="mb-6 rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
            Could not load users: {error}
          </p>
        )}
        {page === "search" && user && <SearchPage key={user.id} user={user} />}
        {page === "ingestion" && <IngestionPage />}
        {page === "evaluation" && <EvaluationPage />}
      </main>
    </div>
  );
}
