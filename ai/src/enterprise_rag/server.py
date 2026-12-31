"""The internal HTTP service. Only the Go API calls it.

Endpoints (the contract is mirrored in api/internal/ai/client.go):

    GET  /internal/health
    POST /internal/ingestion/jobs
    GET  /internal/ingestion/jobs/{id}
    POST /internal/search              retrieved passages; no generated answer yet
    POST /internal/documents/lookup
    POST /internal/documents/list      browse the indexed documents
"""

import hmac
import logging
from collections.abc import Callable

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field
from qdrant_client import QdrantClient

from enterprise_rag.config import Settings, get_settings
from enterprise_rag.ingestion.connector import DatasetConnector
from enterprise_rag.ingestion.embed import CachedEmbedder, FastEmbedEmbedder
from enterprise_rag.ingestion.index import ChunkStore, VectorIndex
from enterprise_rag.ingestion.jobs import JobManager
from enterprise_rag.ingestion.pipeline import Progress, ingest
from enterprise_rag.ingestion.redact import NoRedactor, RegexRedactor
from enterprise_rag.retrieval.rerank import FastEmbedReranker
from enterprise_rag.retrieval.service import SearchService

log = logging.getLogger(__name__)


class IngestionRequest(BaseModel):
    source_types: list[str] = Field(min_length=1)


class SearchRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    # Verified by the Go API. Not used until access groups exist (stage 4).
    user_id: str = ""
    groups: list[str] = []
    request_id: str = ""


class DocumentRequest(BaseModel):
    doc_id: str = Field(min_length=1, max_length=200)
    user_id: str = ""
    groups: list[str] = []


class DocumentListRequest(BaseModel):
    source_type: str = Field(default="", max_length=50)
    query: str = Field(default="", max_length=200)  # words that must be in the title
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=50, ge=1, le=100)
    user_id: str = ""
    groups: list[str] = []


def require_service_token(settings: Settings) -> Callable[..., None]:
    """Reject callers that do not present the token shared with the Go API."""

    def check(authorization: str = Header(default="")) -> None:
        if not settings.service_token:
            return  # development only; a warning is logged at startup
        expected = f"Bearer {settings.service_token}"
        if not hmac.compare_digest(authorization.encode(), expected.encode()):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid service token")

    return check


def create_app(
    settings: Settings,
    jobs: JobManager,
    indexed_chunks: Callable[[], int],
    search_service: SearchService | None = None,
) -> FastAPI:
    app = FastAPI(
        title="Enterprise RAG AI service",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        dependencies=[Depends(require_service_token(settings))],
    )

    @app.get("/internal/health")
    def health() -> dict:
        return {"status": "ok", "indexed_chunks": indexed_chunks()}

    @app.post("/internal/ingestion/jobs", status_code=status.HTTP_202_ACCEPTED)
    def start_ingestion(body: IngestionRequest) -> dict:
        return jobs.start(body.source_types).to_dict()

    @app.get("/internal/ingestion/jobs/{job_id}")
    def ingestion_job(job_id: str) -> dict:
        job = jobs.get(job_id)
        if job is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")
        return job.to_dict()

    @app.post("/internal/search")
    def search(body: SearchRequest) -> dict:
        if search_service is None:
            raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, "search is not available")
        return search_service.search(body.question)

    @app.post("/internal/documents/lookup")
    def lookup(body: DocumentRequest) -> dict:
        if search_service is None:
            raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, "lookup is not available")
        document = search_service.document(body.doc_id)
        if document is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
        return document

    @app.post("/internal/documents/list")
    def list_documents(body: DocumentListRequest) -> dict:
        if search_service is None:
            raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, "browsing is not available")
        return search_service.list_documents(body.source_type, body.query, body.offset, body.limit)

    return app


def build(settings: Settings) -> FastAPI:
    """Wire the real components together."""
    settings.index_dir.mkdir(parents=True, exist_ok=True)
    store = ChunkStore(settings.index_dir / "chunks")
    if settings.qdrant_url:
        index = VectorIndex(QdrantClient(url=settings.qdrant_url))
    else:
        index = VectorIndex(QdrantClient(":memory:"))
        log.info("restored %d chunks into the in-memory vector index", index.restore(store))
    embedder = CachedEmbedder(
        FastEmbedEmbedder(settings.embedding_model, settings.models_dir, settings.embed_batch_size),
        settings.index_dir / "embedding-cache.sqlite",
    )
    connector = DatasetConnector(settings.subset_dir / "documents.parquet")
    redactor = RegexRedactor() if settings.redact_pii else NoRedactor()

    search_service = SearchService(
        settings,
        store,
        index,
        embedder,
        FastEmbedReranker(settings.rerank_model, settings.models_dir),
        connector,
        redactor,
    )
    log.info("search ready over %d chunks (%s)", search_service.reload(), settings.retrieval)

    def run(source_types, on_progress) -> Progress:
        progress = _ingest(source_types, on_progress)
        search_service.reload()  # the keyword index is built from the new chunks
        return progress

    def _ingest(source_types, on_progress) -> Progress:
        return ingest(
            source_types,
            connector=connector,
            redactor=redactor,
            embedder=embedder,
            index=index,
            store=store,
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
            batch_docs=settings.ingest_batch_docs,
            on_progress=on_progress,
        )

    return create_app(settings, JobManager(run), index.count, search_service)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = get_settings()
    if not settings.service_token:
        log.warning("AI_SERVICE_TOKEN is not set; the service accepts unauthenticated calls")
    uvicorn.run(build(settings), host=settings.host, port=settings.port, log_level="info")


if __name__ == "__main__":
    main()
