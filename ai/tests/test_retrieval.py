import json

import numpy as np
import pytest
from qdrant_client import QdrantClient

from enterprise_rag.evaluation.metrics import (
    percentile,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)
from enterprise_rag.evaluation.runner import evaluate, mark_chosen, save
from enterprise_rag.ingestion.index import VectorIndex
from enterprise_rag.models import Chunk
from enterprise_rag.retrieval.keyword import KeywordIndex, tokenize
from enterprise_rag.retrieval.retriever import (
    RetrievalConfig,
    Retriever,
    rrf,
    top_documents,
    weighted,
)

# ---------------------------------------------------------------- metrics


def test_recall_precision_and_reciprocal_rank():
    retrieved = ["a", "x", "b", "y", "z", "c"]
    assert recall_at_k(retrieved, {"a", "b", "c"}, 5) == pytest.approx(2 / 3)
    assert recall_at_k(retrieved, {"a", "b", "c"}, 10) == 1.0
    assert precision_at_k(retrieved, {"a", "b", "c"}, 5) == pytest.approx(2 / 5)
    assert precision_at_k(["a"], {"a"}, 5) == pytest.approx(1 / 5)  # divides by k, not by 1
    assert reciprocal_rank(retrieved, {"b", "c"}) == pytest.approx(1 / 3)
    assert reciprocal_rank(retrieved, {"missing"}) == 0.0
    assert recall_at_k([], {"a"}, 5) == 0.0


def test_percentile_is_nearest_rank():
    values = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
    assert percentile(values, 50) == 50
    assert percentile(values, 95) == 100
    assert percentile([7], 95) == 7
    assert percentile([], 50) == 0.0


# ---------------------------------------------------------------- keyword


def chunk(chunk_id, text, doc_id=None, title=""):
    return Chunk(
        chunk_id=chunk_id,
        doc_id=doc_id or chunk_id.split(":")[0],
        source_type="jira",
        title=title,
        text=text,
        position=0,
    )


def test_tokenize_lowercases_and_drops_common_words():
    assert tokenize("What is the Upload-Limit for ENG-4825?") == ["upload", "limit", "eng", "4825"]


def test_keyword_search_prefers_rare_words_and_matching_titles():
    index = KeywordIndex(
        [
            chunk("a:0", "the deploy failed and the deploy was rolled back"),
            chunk("b:0", "the canary runbook covers rollback of a failed deploy"),
            chunk("c:0", "lunch menu for friday"),
            chunk("d:0", "notes", title="Canary runbook"),
        ]
    )
    hits = index.search("canary runbook", limit=10)
    assert [cid for cid, _ in hits] == ["d:0", "b:0"]  # the short title match ranks first
    assert [cid for cid, _ in index.search("deploy", 1)] == ["a:0"]  # more mentions
    assert index.search("zebra", 10) == []
    assert index.search("the of and", 10) == []
    assert KeywordIndex([]).search("anything", 10) == []


# ---------------------------------------------------------------- fusion


def test_rrf_rewards_agreement_between_lists():
    fused = rrf([["a", "b", "c"], ["c", "a", "d"]])
    assert [cid for cid, _ in fused] == ["a", "c", "b", "d"]


def test_weighted_fusion_follows_alpha():
    keyword = [("k", 9.0), ("both", 5.0)]
    semantic = [("s", 0.9), ("both", 0.8)]
    assert weighted(keyword, semantic, alpha=0.0)[0][0] == "k"
    assert weighted(keyword, semantic, alpha=1.0)[0][0] == "s"
    assert {cid for cid, _ in weighted(keyword, semantic, 0.5)} == {"k", "s", "both"}
    assert weighted([], semantic, 0.5)[0][0] == "s"
    assert weighted([], [], 0.5) == []


def test_config_names_and_parsing():
    assert RetrievalConfig.parse("keyword") == RetrievalConfig("keyword")
    parsed = RetrievalConfig.parse("hybrid_weighted:0.7+instruct+rerank20")
    assert parsed == RetrievalConfig("hybrid_weighted", alpha=0.7, rerank=20, instruct=True)
    assert parsed.name == "Hybrid (semantic weight 0.7), query instruction + rerank top 20"
    assert RetrievalConfig.parse("semantic+rerank5").name == "Semantic + rerank top 5"


# ---------------------------------------------------------------- retriever

AXES = {"deploy": 0, "invoice": 1, "holiday": 2}


class AxisEmbedder:
    """Puts each text on the axis of the first known topic word it contains."""

    name = "axis"
    dim = 3

    def __init__(self):
        self.seen: list[str] = []

    def embed(self, texts):
        self.seen.extend(texts)
        out = []
        for text in texts:
            vector = np.full(3, 0.01, dtype=np.float32)
            for word, axis in AXES.items():
                if word in text.lower():
                    vector[axis] = 1.0
                    break
            out.append(vector)
        return out


class ReverseReranker:
    """Scores passages by length, so the test can see the order change."""

    def score(self, question, passages):
        return [float(len(p)) for p in passages]


@pytest.fixture
def retriever():
    chunks = [
        chunk("d1:0", "deploy pipeline overview"),
        chunk("d1:1", "deploy rollback steps for the pipeline, in detail"),
        chunk("d2:0", "invoice approval workflow"),
        chunk("d3:0", "holiday calendar"),
        chunk("d4:0", "release pipeline checklist"),  # says pipeline, means deploy
    ]
    embedder = AxisEmbedder()
    index = VectorIndex(QdrantClient(":memory:"))
    index.ensure(3)
    vectors = embedder.embed([c.text for c in chunks])
    vectors[4] = np.array([0.9, 0.01, 0.01], dtype=np.float32)
    index.upsert(chunks, vectors)
    embedder.seen.clear()
    return Retriever(chunks, index, embedder, ReverseReranker(), "search: ")


def test_each_mode_uses_the_right_search(retriever):
    keyword, timings = retriever.retrieve("pipeline", RetrievalConfig("keyword"))
    assert {r.chunk.doc_id for r in keyword} == {"d1", "d4"}
    assert set(timings) == {"keyword"} and all(r.stage == "keyword" for r in keyword)

    semantic, timings = retriever.retrieve("how do I deploy", RetrievalConfig("semantic"))
    assert [r.chunk.doc_id for r in semantic[:3]] == ["d1", "d1", "d4"]
    assert set(timings) == {"embed", "semantic"}

    for mode in ("hybrid_rrf", "hybrid_weighted"):
        hybrid, timings = retriever.retrieve("deploy pipeline", RetrievalConfig(mode))
        assert top_documents(hybrid, 2) == ["d1", "d4"]
        assert set(timings) == {"keyword", "embed", "semantic"}
        assert hybrid[0].stage == "hybrid"


def test_query_instruction_and_supplied_vectors(retriever):
    retriever.retrieve("deploy", RetrievalConfig("semantic", instruct=True))
    retriever.retrieve("deploy", RetrievalConfig("semantic"))
    assert retriever._embedder.seen == ["search: deploy", "deploy"]

    vector = np.array([0.01, 1.0, 0.01], dtype=np.float32)
    results, timings = retriever.retrieve("deploy", RetrievalConfig("semantic"), vector)
    assert results[0].chunk.doc_id == "d2"  # the supplied vector decides, not the text
    assert "embed" not in timings and len(retriever._embedder.seen) == 2


def test_reranker_reorders_only_the_head(retriever):
    plain, _ = retriever.retrieve("deploy pipeline", RetrievalConfig("keyword"))
    reranked, timings = retriever.retrieve("deploy pipeline", RetrievalConfig("keyword", rerank=2))

    assert "rerank" in timings
    assert {r.chunk.chunk_id for r in reranked[:2]} == {r.chunk.chunk_id for r in plain[:2]}
    assert reranked[0].chunk.chunk_id == "d1:1"  # the longest passage of the two
    assert [r.stage for r in reranked[:2]] == ["rerank", "rerank"]
    assert [r.chunk.chunk_id for r in reranked[2:]] == [r.chunk.chunk_id for r in plain[2:]]


def test_top_documents_keeps_first_appearance_order(retriever):
    results, _ = retriever.retrieve("deploy pipeline", RetrievalConfig("keyword"))
    assert [r.chunk.doc_id for r in results].count("d1") == 2
    assert top_documents(results, 10) == ["d1", "d4"]
    assert top_documents(results, 1) == ["d1"]


# ---------------------------------------------------------------- runner


def test_evaluate_scores_only_questions_with_expected_documents(retriever):
    questions = [
        {"question_id": "q1", "question": "deploy rollback", "expected_doc_ids": ["d1"],
         "question_type": "basic"},
        {"question_id": "q2", "question": "invoice approval", "expected_doc_ids": ["d2", "d9"],
         "question_type": "basic"},
        {"question_id": "q3", "question": "holiday calendar", "expected_doc_ids": ["d1"],
         "question_type": "semantic"},
        {"question_id": "q4", "question": "who is the CEO", "expected_doc_ids": [],
         "question_type": "info_not_found"},
    ]  # fmt: skip
    vectors = {(q["question_id"], False): (np.ones(3, dtype=np.float32), 2.0) for q in questions}

    row = evaluate(retriever, RetrievalConfig("keyword"), questions, vectors)

    assert (row["questions"], row["unscored"]) == (3, 1)
    assert row["recall_at_5"] == pytest.approx((1 + 0.5 + 0) / 3, abs=1e-4)
    assert row["precision_at_5"] == pytest.approx((0.2 + 0.2 + 0) / 3, abs=1e-4)
    assert row["mrr"] == pytest.approx((1 + 1 + 0) / 3, abs=1e-4)
    assert row["recall_at_5_by_type"] == {"basic": 0.75, "semantic": 0.0}
    assert set(row["stage_p50_ms"]) == {"keyword"}

    hybrid = evaluate(retriever, RetrievalConfig("hybrid_rrf"), questions, vectors)
    assert set(hybrid["stage_p50_ms"]) == {"embed", "keyword", "semantic"}
    assert hybrid["stage_p50_ms"]["embed"] == 2.0  # the measured time for the question
    assert hybrid["p50_ms"] >= 2.0


def test_results_file_merges_runs_and_marks_one_chosen(tmp_path):
    path = tmp_path / "eval" / "results.json"
    save(path, [{"config": "A", "split": "dev", "mrr": 0.1, "chosen": False}], {"chunks": 5})
    save(
        path,
        [
            {"config": "A", "split": "dev", "mrr": 0.2, "chosen": False},
            {"config": "B", "split": "dev", "mrr": 0.3, "chosen": False},
        ],
        {"chunks": 5},
    )
    rows = json.loads(path.read_text())["rows"]
    assert [(r["config"], r["mrr"]) for r in rows] == [("A", 0.2), ("B", 0.3)]

    mark_chosen(path, "B")
    assert [r["chosen"] for r in json.loads(path.read_text())["rows"]] == [False, True]
    with pytest.raises(SystemExit):
        mark_chosen(path, "missing")


# ---------------------------------------------------------------- service and server


@pytest.fixture
def service(tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq

    from enterprise_rag.config import Settings
    from enterprise_rag.ingestion.connector import DatasetConnector
    from enterprise_rag.ingestion.index import ChunkStore
    from enterprise_rag.ingestion.pipeline import ingest
    from enterprise_rag.ingestion.redact import RegexRedactor
    from enterprise_rag.retrieval.service import SearchService

    docs = [
        {"doc_id": "d1", "source_type": "jira", "title": "Deploy rollback",
         "content": "steps:\\nRoll back the deploy. Contact ops@example.com\n\n" + "deploy " * 200},
        {"doc_id": "d2", "source_type": "jira", "title": "Invoice approval",
         "content": "Invoice approval needs two signatures."},
        {"doc_id": "d3", "source_type": "slack", "title": "general",
         "content": "holiday calendar is posted"},
    ]  # fmt: skip
    path = tmp_path / "documents.parquet"
    pq.write_table(pa.Table.from_pylist(docs), path)
    parts = {
        "connector": DatasetConnector(path),
        "redactor": RegexRedactor(),
        "embedder": AxisEmbedder(),
        "index": VectorIndex(QdrantClient(":memory:")),
        "store": ChunkStore(tmp_path / "chunks"),
    }
    settings = Settings(_env_file=None, data_dir=tmp_path, retrieval="hybrid_rrf", top_k=2)
    made = SearchService(
        settings, parts["store"], parts["index"], parts["embedder"], ReverseReranker(),
        parts["connector"], parts["redactor"],
    )  # fmt: skip
    return made, parts, settings, ingest


def test_search_before_and_after_ingestion(service):
    made, parts, _, ingest = service
    assert made.search("deploy")["refused"] is True  # nothing loaded yet

    ingest(["jira", "slack"], **parts, chunk_size=300, chunk_overlap=0)
    assert made.reload() == parts["store"].count()

    found = made.search("how do I roll back a deploy")
    assert found["refused"] is False
    assert [c["marker"] for c in found["citations"]] == [1, 2]  # top_k
    assert found["citations"][0]["doc_id"] == "d1"
    assert len({c["doc_id"] for c in found["citations"]}) == 2  # one source per document
    assert "[1] [2]" in found["answer"] and found["model"] == ""
    assert "example.com" not in json.dumps(found)
    assert {"keyword", "embed", "semantic", "total"} <= set(found["timings_ms"])


def test_document_is_served_redacted(service):
    made, *_ = service
    doc = made.document("d1")
    assert doc["title"] == "Deploy rollback" and doc["source_type"] == "jira"
    assert doc["content"].startswith("steps:\nRoll back the deploy. Contact [EMAIL]")
    assert made.document("missing") is None


def test_search_and_lookup_endpoints(service):
    from fastapi.testclient import TestClient

    from enterprise_rag.ingestion.jobs import JobManager
    from enterprise_rag.server import create_app

    made, parts, settings, ingest = service
    ingest(["jira", "slack"], **parts)
    made.reload()
    jobs = JobManager(lambda sources, on_progress: None)
    http = TestClient(create_app(settings, jobs, parts["index"].count, made))

    found = http.post(
        "/internal/search",
        json={"question": "invoice approval", "user_id": "u-eng", "groups": ["engineering"]},
    )
    assert found.status_code == 200
    assert found.json()["citations"][0]["doc_id"] == "d2"
    assert http.post("/internal/search", json={"question": ""}).status_code == 422

    assert http.post("/internal/documents/lookup", json={"doc_id": "d3"}).json()["title"] == (
        "general"
    )
    assert http.post("/internal/documents/lookup", json={"doc_id": "nope"}).status_code == 404


def test_browse_lists_only_indexed_documents(service):
    from fastapi.testclient import TestClient

    from enterprise_rag.ingestion.jobs import JobManager
    from enterprise_rag.server import create_app

    made, parts, settings, ingest = service
    assert made.list_documents("", "", 0, 50) == {"total": 0, "documents": []}

    ingest(["jira"], **parts)  # Slack is not ingested, so d3 must not be listed
    made.reload()
    page = made.list_documents("", "", 0, 50)
    assert [d["doc_id"] for d in page["documents"]] == ["d1", "d2"]  # sorted by title
    assert page["documents"][1] == {
        "doc_id": "d2", "source_type": "jira", "title": "Invoice approval", "chars": 38,
    }  # fmt: skip

    assert made.list_documents("", "APPROVAL invoice", 0, 50)["total"] == 1
    assert made.list_documents("slack", "", 0, 50)["total"] == 0
    paged = made.list_documents("jira", "", 1, 1)
    assert paged["total"] == 2 and [d["doc_id"] for d in paged["documents"]] == ["d2"]

    jobs = JobManager(lambda sources, on_progress: None)
    http = TestClient(create_app(settings, jobs, parts["index"].count, made))
    listed = http.post("/internal/documents/list", json={"query": "deploy"})
    assert listed.status_code == 200 and listed.json()["documents"][0]["doc_id"] == "d1"
    assert http.post("/internal/documents/list", json={"limit": 500}).status_code == 422
