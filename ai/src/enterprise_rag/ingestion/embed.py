"""Turn text into vectors, and remember vectors already computed."""

import hashlib
import sqlite3
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

import numpy as np


class Embedder(Protocol):
    name: str

    @property
    def dim(self) -> int: ...

    def embed(self, texts: Sequence[str]) -> list[np.ndarray]: ...


class FastEmbedEmbedder:
    """A local ONNX embedding model. Loaded (and downloaded) on first use."""

    def __init__(self, model: str, cache_dir: Path, batch_size: int = 64) -> None:
        self.name = model
        self._cache_dir = cache_dir
        self._batch_size = batch_size
        self._model = None
        self._dim: int | None = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._model is None:
                # Use the operating system's certificate store, so the model
                # download works on networks that inspect HTTPS traffic.
                import truststore

                truststore.inject_into_ssl()
                from fastembed import TextEmbedding

                self._cache_dir.mkdir(parents=True, exist_ok=True)
                self._model = TextEmbedding(self.name, cache_dir=str(self._cache_dir))
                self._dim = len(next(iter(self._model.embed(["dimension probe"]))))
        return self._model

    @property
    def dim(self) -> int:
        self._load()
        assert self._dim is not None
        return self._dim

    def embed(self, texts: Sequence[str]) -> list[np.ndarray]:
        model = self._load()
        return [
            np.asarray(v, dtype=np.float32)
            for v in model.embed(list(texts), batch_size=self._batch_size)
        ]


class CachedEmbedder:
    """Wraps an embedder with an on-disk cache keyed by model and text.

    Unchanged chunks are never embedded twice, which makes re-running
    ingestion fast and is what incremental sync will rely on later.
    """

    def __init__(self, inner: Embedder, path: Path) -> None:
        self._inner = inner
        self.name = inner.name
        self.hits = 0
        self.misses = 0
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("CREATE TABLE IF NOT EXISTS vectors (key TEXT PRIMARY KEY, vector BLOB)")
        self._lock = threading.Lock()

    @property
    def dim(self) -> int:
        return self._inner.dim

    def _key(self, text: str) -> str:
        return hashlib.sha256(f"{self.name}\0{text}".encode()).hexdigest()

    def embed(self, texts: Sequence[str]) -> list[np.ndarray]:
        keys = [self._key(t) for t in texts]
        found: dict[str, np.ndarray] = {}
        with self._lock:
            for start in range(0, len(keys), 500):  # stay under SQLite's variable limit
                part = keys[start : start + 500]
                marks = ",".join("?" * len(part))
                for key, blob in self._db.execute(
                    f"SELECT key, vector FROM vectors WHERE key IN ({marks})", part
                ):
                    found[key] = np.frombuffer(blob, dtype=np.float32)

        missing = {k: t for k, t in zip(keys, texts, strict=True) if k not in found}
        self.hits += len(keys) - len(missing)
        self.misses += len(missing)
        if missing:
            vectors = self._inner.embed(list(missing.values()))
            fresh = dict(zip(missing.keys(), vectors, strict=True))
            with self._lock, self._db:
                self._db.executemany(
                    "INSERT OR REPLACE INTO vectors VALUES (?, ?)",
                    [(k, np.asarray(v, dtype=np.float32).tobytes()) for k, v in fresh.items()],
                )
            found.update(fresh)
        return [found[k] for k in keys]

    def close(self) -> None:
        self._db.close()
