"""Where documents come from.

A connector turns one source into `Document`s. The dataset subset is the only
connector today; a live Slack or Jira connector would implement the same two
methods and feed the same pipeline.
"""

from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Protocol

import pyarrow.parquet as pq

from enterprise_rag.models import Document


class Connector(Protocol):
    def count(self, source_types: Sequence[str]) -> int: ...

    def documents(self, source_types: Sequence[str]) -> Iterator[Document]: ...


class DatasetConnector:
    """Reads the prepared subset (`data/subset/documents.parquet`)."""

    def __init__(self, documents_path: Path) -> None:
        self._path = documents_path

    def _read(self, source_types: Sequence[str], columns: list[str]):
        return pq.read_table(
            self._path, columns=columns, filters=[("source_type", "in", list(source_types))]
        )

    def get(self, doc_id: str) -> Document | None:
        rows = pq.read_table(self._path, filters=[("doc_id", "==", doc_id)]).to_pylist()
        if not rows:
            return None
        row = rows[0]
        return Document(
            doc_id=row["doc_id"],
            source_type=row["source_type"],
            title=row["title"] or "",
            content=row["content"] or "",
        )

    def catalogue(self) -> list[dict]:
        """Every document's ID, source, title and length, without its content."""
        table = pq.read_table(self._path, columns=["doc_id", "source_type", "title", "content"])
        return [
            {
                "doc_id": row["doc_id"],
                "source_type": row["source_type"],
                "title": row["title"] or "",
                "chars": len(row["content"] or ""),
            }
            for row in table.to_pylist()
        ]

    def count(self, source_types: Sequence[str]) -> int:
        return self._read(source_types, ["doc_id"]).num_rows

    def documents(self, source_types: Sequence[str]) -> Iterator[Document]:
        table = self._read(source_types, ["doc_id", "source_type", "title", "content"])
        for batch in table.to_batches(max_chunksize=256):
            for row in batch.to_pylist():
                yield Document(
                    doc_id=row["doc_id"],
                    source_type=row["source_type"],
                    title=row["title"] or "",
                    content=row["content"] or "",
                )
