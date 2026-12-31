import { type FormEvent, useState } from "react";
import {
  api,
  type Citation,
  type SearchResponse,
  type User,
  mockSearch,
} from "../api";
import { sampleQuestions } from "../api/mock";
import DocumentPanel from "../components/DocumentPanel";
import SourceBadge from "../components/SourceBadge";
import { prettyTitle } from "../components/format";
import { Card, ErrorNote, Skeleton, formatMs } from "../components/ui";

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

  const searchBox = (
    <form onSubmit={onSubmit} className="relative">
      <svg
        viewBox="0 0 20 20"
        aria-hidden="true"
        className="pointer-events-none absolute left-4 top-1/2 h-5 w-5 -translate-y-1/2 text-zinc-400"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
      >
        <circle cx="9" cy="9" r="5.5" />
        <path d="M13.25 13.25L17 17" />
      </svg>
      <input
        value={question}
        onChange={(e) => setQuestion(e.target.value)}
        placeholder="Ask a question about company knowledge"
        aria-label="Question"
        className="w-full rounded-xl border border-zinc-200 bg-white py-3.5 pl-12 pr-28 text-base shadow-card transition placeholder:text-zinc-400 hover:border-zinc-300 focus:border-zinc-400 focus:outline-none focus:ring-4 focus:ring-zinc-900/5"
      />
      <button
        type="submit"
        disabled={loading || !question.trim()}
        className="absolute right-2 top-1/2 -translate-y-1/2 rounded-lg bg-zinc-900 px-4 py-2 text-sm font-semibold text-white transition hover:bg-zinc-700 disabled:cursor-not-allowed disabled:bg-zinc-200 disabled:text-zinc-400"
      >
        {loading ? "Searching" : "Search"}
      </button>
    </form>
  );

  const accessNote = (
    <p className="mt-3 text-xs text-zinc-500">
      {mockSearch ? (
        <>
          Results are limited to documents the {user.groups.join(", ")}{" "}
          {user.groups.length === 1 ? "group" : "groups"} can read.
        </>
      ) : (
        "Access groups are not applied yet: every user sees the same results."
      )}
    </p>
  );

  // Before the first question: one centred search box.
  if (!asked) {
    return (
      <div className="mx-auto max-w-2xl pt-[10vh] text-center">
        <h1 className="text-3xl font-semibold tracking-tight text-zinc-900">
          Search company knowledge
        </h1>
        <p className="mx-auto mt-3 max-w-lg text-[15px] leading-relaxed text-zinc-500">
          Ask in plain language. Answers come from Slack, Gmail, Jira, Confluence and five other
          sources, each with a link back to the original document.
        </p>
        <div className="mt-8 text-left">{searchBox}</div>
        {accessNote}

        {mockSearch && (
          <div className="mt-10 text-left">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-zinc-500">
              Try a sample question
            </h2>
            <ul className="mt-3 space-y-2">
              {sampleQuestions.map((q) => (
                <li key={q}>
                  <button
                    onClick={() => void run(q)}
                    className="w-full rounded-lg bg-white px-4 py-2.5 text-left text-sm text-zinc-700 shadow-card transition hover:bg-zinc-50 hover:text-zinc-900"
                  >
                    {q}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="grid gap-8 lg:grid-cols-[minmax(0,11fr)_minmax(0,9fr)]">
      <section className="min-w-0">
        {searchBox}
        {accessNote}

        {loading && (
          <Card className="mt-8 p-6">
            <span className="sr-only">Searching</span>
            <Skeleton lines={4} />
          </Card>
        )}

        {error && (
          <div className="mt-8">
            <ErrorNote>Search failed: {error}</ErrorNote>
          </div>
        )}

        {result && (
          <article className="mt-8">
            <h2 className="text-xl font-semibold leading-snug tracking-tight text-zinc-900">
              {asked}
            </h2>

            <Card className={`mt-4 p-5 ${result.refused ? "bg-zinc-100" : ""}`}>
              <div className="text-xs font-semibold uppercase tracking-wider text-zinc-500">
                Answer
              </div>
              <div className="mt-2 text-[15px] leading-7 text-zinc-800">
                <AnswerText
                  text={result.answer}
                  citations={result.citations}
                  onOpen={setOpenDoc}
                />
              </div>
            </Card>

            {result.citations.length > 0 && (
              <>
                <h3 className="mt-8 flex items-baseline gap-2 text-xs font-semibold uppercase tracking-wider text-zinc-500">
                  Sources
                  <span className="font-medium normal-case tracking-normal text-zinc-400">
                    {result.citations.length} documents
                  </span>
                </h3>
                <ul className="mt-3 space-y-2.5">
                  {result.citations.map((c) => {
                    const open = openDoc?.chunk_id === c.chunk_id;
                    return (
                      <li key={c.chunk_id}>
                        <button
                          onClick={() => setOpenDoc(c)}
                          aria-pressed={open}
                          className={`flex w-full gap-3.5 rounded-xl bg-white px-4 py-3.5 text-left transition ${
                            open
                              ? "shadow-raised ring-1 ring-zinc-900"
                              : "shadow-card hover:shadow-raised"
                          }`}
                        >
                          <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-zinc-900 text-xs font-semibold tabular-nums text-white">
                            {c.marker}
                          </span>
                          <span className="min-w-0 flex-1">
                            <span className="flex items-center gap-2.5">
                              <span className="truncate text-sm font-semibold text-zinc-900">
                                {prettyTitle(c.title, c.source_type)}
                              </span>
                              <SourceBadge source={c.source_type} />
                            </span>
                            <span className="mt-1 line-clamp-2 text-sm leading-relaxed text-zinc-500">
                              {tidySnippet(c.snippet)}
                            </span>
                          </span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </>
            )}

            <Timings timings={result.timings_ms} />
          </article>
        )}
      </section>

      <aside className="min-w-0 lg:sticky lg:top-20 lg:self-start">
        {openDoc ? (
          <DocumentPanel
            key={openDoc.doc_id}
            userId={user.id}
            doc={openDoc}
            onClose={() => setOpenDoc(null)}
          />
        ) : (
          <div className="rounded-xl border border-dashed border-zinc-300 px-6 py-12 text-center text-sm text-zinc-500">
            Select a source to read the original document here.
          </div>
        )}
      </aside>
    </div>
  );
}

/** A snippet is a raw piece of the document; flatten it to one clean line. */
const tidySnippet = (snippet: string) =>
  snippet
    .replace(/\\+n/g, " ")
    .replace(/^\[["']/, "")
    .replace(/[`*#>]+/g, "")
    .replace(/\s+/g, " ")
    .trim();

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
            title={prettyTitle(citation.title, citation.source_type)}
            aria-label={`Open source ${citation.marker}: ${citation.title}`}
            className="mx-0.5 inline-flex h-5 min-w-5 items-center justify-center rounded-md bg-zinc-200/80 px-1 align-text-top text-xs font-semibold tabular-nums text-zinc-700 transition hover:bg-zinc-900 hover:text-white"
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
    <dl className="mt-6 flex flex-wrap items-center gap-2 text-xs text-zinc-500">
      {total !== undefined && (
        <div className="flex gap-1.5 rounded-full bg-zinc-900 px-2.5 py-1 text-white">
          <dt>Total</dt>
          <dd className="font-semibold tabular-nums">{formatMs(total)}</dd>
        </div>
      )}
      {Object.entries(stages).map(([stage, ms]) => (
        <div key={stage} className="flex gap-1.5 rounded-full bg-zinc-100 px-2.5 py-1">
          <dt className="capitalize">{stage.replace(/_/g, " ")}</dt>
          <dd className="font-medium tabular-nums text-zinc-700">{formatMs(ms)}</dd>
        </div>
      ))}
    </dl>
  );
}
