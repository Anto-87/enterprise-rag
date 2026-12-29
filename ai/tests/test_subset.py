import json

import pyarrow as pa
import pyarrow.parquet as pq

from enterprise_rag.config import Settings
from enterprise_rag.data.subset import build_subset, choose_distractors, split_questions


def test_split_is_stratified_and_deterministic():
    types = {f"q{i}": ("basic" if i < 20 else "rare") for i in range(22)}
    split = split_questions(types, heldout_fraction=0.3, seed=1)

    assert split == split_questions(types, heldout_fraction=0.3, seed=1)
    held_basic = [q for q, v in split.items() if v == "heldout" and types[q] == "basic"]
    assert len(held_basic) == 6
    # A type with only two questions still appears in both sets.
    assert {split["q20"], split["q21"]} == {"dev", "heldout"}


def test_split_changes_with_seed():
    types = {f"q{i}": "basic" for i in range(40)}
    assert split_questions(types, 0.3, seed=1) != split_questions(types, 0.3, seed=2)


def test_single_question_type_stays_in_dev():
    assert split_questions({"q1": "solo"}, 0.3, seed=1) == {"q1": "dev"}


def test_distractors_exclude_required_and_respect_floor():
    ids = {"big": [f"b{i}" for i in range(900)], "small": [f"s{i}" for i in range(100)]}
    required = {"b0", "s0"}
    chosen = choose_distractors(ids, required, n_total=100, floor=20, seed=1)

    assert not chosen & required
    assert chosen == choose_distractors(ids, required, n_total=100, floor=20, seed=1)
    n_small = sum(1 for d in chosen if d.startswith("s"))
    assert n_small >= 20  # proportional share alone would be about 10
    assert abs(len(chosen) - 100) <= 2


def test_distractors_never_exceed_what_a_source_has():
    chosen = choose_distractors({"tiny": ["a", "b"]}, set(), n_total=50, floor=10, seed=1)
    assert chosen == {"a", "b"}


def test_build_subset_end_to_end(tmp_path):
    docs = [
        {"doc_id": f"d{i}", "source_type": "slack" if i % 2 else "jira", "title": f"t{i}",
         "content": f"body {i}"}
        for i in range(200)
    ]
    docs[10]["content"] = ""  # empty required document: kept
    docs.append({"doc_id": "d5", "source_type": "slack", "title": "dup", "content": "second copy"})
    for i in range(150, 200):
        docs[i]["content"] = "  "  # empty distractor candidates: dropped if picked
    (tmp_path / "documents").mkdir()
    (tmp_path / "questions").mkdir()
    pq.write_table(pa.Table.from_pylist(docs), tmp_path / "documents" / "test.parquet")

    questions = [
        {"question_id": f"q{i}", "question_type": "basic" if i < 8 else "info_not_found",
         "source_types": ["slack"], "question": f"question {i}?",
         "expected_doc_ids": [f"d{i}", f"d{i + 5}"] if i < 8 else [],
         "gold_answer": "a", "answer_facts": ["f"]}
        for i in range(10)
    ]
    questions[0]["expected_doc_ids"].append("not_in_dataset")
    schema = pa.schema([
        ("question_id", pa.string()), ("question_type", pa.string()),
        ("source_types", pa.list_(pa.string())), ("question", pa.string()),
        ("expected_doc_ids", pa.list_(pa.string())), ("gold_answer", pa.string()),
        ("answer_facts", pa.list_(pa.string())),
    ])
    pq.write_table(
        pa.Table.from_pylist(questions, schema=schema), tmp_path / "questions" / "test.parquet"
    )

    settings = Settings(
        _env_file=None, data_dir=tmp_path, subset_documents=60, distractor_floor_per_source=5
    )
    manifest = build_subset(settings)

    out = pq.read_table(settings.subset_dir / "documents.parquet").to_pylist()
    ids = [r["doc_id"] for r in out]
    required = {f"d{i}" for i in range(13)}
    assert required <= set(ids)
    assert len(ids) == len(set(ids))
    assert next(r for r in out if r["doc_id"] == "d5")["title"] == "t5"  # first copy kept
    assert all(r["content"].strip() for r in out if r["doc_id"] not in required)

    assert manifest["documents"]["expected_ids_missing_from_dataset"] == ["not_in_dataset"]
    assert manifest["documents"]["duplicate_ids_dropped"] == ["d5"]
    assert manifest["documents"]["required"] == 13
    assert manifest["questions"]["without_expected_docs"] == 2
    assert manifest == json.loads((settings.subset_dir / "manifest.json").read_text("utf-8"))

    q_out = pq.read_table(settings.subset_dir / "questions.parquet")
    assert set(q_out.column("split").to_pylist()) == {"dev", "heldout"}
    assert q_out.num_rows == 10
