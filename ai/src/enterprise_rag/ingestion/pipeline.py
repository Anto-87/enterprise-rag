"""The ingestion pipeline: connect, chunk, redact, embed, index."""

import logging
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from itertools import batched

from enterprise_rag.ingestion.chunking import chunk_document, embedding_text, normalise
from enterprise_rag.ingestion.connector import Connector
from enterprise_rag.ingestion.embed import Embedder
from enterprise_rag.ingestion.index import ChunkStore, VectorIndex
from enterprise_rag.ingestion.redact import Redactor
from enterprise_rag.models import Chunk, Document

log = logging.getLogger(__name__)


@dataclass
class Progress:
    total: int = 0
    processed: int = 0
    chunks: int = 0
    failed: int = 0
    redactions: Counter[str] = field(default_factory=Counter)
    # Seconds spent in each step, summed over the run.
    seconds: Counter[str] = field(default_factory=Counter)


def ingest(
    source_types: Sequence[str],
    *,
    connector: Connector,
    redactor: Redactor,
    embedder: Embedder,
    index: VectorIndex,
    store: ChunkStore,
    chunk_size: int = 1000,
    chunk_overlap: int = 150,
    batch_docs: int = 8,
    on_progress: Callable[[Progress], None] = lambda _p: None,
) -> Progress:
    """Ingest the given sources, replacing whatever was indexed for them.

    A document that cannot be processed is counted as failed and skipped; the
    run continues. A failure to load the embedding model stops the run.
    """
    progress = Progress(total=connector.count(source_types))
    on_progress(progress)
    index.ensure(embedder.dim)  # loads the model; raises if it cannot

    for source_type in source_types:
        index.delete_sources([source_type])
        kept: list[Chunk] = []
        kept_vectors: list = []

        for docs in batched(connector.documents([source_type]), batch_docs, strict=False):
            chunks: list[Chunk] = []
            started = time.perf_counter()
            for doc in docs:
                try:
                    chunks.extend(_prepare(doc, redactor, chunk_size, chunk_overlap, progress))
                except Exception:
                    log.exception("could not prepare document %s", doc.doc_id)
                    progress.failed += 1
            prepared = time.perf_counter()
            progress.seconds["prepare"] += prepared - started
            try:
                vectors = embedder.embed([embedding_text(c) for c in chunks]) if chunks else []
                embedded = time.perf_counter()
                progress.seconds["embed"] += embedded - prepared
                index.upsert(chunks, vectors)
                progress.seconds["index"] += time.perf_counter() - embedded
                kept.extend(chunks)
                kept_vectors.extend(vectors)
                progress.chunks += len(chunks)
            except Exception:
                log.exception("could not index a batch of %d documents", len(docs))
                progress.failed += len({c.doc_id for c in chunks})
            progress.processed += len(docs)
            on_progress(progress)

        store.write(source_type, kept, kept_vectors)
        log.info(
            "ingested %s: %d chunks; seconds so far %s",
            source_type,
            len(kept),
            {step: round(s, 1) for step, s in progress.seconds.items()},
        )
    return progress


def _prepare(
    doc: Document, redactor: Redactor, size: int, overlap: int, progress: Progress
) -> list[Chunk]:
    content, found = redactor.redact(normalise(doc.content))
    title, found_in_title = redactor.redact(doc.title)
    progress.redactions.update(found + found_in_title)
    redacted = doc.model_copy(update={"content": content, "title": title})
    return chunk_document(redacted, size, overlap)
