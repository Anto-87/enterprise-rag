"""Where chunks are stored for search.

Two stores, written together:
- `VectorIndex`: vectors in Qdrant, for semantic search.
- `ChunkStore`: chunk text and vectors in Parquet, one file per source. It is
  the durable copy: the keyword (BM25) index is built from it, and an in-memory
  Qdrant is refilled from it at startup.

Qdrant's embedded on-disk mode commits every point separately, which made
ingestion several times slower than the embedding itself. So without a Qdrant
server the index lives in memory and this Parquet store provides persistence.

Both carry each chunk's access groups, so the access filter can run inside
retrieval.
"""

import threading
import uuid
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from qdrant_client import QdrantClient
from qdrant_client import models as qm

from enterprise_rag.models import Chunk

_NAMESPACE = uuid.UUID("6f1c7d0e-3d1b-4a53-9a51-6f3c2a8f1e11")


def point_id(chunk_id: str) -> str:
    """Qdrant needs UUID or integer IDs; derive a stable one from the chunk ID."""
    return str(uuid.uuid5(_NAMESPACE, chunk_id))


class VectorIndex:
    def __init__(self, client: QdrantClient, collection: str = "chunks") -> None:
        self._client = client
        self._collection = collection
        # Qdrant's local mode is not safe for concurrent use.
        self._lock = threading.RLock()

    def ensure(self, dim: int) -> None:
        """Create the collection, or rebuild it if the vector size changed."""
        with self._lock:
            if self._client.collection_exists(self._collection):
                current = self._client.get_collection(self._collection).config.params.vectors.size
                if current == dim:
                    return
                self._client.delete_collection(self._collection)
            self._client.create_collection(
                self._collection,
                vectors_config=qm.VectorParams(size=dim, distance=qm.Distance.COSINE),
            )

    def delete_sources(self, source_types: Sequence[str]) -> None:
        with self._lock:
            if not self._client.collection_exists(self._collection):
                return
            self._client.delete(
                self._collection,
                points_selector=qm.FilterSelector(
                    filter=qm.Filter(
                        must=[
                            qm.FieldCondition(
                                key="source_type", match=qm.MatchAny(any=list(source_types))
                            )
                        ]
                    )
                ),
            )

    def upsert(self, chunks: Sequence[Chunk], vectors: Sequence[np.ndarray]) -> None:
        if not chunks:
            return
        points = [
            qm.PointStruct(
                id=point_id(c.chunk_id),
                vector=np.asarray(v, dtype=np.float32).tolist(),
                payload={
                    "chunk_id": c.chunk_id,
                    "doc_id": c.doc_id,
                    "source_type": c.source_type,
                    "title": c.title,
                    "position": c.position,
                    "access_groups": sorted(c.access_groups),
                },
            )
            for c, v in zip(chunks, vectors, strict=True)
        ]
        with self._lock:
            self._client.upsert(self._collection, points=points)

    def count(self) -> int:
        with self._lock:
            if not self._client.collection_exists(self._collection):
                return 0
            return self._client.count(self._collection, exact=True).count

    def search(self, vector: np.ndarray, limit: int) -> list[tuple[str, float]]:
        """Chunk IDs closest in meaning to the vector, with scores, best first."""
        with self._lock:
            if not self._client.collection_exists(self._collection):
                return []
            points = self._client.query_points(
                self._collection,
                query=np.asarray(vector, dtype=np.float32).tolist(),
                limit=limit,
                with_payload=["chunk_id"],
            ).points
        return [(p.payload["chunk_id"], float(p.score)) for p in points]

    def restore(self, store: "ChunkStore") -> int:
        """Refill the index from the Parquet store. Returns the chunks loaded."""
        saved = store.load_with_vectors()
        if not saved:
            return 0
        self.ensure(len(saved[0][1]))
        for start in range(0, len(saved), 1000):
            part = saved[start : start + 1000]
            self.upsert([c for c, _ in part], [v for _, v in part])
        return len(saved)


_SCHEMA = pa.schema(
    [
        ("chunk_id", pa.string()),
        ("doc_id", pa.string()),
        ("source_type", pa.string()),
        ("title", pa.string()),
        ("text", pa.string()),
        ("position", pa.int32()),
        ("access_groups", pa.list_(pa.string())),
        ("vector", pa.list_(pa.float32())),
    ]
)


class ChunkStore:
    def __init__(self, directory: Path) -> None:
        self._dir = directory

    def write(
        self, source_type: str, chunks: Sequence[Chunk], vectors: Sequence[np.ndarray]
    ) -> None:
        """Replace everything stored for one source."""
        self._dir.mkdir(parents=True, exist_ok=True)
        rows = [
            {
                **c.model_dump(exclude={"access_groups"}),
                "access_groups": sorted(c.access_groups),
                "vector": np.asarray(v, dtype=np.float32),
            }
            for c, v in zip(chunks, vectors, strict=True)
        ]
        # Write to a temporary file first, so a crash never leaves half a file.
        target = self._dir / f"{source_type}.parquet"
        temporary = target.with_suffix(".tmp")
        pq.write_table(pa.Table.from_pylist(rows, schema=_SCHEMA), temporary)
        temporary.replace(target)

    def load(self) -> list[Chunk]:
        return [chunk for chunk, _ in self.load_with_vectors()]

    def load_with_vectors(self) -> list[tuple[Chunk, np.ndarray]]:
        out: list[tuple[Chunk, np.ndarray]] = []
        for path in sorted(self._dir.glob("*.parquet")):
            table = pq.read_table(path)
            vectors = table.column("vector").to_numpy(zero_copy_only=False)
            for row, vector in zip(
                table.drop_columns(["vector"]).to_pylist(), vectors, strict=True
            ):
                chunk = Chunk(**{**row, "access_groups": frozenset(row["access_groups"])})
                out.append((chunk, np.asarray(vector, dtype=np.float32)))
        return out

    def count(self) -> int:
        return sum(pq.read_metadata(p).num_rows for p in self._dir.glob("*.parquet"))
