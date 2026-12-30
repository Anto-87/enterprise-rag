"""What the server does with a question, until answers are generated.

Stage 3 adds generation. For now a search returns the retrieved passages as
numbered sources, so retrieval can be seen and judged in the UI.

Access groups are not applied yet (stage 4): the user's groups are accepted
and ignored, and every document is readable.
"""

import threading
import time

from enterprise_rag.config import Settings
from enterprise_rag.ingestion.chunking import normalise
from enterprise_rag.ingestion.connector import DatasetConnector
from enterprise_rag.ingestion.embed import Embedder
from enterprise_rag.ingestion.index import ChunkStore, VectorIndex
from enterprise_rag.ingestion.redact import Redactor
from enterprise_rag.retrieval.rerank import Reranker
from enterprise_rag.retrieval.retriever import RetrievalConfig, Retriever

SNIPPET_CHARS = 300


class SearchService:
    def __init__(
        self,
        settings: Settings,
        store: ChunkStore,
        index: VectorIndex,
        embedder: Embedder,
        reranker: Reranker,
        connector: DatasetConnector,
        redactor: Redactor,
    ) -> None:
        self._config = RetrievalConfig.parse(settings.retrieval)
        self._settings = settings
        self._store = store
        self._index = index
        self._embedder = embedder
        self._reranker = reranker
        self._connector = connector
        self._redactor = redactor
        self._lock = threading.Lock()
        self._retriever: Retriever | None = None

    def reload(self) -> int:
        """Rebuild the keyword index from the chunk store. Call after ingestion."""
        retriever = Retriever(
            self._store.load(),
            self._index,
            self._embedder,
            self._reranker,
            self._settings.query_instruction,
        )
        with self._lock:
            self._retriever = retriever
        return len(retriever)

    def search(self, question: str) -> dict:
        with self._lock:
            retriever = self._retriever
        started = time.perf_counter()
        results, timings = retriever.retrieve(question, self._config) if retriever else ([], {})

        # One source per document: its best passage.
        citations: list[dict] = []
        for result in results:
            chunk = result.chunk
            if any(c["doc_id"] == chunk.doc_id for c in citations):
                continue
            citations.append(
                {
                    "marker": len(citations) + 1,
                    "chunk_id": chunk.chunk_id,
                    "doc_id": chunk.doc_id,
                    "title": chunk.title,
                    "source_type": chunk.source_type,
                    "snippet": _snippet(chunk.text),
                }
            )
            if len(citations) == self._settings.top_k:
                break

        timings = {stage: round(ms, 1) for stage, ms in timings.items()}
        timings["total"] = round((time.perf_counter() - started) * 1000, 1)
        if not citations:
            return {
                "answer": "No matching documents were found.",
                "refused": True,
                "citations": [],
                "timings_ms": timings,
            }
        markers = " ".join(f"[{c['marker']}]" for c in citations)
        return {
            "answer": (
                "Answer generation is not built yet. These are the most relevant "
                f"sources found for your question: {markers}"
            ),
            "refused": False,
            "citations": citations,
            "timings_ms": timings,
        }

    def document(self, doc_id: str) -> dict | None:
        """The document as it was indexed: normalised and redacted."""
        doc = self._connector.get(doc_id)
        if doc is None:
            return None
        content, _ = self._redactor.redact(normalise(doc.content))
        title, _ = self._redactor.redact(doc.title)
        return {
            "doc_id": doc.doc_id,
            "title": title,
            "source_type": doc.source_type,
            "content": content,
        }


def _snippet(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= SNIPPET_CHARS else text[:SNIPPET_CHARS].rsplit(" ", 1)[0] + "…"
