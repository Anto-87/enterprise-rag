import { type FormEvent, useEffect, useState } from "react";
import {
  api,
  type Citation,
  type DocumentDetail,
  type SearchResponse,
  type User,
  mockSearch,
} from "../api";
import { sampleQuestions } from "../api/mock";
import SourceBadge from "../components/SourceBadge";

export default function SearchPage({ user }: { user: User }) {
  const [question, setQuestion] = useState("");
  const [asked, setAsked] = useState("");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<SearchResponse | null>(null);
  const [error, setError] = useState("");
  const [openDoc, setOpenDoc] = useState<Citation | null>(null);

  async function run(q: string) {
    const text = q.trim();
    if (!text || loading) return;
    setQuestion(text);
    setAsked(text);
    setLoading(true);
    setError("");
    setResult(null);
    setOpenDoc(null);
    try {
      setResult(await api.search(user.id, text));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void run(question);
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
      <section>
        <form onSubmit={onSubmit} className="flex gap-2">
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask a question about company knowledge"
            aria-label="Question"
            className="min-w-0 flex-1 rounded-lg border border-zinc-300 bg-white px-4 py-3 text-base shadow-sm focus:border-zinc-500 focus:outline-none focus:ring-2 focus:ring-zinc-200"
          />
          <button
            type="submit"
            disabled={loading || !question.trim()}
            className="rounded-lg bg-zinc-900 px-5 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-zinc-700 disabled:cursor-not-allowed disabled:bg-zinc-300"
          >
            {loading ? "Searching" : "Search"}
          </button>
        </form>

        <p className="mt-2 text-sm text-zinc-500">
          {mockSearch ? (
            <>
              Results are limited to documents the {user.groups.join(", ")}{" "}
              {user.groups.length === 1 ? "group" : "groups"} can read.
            </>
          ) : (
            "Access groups are not applied yet: every user sees the same results."
          )}
        </p>

        {!asked && mockSearch && (
          <div className="mt-8">
            <h2 className="text-sm font-medium text-zinc-600">Try a sample question</h2>
            <ul className="mt-2 space-y-2">
              {sampleQuestions.map((q) => (
                <li key={q}>
                  <button
                    onClick={() => void run(q)}
                    className="w-full rounded-lg border border-zinc-200 bg-white px-4 py-2.5 text-left text-sm text-zinc-700 transition hover:border-zinc-400 hover:bg-zinc-100"
                  >
                    {q}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}

        {loading && (
          <div className="mt-8 animate-pulse space-y-3" aria-label="Searching">
            <div className="h-4 w-3/4 rounded bg-zinc-200" />
            <div className="h-4 w-full rounded bg-zinc-200" />
            <div className="h-4 w-2/3 rounded bg-zinc-200" />
          </div>
        )}

        {error && (
          <p className="mt-8 rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
            Search failed: {error}
          </p>
        )}

        {result && (
          <article className="mt-8">
            <h2 className="text-sm font-medium text-zinc-500">{asked}</h2>
            <div
              className={`mt-2 rounded-lg border p-5 text-base leading-relaxed shadow-sm ${
                result.refused
                  ? "border-zinc-200 bg-zinc-100 text-zinc-700"
                  : "border-zinc-200 bg-white"
              }`}
            >
              <AnswerText
                text={result.answer}
                citations={result.citations}
                onOpen={setOpenDoc}
              />
            </div>

            {result.citations.length > 0 && (
              <>
                <h3 className="mt-6 text-sm font-medium text-zinc-600">Sources</h3>
                <ul className="mt-2 space-y-2">
                  {result.citations.map((c) => (
                    <li key={c.chunk_id}>
                      <button
                        onClick={() => setOpenDoc(c)}
                        className={`w-full rounded-lg border bg-white px-4 py-3 text-left transition hover:border-zinc-400 ${
                          openDoc?.chunk_id === c.chunk_id
                            ? "border-zinc-500 ring-2 ring-zinc-200"
                            : "border-zinc-200"
                        }`}
                      >
                        <div className="flex items-center gap-2">
                          <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded bg-zinc-900 text-xs font-semibold text-white">
                            {c.marker}
                          </span>
                          <span className="truncate text-sm font-medium">{c.title}</span>
                          <SourceBadge source={c.source_type} />
                        </div>
                        <p className="mt-1.5 line-clamp-2 text-sm text-zinc-600">{c.snippet}</p>
                      </button>
                    </li>
                  ))}
                </ul>
              </>
            )}

            <Timings timings={result.timings_ms} />
          </article>
        )}
      </section>

      <aside className="lg:sticky lg:top-6 lg:self-start">
        {openDoc ? (
          <DocumentPanel
            key={openDoc.doc_id}
            userId={user.id}
            citation={openDoc}
            onClose={() => setOpenDoc(null)}
          />
        ) : (
          <div className="rounded-lg border border-dashed border-zinc-300 p-5 text-sm text-zinc-500">
            Select a source to read the original document here.
          </div>
        )}
      </aside>
    </div>
  );
}

function AnswerText({
  text,
  citations,
  onOpen,
}: {
  text: string;
  citations: Citation[];
  onOpen: (c: Citation) => void;
}) {
  // Turn each [n] in the answer into a button that opens its source.
  const parts = text.split(/(\[\d+\])/g);
  return (
    <p>
      {parts.map((part, i) => {
        const match = /^\[(\d+)\]$/.exec(part);
        const citation = match && citations.find((c) => c.marker === Number(match[1]));
        if (!citation) return <span key={i}>{part}</span>;
        return (
          <button
            key={i}
            onClick={() => onOpen(citation)}
            title={citation.title}
            aria-label={`Open source ${citation.marker}: ${citation.title}`}
            className="mx-0.5 inline-flex h-5 min-w-5 items-center justify-center rounded bg-zinc-200 px-1 align-text-top text-xs font-semibold text-zinc-800 hover:bg-zinc-300"
          >
            {citation.marker}
          </button>
        );
      })}
    </p>
  );
}

function Timings({ timings }: { timings: Record<string, number> }) {
  const { total, ...stages } = timings;
  return (
    <p className="mt-6 text-xs text-zinc-500">
      {total !== undefined && <span className="font-medium">{total} ms total</span>}
      {Object.entries(stages).map(([stage, ms]) => (
        <span key={stage}>
          {" · "}
          {stage} {ms} ms
        </span>
      ))}
    </p>
  );
}

function DocumentPanel({
  userId,
  citation,
  onClose,
}: {
  userId: string;
  citation: Citation;
  onClose: () => void;
}) {
  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let current = true;
    api
      .getDocument(userId, citation.doc_id)
      .then((d) => current && setDoc(d))
      .catch((e: Error) => current && setError(e.message));
    return () => {
      current = false;
    };
  }, [userId, citation.doc_id]);

  return (
    <div className="rounded-lg border border-zinc-200 bg-white shadow-sm">
      <div className="flex items-start gap-3 border-b border-zinc-200 p-4">
        <div className="min-w-0 flex-1">
          <SourceBadge source={citation.source_type} />
          <h3 className="mt-1.5 text-sm font-semibold leading-snug">{citation.title}</h3>
        </div>
        <button
          onClick={onClose}
          aria-label="Close document"
          className="rounded p-1 text-zinc-500 hover:bg-zinc-100 hover:text-zinc-900"
        >
          ✕
        </button>
      </div>
      <div className="max-h-[60vh] overflow-y-auto p-4 text-sm leading-relaxed text-zinc-700">
        {error && <p className="text-red-700">Could not load the document: {error}</p>}
        {!doc && !error && <p className="text-zinc-500">Loading document</p>}
        {doc && <pre className="whitespace-pre-wrap font-sans">{doc.content}</pre>}
      </div>
    </div>
  );
}
