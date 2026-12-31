import { useEffect, useState } from "react";
import { api, type IngestionJob, type SourceCount } from "../api";
import { SourceDot, sourceLabel } from "../components/SourceBadge";
import { Card, ErrorNote, PageHeader, formatCount, primaryButton } from "../components/ui";

const POLL_MS = 500;

export default function IngestionPage() {
  const [sources, setSources] = useState<SourceCount[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [job, setJob] = useState<IngestionJob | null>(null);
  const [error, setError] = useState("");
  const [starting, setStarting] = useState(false);

  useEffect(() => {
    api
      .listSources()
      .then((list) => {
        setSources(list);
        setSelected(new Set(list.map((s) => s.source_type)));
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  // Poll the job while it is active.
  const active = job?.status === "queued" || job?.status === "running";
  const jobId = job?.id;
  useEffect(() => {
    if (!active || !jobId) return;
    const timer = setInterval(() => {
      api
        .getIngestionJob(jobId)
        .then(setJob)
        .catch((e: Error) => setError(e.message));
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [active, jobId]);

  function toggle(source: string) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(source)) next.delete(source);
      else next.add(source);
      return next;
    });
  }

  async function start() {
    setStarting(true);
    setError("");
    try {
      setJob(await api.startIngestion([...selected]));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setStarting(false);
    }
  }

  const selectedDocs = sources
    .filter((s) => selected.has(s.source_type))
    .reduce((sum, s) => sum + s.documents, 0);
  const allSelected = sources.length > 0 && selected.size === sources.length;
  const percent = job && job.total > 0 ? Math.round((job.processed / job.total) * 100) : 0;

  const largest = Math.max(1, ...sources.map((s) => s.documents));

  return (
    <>
      <PageHeader
        title="Ingestion"
        description="Load documents from the prepared dataset. Each one is cleaned, checked for personal data, split into chunks, embedded and indexed."
      />

      <div className="grid gap-8 lg:grid-cols-2">
        <Card className="overflow-hidden">
          <div className="flex items-center justify-between border-b border-zinc-100 px-5 py-4">
            <h2 className="text-sm font-semibold text-zinc-900">Sources</h2>
            <button
              onClick={() =>
                setSelected(allSelected ? new Set() : new Set(sources.map((s) => s.source_type)))
              }
              disabled={active}
              className="text-sm font-medium text-zinc-600 transition hover:text-zinc-900 disabled:text-zinc-300"
            >
              {allSelected ? "Clear all" : "Select all"}
            </button>
          </div>

          <ul className="divide-y divide-zinc-100">
            {sources.map((s) => (
              <li key={s.source_type}>
                <label className="flex cursor-pointer items-center gap-3 px-5 py-3 transition hover:bg-zinc-50">
                  <input
                    type="checkbox"
                    checked={selected.has(s.source_type)}
                    onChange={() => toggle(s.source_type)}
                    disabled={active}
                    className="h-4 w-4 rounded border-zinc-300 accent-zinc-900"
                  />
                  <SourceDot source={s.source_type} />
                  <span className="w-28 text-sm font-medium text-zinc-800">
                    {sourceLabel(s.source_type)}
                  </span>
                  <span
                    aria-hidden="true"
                    className="hidden h-1.5 flex-1 overflow-hidden rounded-full bg-zinc-100 sm:block"
                  >
                    <span
                      className={`block h-full rounded-full transition-colors ${
                        selected.has(s.source_type) ? "bg-zinc-400" : "bg-zinc-200"
                      }`}
                      style={{ width: `${(s.documents / largest) * 100}%` }}
                    />
                  </span>
                  <span className="ml-auto w-14 text-right text-sm tabular-nums text-zinc-500">
                    {formatCount(s.documents)}
                  </span>
                </label>
              </li>
            ))}
          </ul>

          <div className="flex items-center justify-between border-t border-zinc-100 bg-zinc-50/60 px-5 py-4">
            <span className="text-sm text-zinc-500">
              <span className="font-semibold tabular-nums text-zinc-900">
                {formatCount(selectedDocs)}
              </span>{" "}
              documents selected
            </span>
            <button
              onClick={() => void start()}
              disabled={active || starting || selected.size === 0}
              className={primaryButton}
            >
              {active ? "Ingesting" : job ? "Run again" : "Start ingestion"}
            </button>
          </div>
        </Card>

        <Card className="self-start overflow-hidden">
          <div className="border-b border-zinc-100 px-5 py-4">
            <h2 className="text-sm font-semibold text-zinc-900">Progress</h2>
          </div>

          <div className="p-5">
            {error && <ErrorNote>{error}</ErrorNote>}

            {!job && !error && (
              <p className="py-6 text-center text-sm text-zinc-500">
                No ingestion has been started in this session. Choose the sources to load and
                start a run.
              </p>
            )}

            {job && (
              <div className={error ? "mt-4" : ""}>
                <div className="flex items-baseline justify-between">
                  <StatusLabel job={job} />
                  <span className="text-sm font-semibold tabular-nums text-zinc-900">
                    {percent}%
                  </span>
                </div>
                <div
                  className="mt-2.5 h-2 overflow-hidden rounded-full bg-zinc-100"
                  role="progressbar"
                  aria-valuenow={percent}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-label="Ingestion progress"
                >
                  <div
                    className={`h-full rounded-full transition-all duration-500 ${
                      job.status === "failed" ? "bg-red-500" : "bg-zinc-900"
                    }`}
                    style={{ width: `${percent}%` }}
                  />
                </div>

                <dl className="mt-6 grid grid-cols-3 gap-3">
                  <Stat
                    label="Documents"
                    value={formatCount(job.processed)}
                    note={`of ${formatCount(job.total)}`}
                  />
                  <Stat label="Chunks indexed" value={formatCount(job.chunks)} />
                  <Stat label="Failed" value={formatCount(job.failed)} />
                </dl>

                {job.error && <p className="mt-4 text-sm text-red-700">{job.error}</p>}
              </div>
            )}
          </div>
        </Card>
      </div>
    </>
  );
}

function StatusLabel({ job }: { job: IngestionJob }) {
  const text = {
    queued: "Waiting to start",
    running: "Ingesting documents",
    completed: "Ingestion complete",
    failed: "Ingestion failed",
  }[job.status];
  const colour =
    job.status === "completed"
      ? "text-emerald-700"
      : job.status === "failed"
        ? "text-red-700"
        : "text-zinc-900";
  return <span className={`text-sm font-medium ${colour}`}>{text}</span>;
}

function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="rounded-lg bg-zinc-50 px-3.5 py-3">
      <dt className="text-xs font-medium text-zinc-500">{label}</dt>
      <dd className="mt-1 text-xl font-semibold tracking-tight tabular-nums text-zinc-900">
        {value}
        {note && <span className="ml-1.5 text-xs font-normal text-zinc-500">{note}</span>}
      </dd>
    </div>
  );
}
