"""Reranking: a slower model that reads the question and a passage together."""

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol


class Reranker(Protocol):
    def score(self, question: str, passages: Sequence[str]) -> list[float]: ...


class FastEmbedReranker:
    """A local cross-encoder. Downloaded on first use."""

    def __init__(self, model: str, cache_dir: Path) -> None:
        self._name = model
        self._cache_dir = cache_dir
        self._model = None

    def score(self, question: str, passages: Sequence[str]) -> list[float]:
        if not passages:
            return []
        if self._model is None:
            import truststore
            from fastembed.rerank.cross_encoder import TextCrossEncoder

            truststore.inject_into_ssl()  # use the system certificates for the download
            self._model = TextCrossEncoder(self._name, cache_dir=str(self._cache_dir))
        return [float(s) for s in self._model.rerank(question, list(passages))]
