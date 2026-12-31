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
          Ask in plain language. Answers are written from Slack, Gmail, Jira, Confluence and five
          other sources, and every claim links back to the document it came from.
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

            <AnswerPane result={result} onOpen={setOpenDoc} />

            {result.citations.length > 0 && (
              <>
                <h3 className="mt-8 flex items-baseline gap-2 text-xs font-semibold uppercase tracking-wider text-zinc-500">
                  Sources
                  <span className="font-medium normal-case tracking-normal text-zinc-400">
                    Select one to read the full document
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
                          className={`group relative flex w-full items-start gap-3.5 overflow-hidden rounded-xl px-4 py-3.5 text-left transition ${
                            open
                              ? "bg-zinc-900 shadow-raised"
                              : "bg-white shadow-card hover:-translate-y-px hover:shadow-raised"
                          }`}
                        >
                          <span
                            className={`mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-xs font-semibold tabular-nums ${
                              open ? "bg-white text-zinc-900" : "bg-zinc-900 text-white"
                            }`}
                          >
                            {c.marker}
                          </span>
                          <span className="min-w-0 flex-1">
                            <span className="flex items-center gap-2.5">
                              <span
                                className={`truncate text-sm font-semibold ${
                                  open ? "text-white" : "text-zinc-900"
                                }`}
                              >
                                {prettyTitle(c.title, c.source_type)}
                              </span>
                              <SourceBadge source={c.source_type} />
                            </span>
                            <span
                              className={`mt-1 line-clamp-2 text-sm leading-relaxed ${
                                open ? "text-zinc-300" : "text-zinc-500"
                              }`}
                            >
                              {tidySnippet(c.snippet)}
                            </span>
                          </span>
                          <svg
                            viewBox="0 0 16 16"
                            aria-hidden="true"
                            className={`mt-1 h-4 w-4 shrink-0 transition ${
                              open
                                ? "translate-x-0.5 text-white"
                                : "text-zinc-300 group-hover:translate-x-0.5 group-hover:text-zinc-600"
                            }`}
                            fill="none"
                            stroke="currentColor"
                            strokeWidth="1.75"
                            strokeLinecap="round"
                            strokeLinejoin="round"
                          >
                            <path d="M6 3.5 10.5 8 6 12.5" />
                          </svg>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </>
            )}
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
          <div className="rounded-xl border border-dashed border-zinc-300 px-6 py-14 text-center">
            <span className="mx-auto flex h-10 w-10 items-center justify-center rounded-full bg-zinc-100 text-zinc-400">
              <svg viewBox="0 0 16 16" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
                <path d="M4 2h5.5L12 4.5V14H4V2ZM9.5 2v2.5H12M6 8h4M6 10.5h4" />
              </svg>
            </span>
            <p className="mt-3 text-sm font-medium text-zinc-700">No document open</p>
            <p className="mt-1 text-sm text-zinc-500">
              Select a source, or a number in the answer, to read the original here.
            </p>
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

/** The written answer: who wrote it, the text, and how long each step took. */
function AnswerPane({
  result,
  onOpen,
}: {
  result: SearchResponse;
  onOpen: (c: Citation) => void;
}) {
  const written = Boolean(result.model) && !result.refused;
  const title = result.refused ? "No answer found" : written ? "Answer" : "Sources only";
  return (
    <Card className="mt-4 overflow-hidden">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-zinc-100 bg-gradient-to-b from-zinc-50 to-white px-5 py-3">
        <span
          className={`flex h-7 w-7 items-center justify-center rounded-lg ${
            written ? "bg-zinc-900 text-white" : "bg-zinc-200 text-zinc-600"
          }`}
        >
          <svg viewBox="0 0 16 16" aria-hidden="true" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
            {written ? (
              <path d="M8 2l1.4 3.6L13 7l-3.6 1.4L8 12 6.6 8.4 3 7l3.6-1.4L8 2ZM12.5 11v3M11 12.5h3" />
            ) : (
              <path d="M8 14A6 6 0 1 0 8 2a6 6 0 0 0 0 12ZM8 7.5V11M8 5.25v.01" />
            )}
          </svg>
        </span>
        <span className="text-sm font-semibold text-zinc-900">{title}</span>
        {result.model && (
          <span className="ml-auto rounded-full border border-zinc-200 bg-white px-2.5 py-0.5 text-xs font-medium text-zinc-600">
            {result.model}
          </span>
        )}
      </div>

      <div
        className={`whitespace-pre-line px-5 py-4 text-[15px] leading-7 ${
          written ? "text-zinc-800" : "text-zinc-600"
        }`}
      >
        <AnswerText text={result.answer} citations={result.citations} onOpen={onOpen} />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-zinc-100 bg-zinc-50/60 px-5 py-2.5">
        <span className="text-xs text-zinc-500">
          {written
            ? `Written from ${result.citations.length} cited ${
                result.citations.length === 1 ? "source" : "sources"
              }. Read the sources before relying on it.`
            : result.citations.length === 0
              ? "No matching sources."
              : `${result.citations.length} closest ${
                  result.citations.length === 1 ? "source" : "sources"
                } listed below.`}
        </span>
        <Timings timings={result.timings_ms} />
      </div>
    </Card>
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
    <dl className="flex flex-wrap items-center gap-1.5 text-xs text-zinc-500">
      {total !== undefined && (
        <div className="flex gap-1.5 rounded-full bg-zinc-900 px-2 py-0.5 text-white">
          <dt>Total</dt>
          <dd className="font-semibold tabular-nums">{formatMs(total)}</dd>
        </div>
      )}
      {Object.entries(stages).map(([stage, ms]) => (
        <div key={stage} className="flex gap-1.5 rounded-full bg-zinc-200/70 px-2 py-0.5">
          <dt className="capitalize">{stage.replace(/_/g, " ")}</dt>
          <dd className="font-medium tabular-nums text-zinc-700">{formatMs(ms)}</dd>
        </div>
      ))}
    </dl>
  );
}
