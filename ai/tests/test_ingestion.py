import hashlib
from collections import Counter

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient

from enterprise_rag.config import Settings
from enterprise_rag.ingestion.chunking import chunk_document, embedding_text, normalise, split_text
from enterprise_rag.ingestion.connector import DatasetConnector
from enterprise_rag.ingestion.embed import CachedEmbedder
from enterprise_rag.ingestion.index import ChunkStore, VectorIndex
from enterprise_rag.ingestion.jobs import JobManager
from enterprise_rag.ingestion.pipeline import ingest
from enterprise_rag.ingestion.redact import NoRedactor, RegexRedactor
from enterprise_rag.models import Document
from enterprise_rag.server import create_app

# ---------------------------------------------------------------- chunking


def test_short_text_is_one_chunk_and_empty_text_is_none():
    assert split_text("one paragraph") == ["one paragraph"]
    assert split_text("") == []
    assert split_text("  \n\n  ") == []


def test_chunks_respect_size_and_keep_paragraphs_whole():
    messages = [f"user{i}: " + "word " * 30 for i in range(12)]
    chunks = split_text("\n\n".join(messages), size=400, overlap=0)

    assert len(chunks) > 1
    assert all(len(c) <= 400 for c in chunks)
    for message in messages:
        assert sum(message.strip() in c for c in chunks) == 1  # never split, never repeated


def test_overlap_repeats_the_previous_message():
    messages = [f"m{i} " + "x" * 90 for i in range(8)]
    chunks = split_text("\n\n".join(messages), size=300, overlap=120)

    for before, after in zip(chunks, chunks[1:], strict=False):
        last = before.split("\n\n")[-1]
        assert after.startswith(last)
    assert all(len(c) <= 300 for c in chunks)


def test_a_paragraph_longer_than_the_limit_is_split_at_spaces():
    text = "alpha " * 400
    chunks = split_text(text, size=200, overlap=0)
    assert all(len(c) <= 200 for c in chunks)
    assert "".join(chunks).replace("\n", "").replace(" ", "") == text.replace(" ", "")


def test_text_without_spaces_is_still_split():
    chunks = split_text("z" * 1050, size=500, overlap=0)
    assert [len(c) for c in chunks] == [500, 500, 50]


def test_normalise_turns_escaped_newlines_into_real_ones():
    assert normalise("Summary:\\n\\nImpact:\\n- one\r\n- two\n\n\n\nend") == (
        "Summary:\n\nImpact:\n- one\n- two\n\nend"
    )


def test_chunk_document_ids_and_embedding_text():
    doc = Document(doc_id="d1", source_type="jira", title="Outage", content="a\n\nb")
    chunks = chunk_document(doc, size=1, overlap=0)
    assert [c.chunk_id for c in chunks] == ["d1:0", "d1:1"]
    assert [c.position for c in chunks] == [0, 1]
    assert embedding_text(chunks[0]) == "Outage\n\na"


# ---------------------------------------------------------------- redaction


def test_redacts_emails_phones_ssns_and_valid_card_numbers():
    text = (
        "From: Ava Chen <ava.chen@redwoodinference.com>, call (415) 555-0132 or "
        "+1 415-555-0199. SSN 123-45-6789. Card 4111 1111 1111 1111."
    )
    out, counts = RegexRedactor().redact(text)

    assert out == (
        "From: Ava Chen <[EMAIL]>, call [PHONE] or [PHONE]. SSN [SSN]. Card [CARD]."
    )
    assert counts == Counter(EMAIL=1, PHONE=2, SSN=1, CARD=1)


@pytest.mark.parametrize(
    "text",
    [
        "Starting 2026-03-12 23:12 UTC",
        "see ENG-4825 and dsid_ae068ee4aa9640159427cd941bef0238",
        "retries to 10.18.4.22 (keystore proxy)",
        "order 1234 5678 9012 3456 shipped",  # fails the card checksum
        "p95 +400ms, 15% capacity loss, 10k tickets/mo",
    ],
)
def test_leaves_dates_ids_and_numbers_alone(text):
    assert RegexRedactor().redact(text) == (text, Counter())


# ---------------------------------------------------------------- embedding


class FakeEmbedder:
    """Deterministic vectors from a hash; counts what it was asked to embed."""

    name = "fake"
    dim = 8

    def __init__(self):
        self.seen: list[str] = []

    def embed(self, texts):
        self.seen.extend(texts)
        return [
            np.frombuffer(hashlib.sha256(t.encode()).digest()[:8], dtype=np.uint8).astype(
                np.float32
            )
            + 1
            for t in texts
        ]


def test_cache_embeds_each_text_once(tmp_path):
    inner = FakeEmbedder()
    cached = CachedEmbedder(inner, tmp_path / "cache.sqlite")

    first = cached.embed(["a", "b", "a"])
    assert inner.seen == ["a", "b"]
    assert np.array_equal(first[0], first[2])

    second = cached.embed(["b", "c"])
    assert inner.seen == ["a", "b", "c"]
    assert np.array_equal(second[0], first[1])
    assert (cached.hits, cached.misses) == (2, 3)
    cached.close()

    # The cache survives a restart.
    reopened = CachedEmbedder(FakeEmbedder(), tmp_path / "cache.sqlite")
    reopened.embed(["a", "b", "c"])
    assert reopened.misses == 0
    reopened.close()


def test_cache_is_separate_per_model(tmp_path):
    a, b = FakeEmbedder(), FakeEmbedder()
    b.name = "other-model"
    CachedEmbedder(a, tmp_path / "c.sqlite").embed(["text"])
    CachedEmbedder(b, tmp_path / "c.sqlite").embed(["text"])
    assert b.seen == ["text"]


# ---------------------------------------------------------------- pipeline


@pytest.fixture
def subset(tmp_path):
    docs = [
        {"doc_id": f"s{i}", "source_type": "slack", "title": "eng-infra",
         "content": "\n\n".join(f"user{j}: message {i}-{j} " + "pad " * 20 for j in range(6))}
        for i in range(5)
    ] + [
        {"doc_id": f"j{i}", "source_type": "jira", "title": f"Ticket {i}",
         "content": f"description:\\nReported by ops{i}@example.com\\n\\nImpact:\\n- outage {i}"}
        for i in range(3)
    ] + [{"doc_id": "empty", "source_type": "jira", "title": "Blank", "content": ""}]
    path = tmp_path / "documents.parquet"
    pq.write_table(pa.Table.from_pylist(docs), path)
    return path


def parts(tmp_path, subset):
    return {
        "connector": DatasetConnector(subset),
        "redactor": RegexRedactor(),
        "embedder": FakeEmbedder(),
        "index": VectorIndex(QdrantClient(":memory:")),
        "store": ChunkStore(tmp_path / "chunks"),
        "chunk_size": 300,
        "chunk_overlap": 0,
    }


def test_ingest_indexes_every_document(tmp_path, subset):
    p = parts(tmp_path, subset)
    seen = []
    progress = ingest(["slack", "jira"], **p, on_progress=lambda pr: seen.append(pr.processed))

    assert (progress.total, progress.processed, progress.failed) == (9, 9, 0)
    assert progress.chunks > 9  # the Slack documents split into several chunks
    assert p["index"].count() == progress.chunks == p["store"].count()
    assert seen[0] == 0 and seen[-1] == 9 and seen == sorted(seen)

    chunks = p["store"].load()
    assert {c.source_type for c in chunks} == {"slack", "jira"}
    assert not any(c.doc_id == "empty" for c in chunks)
    jira = next(c for c in chunks if c.doc_id == "j0")
    assert "[EMAIL]" in jira.text and "example.com" not in jira.text
    assert "\\n" not in jira.text
    assert progress.redactions["EMAIL"] == 3


def test_reingesting_replaces_and_leaves_other_sources(tmp_path, subset):
    p = parts(tmp_path, subset)
    first = ingest(["slack", "jira"], **p)
    again = ingest(["jira"], **{**p, "chunk_size": 40})  # different chunking for Jira only

    slack_chunks = sum(1 for c in p["store"].load() if c.source_type == "slack")
    assert again.total == 4
    assert p["index"].count() == slack_chunks + again.chunks == p["store"].count()
    assert again.chunks != first.chunks - slack_chunks  # old Jira chunks are gone, not added to


def test_index_is_restored_from_the_store_after_a_restart(tmp_path, subset):
    p = parts(tmp_path, subset)
    progress = ingest(["slack", "jira"], **p)

    fresh = VectorIndex(QdrantClient(":memory:"))  # a new process starts empty
    assert fresh.count() == 0
    assert fresh.restore(ChunkStore(tmp_path / "chunks")) == progress.chunks
    assert fresh.count() == progress.chunks

    saved = ChunkStore(tmp_path / "chunks").load_with_vectors()
    chunk, vector = saved[0]
    assert vector.dtype == np.float32 and vector.shape == (8,)
    assert np.array_equal(vector, FakeEmbedder().embed([embedding_text(chunk)])[0])
    assert VectorIndex(QdrantClient(":memory:")).restore(ChunkStore(tmp_path / "none")) == 0


def test_a_bad_document_is_counted_and_skipped(tmp_path, subset):
    class FailsOnOne(NoRedactor):
        def redact(self, text):
            if "outage 1" in text:
                raise ValueError("boom")
            return super().redact(text)

    p = {**parts(tmp_path, subset), "redactor": FailsOnOne()}
    progress = ingest(["jira"], **p)

    assert (progress.processed, progress.failed) == (4, 1)
    assert {c.doc_id for c in p["store"].load()} == {"j0", "j2"}


def test_ingest_stops_if_the_model_cannot_load(tmp_path, subset):
    class Broken(FakeEmbedder):
        @property
        def dim(self):
            raise RuntimeError("model download failed")

    with pytest.raises(RuntimeError):
        ingest(["jira"], **{**parts(tmp_path, subset), "embedder": Broken()})


# ---------------------------------------------------------------- server


def client(tmp_path, subset, token="secret", embedder=None):
    p = parts(tmp_path, subset)
    if embedder is not None:
        p["embedder"] = embedder
    jobs = JobManager(lambda sources, on_progress: ingest(sources, **p, on_progress=on_progress))
    settings = Settings(_env_file=None, data_dir=tmp_path, service_token=token)
    return TestClient(create_app(settings, jobs, p["index"].count)), jobs


def test_service_token_is_required(tmp_path, subset):
    http, _ = client(tmp_path, subset)
    assert http.get("/internal/health").status_code == 401
    wrong = http.get("/internal/health", headers={"Authorization": "Bearer wrong"})
    assert wrong.status_code == 401
    ok = http.get("/internal/health", headers={"Authorization": "Bearer secret"})
    assert ok.status_code == 200 and ok.json() == {"status": "ok", "indexed_chunks": 0}


def test_ingestion_job_runs_to_completion(tmp_path, subset):
    http, jobs = client(tmp_path, subset)
    auth = {"Authorization": "Bearer secret"}

    started = http.post("/internal/ingestion/jobs", json={"source_types": ["jira"]}, headers=auth)
    assert started.status_code == 202
    job_id = started.json()["id"]
    jobs.wait(timeout=30)

    job = http.get(f"/internal/ingestion/jobs/{job_id}", headers=auth).json()
    assert job["status"] == "completed"
    assert (job["total"], job["processed"], job["failed"]) == (4, 4, 0)
    assert job["chunks"] > 0 and "error" not in job
    assert http.get("/internal/health", headers=auth).json()["indexed_chunks"] == job["chunks"]


def test_failed_job_reports_an_error_without_internals(tmp_path, subset):
    class Broken(FakeEmbedder):
        @property
        def dim(self):
            raise RuntimeError("secret path C:/models")

    http, jobs = client(tmp_path, subset, token="", embedder=Broken())
    job_id = http.post("/internal/ingestion/jobs", json={"source_types": ["jira"]}).json()["id"]
    jobs.wait(timeout=30)

    job = http.get(f"/internal/ingestion/jobs/{job_id}").json()
    assert job["status"] == "failed"
    assert job["error"] == "Ingestion stopped: RuntimeError"


def test_bad_requests(tmp_path, subset):
    http, _ = client(tmp_path, subset, token="")
    assert http.post("/internal/ingestion/jobs", json={"source_types": []}).status_code == 422
    assert http.get("/internal/ingestion/jobs/nope").status_code == 404
    assert http.post("/internal/search", json={"question": "x"}).status_code == 501
    assert http.post("/internal/search", json={}).status_code == 422
