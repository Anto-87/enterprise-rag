"""Score retrieval configurations on the dataset's questions.

    uv run evaluate

Writes one row per configuration and split to data/eval/results.json. Choose
between configurations on the `dev` split; the `heldout` split is what gets
reported, so the reported numbers are not the ones the choice was tuned on.
"""

import argparse
import json
import logging
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
from qdrant_client import QdrantClient

from enterprise_rag.config import Settings, get_settings
from enterprise_rag.evaluation.metrics import (
    percentile,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)
from enterprise_rag.ingestion.embed import FastEmbedEmbedder
from enterprise_rag.ingestion.index import ChunkStore, VectorIndex
from enterprise_rag.retrieval.rerank import FastEmbedReranker
from enterprise_rag.retrieval.retriever import RetrievalConfig, Retriever, top_documents

log = logging.getLogger(__name__)

# Documents ranked per question; MRR looks at all of them.
DEPTH = 10

DEFAULT_CONFIGS = [
    RetrievalConfig("keyword"),  # the baseline
    RetrievalConfig("semantic"),
    RetrievalConfig("semantic", instruct=True),
    RetrievalConfig("hybrid_rrf"),
    RetrievalConfig("hybrid_weighted", alpha=0.3),
    RetrievalConfig("hybrid_weighted", alpha=0.5),
    RetrievalConfig("hybrid_weighted", alpha=0.7),
]


def evaluate(
    retriever: Retriever,
    config: RetrievalConfig,
    questions: Sequence[dict],
    query_vectors: dict[tuple[str, bool], tuple[np.ndarray, float]],
) -> dict:
    """Score one configuration on one set of questions.

    Questions with no expected documents cannot be scored for retrieval; they
    are counted in `unscored` and left for the answer-level evaluation.
    """
    recall5, recall10, precision5, rr, latency = [], [], [], [], []
    stages: dict[str, list[float]] = {}
    by_type: dict[str, list[float]] = {}
    unscored = 0

    for q in questions:
        vector, embed_ms = query_vectors[q["question_id"], config.instruct]
        results, timings = retriever.retrieve(q["question"], config, query_vector=vector)
        if config.mode != "keyword":
            timings["embed"] = embed_ms
        latency.append(sum(timings.values()))
        for stage, ms in timings.items():
            stages.setdefault(stage, []).append(ms)

        expected = set(q["expected_doc_ids"])
        if not expected:
            unscored += 1
            continue
        docs = top_documents(results, DEPTH)
        recall5.append(recall_at_k(docs, expected, 5))
        recall10.append(recall_at_k(docs, expected, 10))
        precision5.append(precision_at_k(docs, expected, 5))
        rr.append(reciprocal_rank(docs, expected))
        by_type.setdefault(q["question_type"], []).append(recall5[-1])

    def mean(values: Sequence[float]) -> float:
        return round(sum(values) / len(values), 4) if values else 0.0

    return {
        "config": config.name,
        "questions": len(recall5),
        "unscored": unscored,
        "recall_at_5": mean(recall5),
        "recall_at_10": mean(recall10),
        "precision_at_5": mean(precision5),
        "mrr": mean(rr),
        "p50_ms": round(percentile(latency, 50), 1),
        "p95_ms": round(percentile(latency, 95), 1),
        "stage_p50_ms": {s: round(percentile(v, 50), 1) for s, v in sorted(stages.items())},
        "stage_p95_ms": {s: round(percentile(v, 95), 1) for s, v in sorted(stages.items())},
        "recall_at_5_by_type": {t: mean(v) for t, v in sorted(by_type.items())},
    }


def embed_questions(
    embedder, questions: Sequence[dict], instruction: str
) -> dict[tuple[str, bool], tuple[np.ndarray, float]]:
    """Embed each question on its own, as a live request would, and time it.

    Each is embedded twice: as written, and with the model's search instruction.
    """
    embedder.embed(["warm up"])  # the first call loads the model
    out = {}
    for q in questions:
        for instruct in (False, True):
            started = time.perf_counter()
            vector = embedder.embed([(instruction if instruct else "") + q["question"]])[0]
            out[q["question_id"], instruct] = (vector, (time.perf_counter() - started) * 1000)
    return out


def save(path: Path, rows: Sequence[dict], meta: dict) -> None:
    """Merge rows into the results file, replacing rows with the same key."""
    existing = json.loads(path.read_text(encoding="utf-8"))["rows"] if path.exists() else []
    merged = {(r["config"], r["split"]): r for r in existing}
    merged.update({(r["config"], r["split"]): r for r in rows})
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps({**meta, "rows": list(merged.values())}, indent=2), encoding="utf-8"
    )
    temporary.replace(path)


def mark_chosen(path: Path, name: str) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    if name not in {r["config"] for r in data["rows"]}:
        raise SystemExit(f"no results for {name!r}; run it first")
    for row in data["rows"]:
        row["chosen"] = row["config"] == name
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def run(settings: Settings, configs: Sequence[RetrievalConfig]) -> list[dict]:
    store = ChunkStore(settings.index_dir / "chunks")
    saved = store.load_with_vectors()
    if not saved:
        raise SystemExit("The index is empty. Run an ingestion first.")
    index = VectorIndex(QdrantClient(":memory:"))
    index.restore(store)
    embedder = FastEmbedEmbedder(settings.embedding_model, settings.models_dir)
    reranker = FastEmbedReranker(settings.rerank_model, settings.models_dir)
    retriever = Retriever(
        [c for c, _ in saved], index, embedder, reranker, settings.query_instruction
    )

    questions = pq.read_table(settings.subset_dir / "questions.parquet").to_pylist()
    vectors = embed_questions(embedder, questions, settings.query_instruction)
    meta = {
        "updated": datetime.now(UTC).isoformat(timespec="seconds"),
        "chunks": len(saved),
        "embedding_model": settings.embedding_model,
        "chunk_size": settings.chunk_size,
        "chunk_overlap": settings.chunk_overlap,
    }

    rows = []
    for config in configs:
        if config.rerank:
            reranker.score("warm up", ["warm up"])  # keep the model load out of the timings
        for split in ("dev", "heldout"):
            subset = [q for q in questions if q["split"] == split]
            row = {**evaluate(retriever, config, subset, vectors), "split": split, "chosen": False}
            rows.append(row)
            log.info(
                "%-40s %-7s recall@5 %.3f  mrr %.3f  p50 %.0f ms  p95 %.0f ms",
                row["config"], split, row["recall_at_5"], row["mrr"], row["p50_ms"], row["p95_ms"],
            )  # fmt: skip
        save(settings.eval_dir / "results.json", rows, meta)  # keep progress if a later one fails
    return rows


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--config",
        action="append",
        help='configuration to run, e.g. "hybrid_weighted:0.7+rerank20"; repeatable. '
        "Default: the keyword baseline and the standard comparisons.",
    )
    parser.add_argument("--choose", metavar="NAME", help="mark this configuration as chosen")
    args = parser.parse_args()
    settings = get_settings()

    if args.choose:
        mark_chosen(settings.eval_dir / "results.json", args.choose)
        return
    configs = [RetrievalConfig.parse(c) for c in args.config] if args.config else DEFAULT_CONFIGS
    run(settings, configs)


if __name__ == "__main__":
    main()
