"""Find the chunks most likely to answer a question.

Every configuration is a `RetrievalConfig`, so the experiment runner and the
server use the same code path.

Access groups are not applied yet (stage 4): every chunk is searchable.
"""

import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np

from enterprise_rag.ingestion.chunking import embedding_text
from enterprise_rag.ingestion.embed import Embedder
from enterprise_rag.ingestion.index import VectorIndex
from enterprise_rag.models import Chunk, RetrievalResult
from enterprise_rag.retrieval.keyword import KeywordIndex
from enterprise_rag.retrieval.rerank import Reranker

Mode = Literal["keyword", "semantic", "hybrid_rrf", "hybrid_weighted"]


@dataclass(frozen=True)
class RetrievalConfig:
    mode: Mode = "hybrid_rrf"
    # hybrid_weighted only: share of the score that comes from semantic search.
    alpha: float = 0.5
    # Chunks taken from each of keyword and semantic search before fusing.
    candidates: int = 50
    # How many of the best chunks the reranker re-orders. 0 turns it off.
    rerank: int = 0
    # Put the embedding model's search instruction in front of the question.
    instruct: bool = False

    @property
    def name(self) -> str:
        base = {
            "keyword": "Keyword (BM25)",
            "semantic": "Semantic",
            "hybrid_rrf": "Hybrid (RRF)",
            "hybrid_weighted": f"Hybrid (semantic weight {self.alpha:g})",
        }[self.mode]
        if self.instruct:
            base += ", query instruction"
        return f"{base} + rerank top {self.rerank}" if self.rerank else base

    @classmethod
    def parse(cls, text: str) -> "RetrievalConfig":
        """Read "mode[:alpha][+instruct][+rerankN]", e.g. "hybrid_weighted:0.7+rerank20"."""
        head, *options = text.split("+")
        mode, _, alpha = head.partition(":")
        rerank = next((int(o.removeprefix("rerank")) for o in options if o != "instruct"), 0)
        return cls(
            mode=mode,  # type: ignore[arg-type]
            alpha=float(alpha or 0.5),
            rerank=rerank,
            instruct="instruct" in options,
        )


def rrf(rankings: Sequence[Sequence[str]], k: int = 60) -> list[tuple[str, float]]:
    """Reciprocal rank fusion: reward chunks ranked high in any list."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, chunk_id in enumerate(ranking, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: -item[1])


def weighted(
    keyword: Sequence[tuple[str, float]], semantic: Sequence[tuple[str, float]], alpha: float
) -> list[tuple[str, float]]:
    """Scale each list's scores to 0..1, then mix them."""

    def scaled(hits: Sequence[tuple[str, float]]) -> dict[str, float]:
        if not hits:
            return {}
        values = [s for _, s in hits]
        low, span = min(values), (max(values) - min(values)) or 1.0
        # The worst candidate still beats a chunk the list did not return.
        return {cid: 0.1 + 0.9 * (s - low) / span for cid, s in hits}

    kw, sem = scaled(keyword), scaled(semantic)
    scores = {
        cid: alpha * sem.get(cid, 0.0) + (1 - alpha) * kw.get(cid, 0.0) for cid in {**kw, **sem}
    }
    return sorted(scores.items(), key=lambda item: -item[1])


class Retriever:
    def __init__(
        self,
        chunks: Sequence[Chunk],
        vectors: VectorIndex,
        embedder: Embedder,
        reranker: Reranker | None = None,
        query_instruction: str = "",
    ) -> None:
        self._chunks = {c.chunk_id: c for c in chunks}
        self._keyword = KeywordIndex(chunks)
        self._vectors = vectors
        self._embedder = embedder
        self._reranker = reranker
        self._instruction = query_instruction

    def __len__(self) -> int:
        return len(self._chunks)

    def query_text(self, question: str, config: RetrievalConfig) -> str:
        """The text that is embedded for semantic search."""
        return self._instruction + question if config.instruct else question

    def retrieve(
        self,
        question: str,
        config: RetrievalConfig,
        query_vector: np.ndarray | None = None,
    ) -> tuple[list[RetrievalResult], dict[str, float]]:
        """Return chunks, best first, and the milliseconds each stage took.

        `query_vector` lets the experiment runner embed each question once.
        """
        timings: dict[str, float] = {}
        keyword: list[tuple[str, float]] = []
        semantic: list[tuple[str, float]] = []

        if config.mode != "semantic":
            started = time.perf_counter()
            keyword = self._keyword.search(question, config.candidates)
            timings["keyword"] = _ms(started)
        if config.mode != "keyword":
            if query_vector is None:
                started = time.perf_counter()
                query_vector = self._embedder.embed([self.query_text(question, config)])[0]
                timings["embed"] = _ms(started)
            started = time.perf_counter()
            semantic = self._vectors.search(query_vector, config.candidates)
            timings["semantic"] = _ms(started)

        if config.mode == "keyword":
            ranked, stage = keyword, "keyword"
        elif config.mode == "semantic":
            ranked, stage = semantic, "semantic"
        elif config.mode == "hybrid_rrf":
            ranked = rrf([[c for c, _ in keyword], [c for c, _ in semantic]])
            stage = "hybrid"
        else:
            ranked, stage = weighted(keyword, semantic, config.alpha), "hybrid"

        # A chunk can be re-ingested between the two lookups; skip unknown IDs.
        results = [
            RetrievalResult(chunk=self._chunks[cid], score=score, stage=stage)
            for cid, score in ranked
            if cid in self._chunks
        ]

        if config.rerank and self._reranker is not None and results:
            started = time.perf_counter()
            head, tail = results[: config.rerank], results[config.rerank :]
            scores = self._reranker.score(question, [embedding_text(r.chunk) for r in head])
            order = sorted(range(len(head)), key=lambda i: -scores[i])
            results = [
                RetrievalResult(chunk=head[i].chunk, score=scores[i], stage="rerank") for i in order
            ] + tail
            timings["rerank"] = _ms(started)

        return results, timings


def top_documents(results: Sequence[RetrievalResult], k: int) -> list[str]:
    """The first `k` distinct documents, in the order their best chunk appears."""
    seen: list[str] = []
    for result in results:
        if result.chunk.doc_id not in seen:
            seen.append(result.chunk.doc_id)
            if len(seen) == k:
                break
    return seen


def _ms(started: float) -> float:
    return (time.perf_counter() - started) * 1000
