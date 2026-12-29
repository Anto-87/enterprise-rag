import { useEffect, useState } from "react";
import { api, type IngestionJob, type SourceCount } from "../api";
import { sourceLabel } from "../components/SourceBadge";

const POLL_MS = 500;
const fmt = (n: number) => n.toLocaleString("en-US");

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

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <section className="rounded-lg border border-zinc-200 bg-white p-5 shadow-sm">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-semibold">Sources</h2>
          <button
            onClick={() =>
              setSelected(allSelected ? new Set() : new Set(sources.map((s) => s.source_type)))
            }
            disabled={active}
            className="text-sm font-medium text-zinc-900 hover:underline disabled:text-zinc-400 disabled:no-underline"
          >
            {allSelected ? "Clear all" : "Select all"}
          </button>
        </div>
        <p className="mt-1 text-sm text-zinc-500">
          Documents come from the prepared dataset subset. Each one is chunked, checked for
          personal data, embedded and indexed.
        </p>

        <ul className="mt-4 divide-y divide-zinc-100">
          {sources.map((s) => (
            <li key={s.source_type}>
              <label className="flex cursor-pointer items-center gap-3 py-2.5">
                <input
                  type="checkbox"
                  checked={selected.has(s.source_type)}
                  onChange={() => toggle(s.source_type)}
                  disabled={active}
                  className="h-4 w-4 rounded border-zinc-300 accent-zinc-800"
                />
                <span className="flex-1 text-sm">{sourceLabel(s.source_type)}</span>
                <span className="text-sm tabular-nums text-zinc-500">{fmt(s.documents)}</span>
              </label>
            </li>
          ))}
        </ul>

        <div className="mt-4 flex items-center justify-between border-t border-zinc-200 pt-4">
          <span className="text-sm text-zinc-600">
            <span className="font-semibold tabular-nums text-zinc-900">{fmt(selectedDocs)}</span>{" "}
            documents selected
          </span>
          <button
            onClick={() => void start()}
            disabled={active || starting || selected.size === 0}
            className="rounded-lg bg-zinc-900 px-4 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-zinc-700 disabled:cursor-not-allowed disabled:bg-zinc-300"
          >
            {active ? "Ingesting" : job ? "Run again" : "Start ingestion"}
          </button>
        </div>
      </section>

      <section className="rounded-lg border border-zinc-200 bg-white p-5 shadow-sm">
        <h2 className="text-base font-semibold">Progress</h2>

        {error && (
          <p className="mt-4 rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
            {error}
          </p>
        )}

        {!job && !error && (
          <p className="mt-4 text-sm text-zinc-500">
            No ingestion has been started. Choose the sources to load and start a run.
          </p>
        )}

        {job && (
          <div className="mt-4">
            <div className="flex items-baseline justify-between">
              <StatusLabel job={job} />
              <span className="text-sm tabular-nums text-zinc-600">{percent}%</span>
            </div>
            <div
              className="mt-2 h-2 overflow-hidden rounded-full bg-zinc-100"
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

            <dl className="mt-6 grid grid-cols-3 gap-4">
              <Stat label="Documents" value={`${fmt(job.processed)} / ${fmt(job.total)}`} />
              <Stat label="Chunks indexed" value={fmt(job.chunks)} />
              <Stat label="Failed" value={fmt(job.failed)} />
            </dl>

            {job.error && <p className="mt-4 text-sm text-red-700">{job.error}</p>}
          </div>
        )}
      </section>
    </div>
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

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs text-zinc-500">{label}</dt>
      <dd className="mt-0.5 text-lg font-semibold tabular-nums">{value}</dd>
    </div>
  );
}
