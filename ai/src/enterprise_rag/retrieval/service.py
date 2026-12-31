"""What the server does with a question: retrieve passages, then write an answer.

The answer is written by the language model chosen in the UI and must cite the
retrieved passages. With no model set up, the passages are returned on their own.

Access groups are not applied yet (stage 4): the user's groups are accepted
and ignored, and every document is readable.
"""

import logging
import threading
import time

from enterprise_rag.config import Settings
from enterprise_rag.generation.answer import SYSTEM_PROMPT, build_user_message, check_answer
from enterprise_rag.generation.llm import LLMError
from enterprise_rag.generation.settings import LLMSettings
from enterprise_rag.ingestion.chunking import normalise
from enterprise_rag.ingestion.connector import DatasetConnector
from enterprise_rag.ingestion.embed import Embedder
from enterprise_rag.ingestion.index import ChunkStore, VectorIndex
from enterprise_rag.ingestion.redact import Redactor
from enterprise_rag.retrieval.rerank import Reranker
from enterprise_rag.retrieval.retriever import RetrievalConfig, Retriever

log = logging.getLogger(__name__)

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
        llm: LLMSettings | None = None,
    ) -> None:
        self._config = RetrievalConfig.parse(settings.retrieval)
        self._settings = settings
        self._store = store
        self._index = index
        self._embedder = embedder
        self._reranker = reranker
        self._connector = connector
        self._redactor = redactor
        self._llm = llm
        self._lock = threading.Lock()
        self._retriever: Retriever | None = None
        self._catalogue: list[dict] = []

    def reload(self) -> int:
        """Rebuild the keyword index from the chunk store. Call after ingestion."""
        chunks = self._store.load()
        # Only documents that are indexed can be browsed, with redacted titles.
        indexed = {c.doc_id for c in chunks}
        catalogue = [
            {**entry, "title": self._redactor.redact(entry["title"])[0]}
            for entry in self._connector.catalogue()
            if entry["doc_id"] in indexed
        ]
        catalogue.sort(key=lambda e: (e["source_type"], e["title"].lower(), e["doc_id"]))
        retriever = Retriever(
            chunks,
            self._index,
            self._embedder,
            self._reranker,
            self._settings.query_instruction,
        )
        with self._lock:
            self._retriever = retriever
            self._catalogue = catalogue
        return len(retriever)

    def list_documents(self, source_type: str, query: str, offset: int, limit: int) -> dict:
        """One page of the indexed documents, filtered by source and title words."""
        with self._lock:
            catalogue = self._catalogue
        words = query.lower().split()
        matches = [
            entry
            for entry in catalogue
            if (not source_type or entry["source_type"] == source_type)
            and all(word in entry["title"].lower() for word in words)
        ]
        return {"total": len(matches), "documents": matches[offset : offset + limit]}

    def search(self, question: str) -> dict:
        with self._lock:
            retriever = self._retriever
        started = time.perf_counter()
        results, timings = retriever.retrieve(question, self._config) if retriever else ([], {})

        # One source per document: its best passage.
        citations: list[dict] = []
        passages: list[dict] = []  # what the model reads: the whole passage
        for result in results:
            chunk = result.chunk
            if any(c["doc_id"] == chunk.doc_id for c in citations):
                continue
            citation = {
                "marker": len(citations) + 1,
                "chunk_id": chunk.chunk_id,
                "doc_id": chunk.doc_id,
                "title": chunk.title,
                "source_type": chunk.source_type,
                "snippet": _snippet(chunk.text),
            }
            citations.append(citation)
            passages.append({**citation, "text": chunk.text})
            if len(citations) == self._settings.top_k:
                break

        timings = {stage: round(ms, 1) for stage, ms in timings.items()}

        def reply(answer: str, refused: bool, sources: list[dict], model: str = "") -> dict:
            timings["total"] = round((time.perf_counter() - started) * 1000, 1)
            return {
                "answer": answer,
                "refused": refused,
                "citations": sources,
                "timings_ms": timings,
                "model": model,
            }

        if not citations:
            return reply("No matching documents were found.", True, [])

        markers = " ".join(f"[{c['marker']}]" for c in citations)
        current = self._llm.current() if self._llm else None
        if current is None:
            return reply(
                "No language model is set up, so there is no written answer. Choose one on "
                f"the Model screen. These are the most relevant sources: {markers}",
                False,
                citations,
            )

        llm, model = current
        generate_started = time.perf_counter()
        try:
            completion = llm.generate(
                SYSTEM_PROMPT,
                build_user_message(question, passages),
                self._settings.answer_max_tokens,
            )
        except LLMError as error:
            log.warning("generation failed: %s (%s)", error.kind, model)
            return reply(
                f"The answer could not be written. {error} "
                f"These are the most relevant sources: {markers}",
                False,
                citations,
                model,
            )
        timings["generate"] = round((time.perf_counter() - generate_started) * 1000, 1)

        answer = check_answer(completion.text, {c["marker"] for c in citations}, completion.refused)
        if answer.refused:
            # The closest passages are still listed, so the refusal can be checked.
            return reply(answer.text, True, citations, model)
        if not answer.cited:
            return reply(
                f"{answer.text}\n\nThis answer cites no source, so it could not be checked "
                f"against the documents. The closest sources are: {markers}",
                False,
                citations,
                model,
            )
        # Only the sources the answer relies on, in their original numbering.
        return reply(
            answer.text, False, [c for c in citations if c["marker"] in answer.cited], model
        )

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
