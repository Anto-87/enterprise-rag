"""Build the fixed working subset of EnterpriseRAG-Bench.

The subset holds every document that any question needs, plus distractors
sampled from all nine sources. It is built once from a seed so that every
experiment runs on the same data.

Outputs, in ``<data_dir>/subset``:
    documents.parquet   doc_id, source_type, title, content
    questions.parquet   the original columns plus ``split`` (dev or heldout)
    manifest.json       seed, counts and anything dropped or missing

The documents file is one 1.4 GB row group, so it is streamed in batches and
never loaded whole.
"""

import json
import random
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from enterprise_rag.config import Settings, get_settings

DOC_COLUMNS = ["doc_id", "source_type", "title", "content"]


def split_questions(
    type_by_id: Mapping[str, str], heldout_fraction: float, seed: int
) -> dict[str, str]:
    """Assign each question to "dev" or "heldout", stratified by question type."""
    by_type: dict[str, list[str]] = defaultdict(list)
    for qid, qtype in type_by_id.items():
        by_type[qtype].append(qid)

    split: dict[str, str] = {}
    for qtype in sorted(by_type):
        ids = sorted(by_type[qtype])
        random.Random(f"{seed}:{qtype}").shuffle(ids)
        # Every type with two or more questions appears in both sets.
        n_held = min(len(ids) - 1, max(1, round(len(ids) * heldout_fraction)))
        for i, qid in enumerate(ids):
            split[qid] = "heldout" if i < n_held else "dev"
    return split


def choose_distractors(
    ids_by_source: Mapping[str, Iterable[str]],
    required: set[str],
    n_total: int,
    floor: int,
    seed: int,
) -> set[str]:
    """Pick about `n_total` documents that no question needs.

    Each source first gets `floor` documents (or all it has); the rest are
    shared out in proportion to each source's size in the corpus.
    """
    pool = {s: sorted(set(ids) - required) for s, ids in ids_by_source.items()}
    corpus = sum(len(ids) for ids in pool.values())
    if n_total <= 0 or corpus == 0:
        return set()

    base = {s: min(floor, len(ids)) for s, ids in pool.items()}
    remainder = max(0, n_total - sum(base.values()))
    chosen: set[str] = set()
    for source in sorted(pool):
        ids = pool[source]
        quota = min(len(ids), base[source] + round(remainder * len(ids) / corpus))
        chosen.update(random.Random(f"{seed}:{source}").sample(ids, quota))
    return chosen


def build_subset(settings: Settings | None = None) -> dict:
    """Write the subset files and return the manifest."""
    s = settings or get_settings()

    questions = pq.read_table(s.questions_path)
    qids = questions.column("question_id").to_pylist()
    qtypes = questions.column("question_type").to_pylist()
    expected = questions.column("expected_doc_ids").to_pylist()

    split = split_questions(dict(zip(qids, qtypes, strict=True)), s.heldout_fraction, s.seed)
    required = {doc_id for ids in expected for doc_id in (ids or [])}

    # Pass 1: IDs and sources only (small), to decide what to keep.
    docs = pq.ParquetFile(s.documents_path)
    ids_by_source: dict[str, list[str]] = defaultdict(list)
    for batch in docs.iter_batches(batch_size=50_000, columns=["doc_id", "source_type"]):
        for doc_id, source in zip(
            batch.column("doc_id").to_pylist(),
            batch.column("source_type").to_pylist(),
            strict=True,
        ):
            ids_by_source[source].append(doc_id)

    all_ids = {doc_id for ids in ids_by_source.values() for doc_id in ids}
    missing = sorted(required - all_ids)
    required_present = required & all_ids
    distractors = choose_distractors(
        ids_by_source,
        required,
        s.subset_documents - len(required_present),
        s.distractor_floor_per_source,
        s.seed,
    )
    selected = required_present | distractors

    # Pass 2: stream the full rows and keep the selected ones.
    value_set = pa.array(sorted(selected))
    rows: dict[str, dict] = {}
    duplicates: list[str] = []
    empty_dropped: list[str] = []
    for batch in docs.iter_batches(batch_size=2_000, columns=DOC_COLUMNS):
        kept = batch.filter(pc.is_in(batch.column("doc_id"), value_set=value_set))
        for row in kept.to_pylist():
            doc_id = row["doc_id"]
            if doc_id in rows:
                duplicates.append(doc_id)  # keep the first occurrence
            elif not (row["content"] or "").strip() and doc_id not in required:
                empty_dropped.append(doc_id)  # an empty distractor adds nothing
            else:
                rows[doc_id] = row

    ordered = [rows[doc_id] for doc_id in sorted(rows)]
    s.subset_dir.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.Table.from_pylist(ordered, schema=pa.schema([(c, pa.string()) for c in DOC_COLUMNS])),
        s.subset_dir / "documents.parquet",
        row_group_size=1_000,
    )
    pq.write_table(
        questions.append_column("split", pa.array([split[q] for q in qids])),
        s.subset_dir / "questions.parquet",
    )

    by_type_split = Counter((t, split[q]) for q, t in zip(qids, qtypes, strict=True))
    manifest = {
        "seed": s.seed,
        "heldout_fraction": s.heldout_fraction,
        "documents": {
            "total": len(ordered),
            "required": len(required_present & rows.keys()),
            "distractors": len(rows.keys() - required),
            "by_source": dict(sorted(Counter(r["source_type"] for r in ordered).items())),
            "expected_ids_missing_from_dataset": missing,
            "duplicate_ids_dropped": sorted(duplicates),
            "empty_distractors_dropped": len(empty_dropped),
        },
        "questions": {
            "total": len(qids),
            "dev": sum(1 for v in split.values() if v == "dev"),
            "heldout": sum(1 for v in split.values() if v == "heldout"),
            "without_expected_docs": sum(1 for ids in expected if not ids),
            "by_type": {
                t: {"dev": by_type_split[(t, "dev")], "heldout": by_type_split[(t, "heldout")]}
                for t in sorted(set(qtypes))
            },
        },
    }
    (s.subset_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main() -> None:
    manifest = build_subset()
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
