import { useEffect, useState } from "react";
import { api, type EvalRow } from "../api";

const pct = (v: number | null) => (v === null ? "—" : `${(v * 100).toFixed(1)}%`);

export default function EvaluationPage() {
  const [rows, setRows] = useState<EvalRow[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api
      .listEvalResults()
      .then(setRows)
      .catch((e: Error) => setError(e.message));
  }, []);

  return (
    <section className="rounded-lg border border-zinc-200 bg-white shadow-sm">
      <div className="border-b border-zinc-200 p-5">
        <h2 className="text-base font-semibold">Evaluation results</h2>
        <p className="mt-1 text-sm text-zinc-500">
          One row per configuration, scored on the held-out questions.
        </p>
      </div>

      {error && <p className="p-5 text-sm text-red-700">Could not load results: {error}</p>}
      {!rows && !error && <p className="p-5 text-sm text-zinc-500">Loading results</p>}

      {rows && rows.length === 0 && (
        <div className="p-10 text-center">
          <p className="text-sm font-medium text-zinc-700">No evaluation runs yet</p>
          <p className="mt-1 text-sm text-zinc-500">
            Results appear here after the first retrieval configuration is scored.
          </p>
        </div>
      )}

      {rows && rows.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-zinc-50 text-xs text-zinc-500">
              <tr>
                <th className="px-5 py-2.5 font-medium">Configuration</th>
                <th className="px-3 py-2.5 text-right font-medium">Recall@5</th>
                <th className="px-3 py-2.5 text-right font-medium">Precision@5</th>
                <th className="px-3 py-2.5 text-right font-medium">MRR</th>
                <th className="px-3 py-2.5 text-right font-medium">Factuality</th>
                <th className="px-3 py-2.5 text-right font-medium">P50</th>
                <th className="px-5 py-2.5 text-right font-medium">P95</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100">
              {rows.map((r) => (
                <tr key={r.config} className={r.chosen ? "bg-zinc-100" : undefined}>
                  <td className="px-5 py-2.5 font-medium">
                    {r.config}
                    {r.chosen && (
                      <span className="ml-2 rounded-full bg-zinc-900 px-2 py-0.5 text-xs font-semibold text-white">
                        Chosen
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-2.5 text-right tabular-nums">{pct(r.recall_at_5)}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">{pct(r.precision_at_5)}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">{r.mrr.toFixed(3)}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">{pct(r.factuality)}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">{r.p50_ms} ms</td>
                  <td className="px-5 py-2.5 text-right tabular-nums">{r.p95_ms} ms</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
