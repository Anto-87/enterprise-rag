import { useEffect, useState } from "react";
import { api, type EvalRow } from "../api";
import { Card, EmptyState, PageHeader, Skeleton, formatMs } from "../components/ui";

const pct = (v: number | null) => (v === null ? "—" : `${(v * 100).toFixed(1)}%`);

const columns: { name: string; meaning: string }[] = [
  { name: "Recall@5", meaning: "Share of the correct documents that appear in the top five results." },
  { name: "Precision@5", meaning: "Share of the top five results that are correct documents." },
  { name: "MRR", meaning: "How near the top the first correct document is. 1.000 means always first." },
  { name: "Factuality", meaning: "Whether the written answer states the right facts. Not measured yet." },
  { name: "P50", meaning: "Typical search time: half of all searches are faster." },
  { name: "P95", meaning: "Slow-case search time: 95% of searches are faster." },
];

export default function EvaluationPage() {
  const [rows, setRows] = useState<EvalRow[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api
      .listEvalResults()
      .then(setRows)
      .catch((e: Error) => setError(e.message));
  }, []);

  const chosen = rows?.find((r) => r.chosen);
  const best = rows?.length
    ? {
        recall: Math.max(...rows.map((r) => r.recall_at_5)),
        precision: Math.max(...rows.map((r) => r.precision_at_5)),
        mrr: Math.max(...rows.map((r) => r.mrr)),
        p50: Math.min(...rows.map((r) => r.p50_ms)),
        p95: Math.min(...rows.map((r) => r.p95_ms)),
      }
    : null;

  return (
    <>
      <PageHeader
        title="Evaluation"
        description="Each row is one way of doing the search step, scored on held-out test questions that were not used to pick the configuration."
      />

      {error && <p className="text-sm text-red-700">Could not load results: {error}</p>}
      {!rows && !error && (
        <Card className="p-6">
          <span className="sr-only">Loading results</span>
          <Skeleton lines={5} />
        </Card>
      )}

      {rows && rows.length === 0 && (
        <Card>
          <EmptyState title="No evaluation runs yet">
            Results appear here after the first retrieval configuration is scored.
          </EmptyState>
        </Card>
      )}

      {rows && rows.length > 0 && best && (
        <>
          {chosen && (
            <dl className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Tile label="In use" value={chosen.config} small />
              <Tile label="Recall@5" value={pct(chosen.recall_at_5)} />
              <Tile label="MRR" value={chosen.mrr.toFixed(3)} />
              <Tile label="Typical search time" value={formatMs(chosen.p50_ms)} />
            </dl>
          )}

          <Card className="overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-zinc-100 bg-zinc-50/60 text-xs text-zinc-500">
                  <tr>
                    <th className="px-5 py-3 font-medium">Configuration</th>
                    <th className="px-4 py-3 font-medium">Recall@5</th>
                    <th className="px-4 py-3 text-right font-medium">Precision@5</th>
                    <th className="px-4 py-3 text-right font-medium">MRR</th>
                    <th className="px-4 py-3 text-right font-medium">Factuality</th>
                    <th className="px-4 py-3 text-right font-medium">P50</th>
                    <th className="px-5 py-3 text-right font-medium">P95</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-100">
                  {rows.map((r) => (
                    <tr
                      key={r.config}
                      className={r.chosen ? "bg-zinc-50" : "transition hover:bg-zinc-50/60"}
                    >
                      <td className="relative whitespace-nowrap px-5 py-3 font-medium text-zinc-800">
                        {r.chosen && (
                          <span className="absolute inset-y-0 left-0 w-0.5 bg-zinc-900" />
                        )}
                        {r.config}
                        {r.chosen && (
                          <span className="ml-2.5 rounded-full bg-zinc-900 px-2 py-0.5 text-[11px] font-semibold text-white">
                            In use
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <span className="flex items-center gap-3">
                          <Num best={r.recall_at_5 === best.recall}>{pct(r.recall_at_5)}</Num>
                          <span
                            aria-hidden="true"
                            className="hidden h-1.5 w-24 overflow-hidden rounded-full bg-zinc-100 md:block"
                          >
                            <span
                              className={`block h-full rounded-full ${
                                r.chosen ? "bg-zinc-900" : "bg-zinc-400"
                              }`}
                              style={{ width: `${r.recall_at_5 * 100}%` }}
                            />
                          </span>
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right">
                        <Num best={r.precision_at_5 === best.precision}>
                          {pct(r.precision_at_5)}
                        </Num>
                      </td>
                      <td className="px-4 py-3 text-right">
                        <Num best={r.mrr === best.mrr}>{r.mrr.toFixed(3)}</Num>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-zinc-400">
                        {pct(r.factuality)}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <Num best={r.p50_ms === best.p50}>{formatMs(r.p50_ms)}</Num>
                      </td>
                      <td className="px-5 py-3 text-right">
                        <Num best={r.p95_ms === best.p95}>{formatMs(r.p95_ms)}</Num>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="border-t border-zinc-100 px-5 py-3 text-xs text-zinc-500">
              The best value in each column is shown in bold. For a test set of this size,
              differences of a few points are within the margin of error.
            </p>
          </Card>

          <h2 className="mt-10 text-xs font-semibold uppercase tracking-wider text-zinc-500">
            How to read the columns
          </h2>
          <dl className="mt-3 grid gap-x-8 gap-y-4 sm:grid-cols-2 lg:grid-cols-3">
            {columns.map((c) => (
              <div key={c.name}>
                <dt className="text-sm font-semibold text-zinc-900">{c.name}</dt>
                <dd className="mt-0.5 text-sm leading-relaxed text-zinc-500">{c.meaning}</dd>
              </div>
            ))}
          </dl>
        </>
      )}
    </>
  );
}

function Num({ best, children }: { best: boolean; children: string }) {
  return (
    <span
      className={`tabular-nums ${best ? "font-semibold text-zinc-900" : "text-zinc-600"}`}
    >
      {children}
    </span>
  );
}

function Tile({ label, value, small }: { label: string; value: string; small?: boolean }) {
  return (
    <Card className="px-5 py-4">
      <dt className="text-xs font-medium text-zinc-500">{label}</dt>
      <dd
        className={`mt-1.5 font-semibold tracking-tight tabular-nums text-zinc-900 ${
          small ? "text-base leading-8" : "text-2xl"
        }`}
      >
        {value}
      </dd>
    </Card>
  );
}
