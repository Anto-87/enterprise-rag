import { useEffect, useState } from "react";
import {
  api,
  type DocumentPage,
  type DocumentSummary,
  type SourceCount,
  type User,
} from "../api";
import DocumentPanel from "../components/DocumentPanel";
import SourceBadge, { sourceLabel } from "../components/SourceBadge";
import { prettyTitle, readingTime } from "../components/format";
import {
  Card,
  EmptyState,
  PageHeader,
  Skeleton,
  formatCount,
  inputClass,
  secondaryButton,
} from "../components/ui";

const PAGE_SIZE = 50;

export default function BrowsePage({ user }: { user: User }) {
  const [sources, setSources] = useState<SourceCount[]>([]);
  const [source, setSource] = useState("");
  const [text, setText] = useState(""); // what is typed
  const [query, setQuery] = useState(""); // what is searched, a moment later
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<DocumentPage | null>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<DocumentSummary | null>(null);

  useEffect(() => {
    api.listSources().then(setSources).catch(() => setSources([]));
  }, []);

  // Wait until typing pauses before asking the server.
  useEffect(() => {
    const timer = setTimeout(() => {
      setQuery(text.trim());
      setOffset(0);
    }, 300);
    return () => clearTimeout(timer);
  }, [text]);

  useEffect(() => {
    let current = true;
    setError("");
    api
      .listDocuments(user.id, { source, query, offset, limit: PAGE_SIZE })
      .then((p) => current && setPage(p))
      .catch((e: Error) => current && setError(e.message));
    return () => {
      current = false;
    };
  }, [user.id, source, query, offset]);

  const total = page?.total ?? 0;
  const first = total === 0 ? 0 : offset + 1;
  const last = Math.min(offset + PAGE_SIZE, total);

  return (
    <>
      <PageHeader
        title="Browse"
        description="Every document that search can find. Select one to read it as it was indexed, with personal data removed."
      />

      <div className="grid gap-8 lg:grid-cols-[minmax(0,11fr)_minmax(0,9fr)]">
        <Card className="min-w-0 overflow-hidden">
          <div className="flex flex-wrap gap-3 border-b border-zinc-100 p-4">
            <select
              value={source}
              aria-label="Source"
              onChange={(e) => {
                setSource(e.target.value);
                setOffset(0);
              }}
              className={`${inputClass} pr-8 font-medium`}
            >
              <option value="">All sources</option>
              {sources.map((s) => (
                <option key={s.source_type} value={s.source_type}>
                  {sourceLabel(s.source_type)} ({formatCount(s.documents)})
                </option>
              ))}
            </select>
            <input
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Filter by words in the title"
              aria-label="Filter by words in the title"
              maxLength={200}
              className={`${inputClass} min-w-48 flex-1`}
            />
          </div>

          {error && <p className="p-5 text-sm text-red-700">Could not load documents: {error}</p>}
          {!page && !error && (
            <div className="p-5">
              <span className="sr-only">Loading documents</span>
              <Skeleton lines={5} />
            </div>
          )}

          {page && !error && total === 0 && (
            <EmptyState title="No documents found">
              {query || source
                ? "Try fewer words or another source."
                : "Nothing is indexed yet. Run an ingestion first."}
            </EmptyState>
          )}

          {page && !error && total > 0 && (
            <>
              <div className="flex gap-4 border-b border-zinc-100 bg-zinc-50/60 px-5 py-2 text-xs font-medium text-zinc-500">
                <span className="flex-1">Title</span>
                <span className="hidden w-20 text-right sm:block">Length</span>
                <span className="w-28">Source</span>
              </div>
              <ul className="divide-y divide-zinc-100">
                {page.documents.map((d) => {
                  const selected = open?.doc_id === d.doc_id;
                  return (
                    <li key={d.doc_id}>
                      <button
                        onClick={() => setOpen(d)}
                        aria-pressed={selected}
                        className={`relative flex w-full items-center gap-4 px-5 py-3 text-left transition ${
                          selected ? "bg-zinc-100" : "hover:bg-zinc-50"
                        }`}
                      >
                        {selected && (
                          <span className="absolute inset-y-0 left-0 w-0.5 bg-zinc-900" />
                        )}
                        <span className="min-w-0 flex-1 truncate text-sm font-medium text-zinc-800">
                          {prettyTitle(d.title, d.source_type)}
                        </span>
                        <span
                          className="hidden w-20 shrink-0 text-right text-xs tabular-nums text-zinc-500 sm:block"
                          title={`${formatCount(d.chars)} characters`}
                        >
                          {readingTime(d.chars)}
                        </span>
                        <span className="w-28 shrink-0">
                          <SourceBadge source={d.source_type} />
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
              <div className="flex items-center justify-between border-t border-zinc-100 px-5 py-3 text-sm text-zinc-500">
                <span className="tabular-nums">
                  <span className="font-medium text-zinc-800">
                    {formatCount(first)}–{formatCount(last)}
                  </span>{" "}
                  of {formatCount(total)}
                </span>
                <span className="flex gap-2">
                  <button
                    className={secondaryButton}
                    disabled={offset === 0}
                    onClick={() => setOffset(offset - PAGE_SIZE)}
                  >
                    Previous
                  </button>
                  <button
                    className={secondaryButton}
                    disabled={last >= total}
                    onClick={() => setOffset(offset + PAGE_SIZE)}
                  >
                    Next
                  </button>
                </span>
              </div>
            </>
          )}
        </Card>

        <aside className="min-w-0 lg:sticky lg:top-20 lg:self-start">
          {open ? (
            <DocumentPanel
              key={open.doc_id}
              userId={user.id}
              doc={open}
              onClose={() => setOpen(null)}
            />
          ) : (
            <div className="rounded-xl border border-dashed border-zinc-300 px-6 py-12 text-center text-sm text-zinc-500">
              Select a document to read it here.
            </div>
          )}
        </aside>
      </div>
    </>
  );
}
