"""Split documents into chunks.

One simple strategy for every source: pack whole paragraphs into chunks of at
most `size` characters, and start each chunk with the last paragraphs of the
previous one (up to `overlap` characters) so context is not cut mid-thought.
In chat sources a paragraph is one message, so messages are never split.

Per-source strategies are a stage 2 experiment.
"""

import re
from collections.abc import Iterator

from enterprise_rag.models import Chunk, Document

_PARAGRAPH_BREAK = re.compile(r"\n\s*\n")
_SEPARATOR = "\n\n"


def normalise(text: str) -> str:
    """Clean up dataset quirks before chunking.

    Jira, GitHub and Linear content carries newlines as the two characters
    backslash-n; turn them into real line breaks.
    """
    text = text.replace("\r\n", "\n").replace("\\n", "\n").replace("\\t", " ")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _pieces(text: str, size: int) -> Iterator[str]:
    """Paragraphs, with any paragraph longer than `size` broken down further."""
    for paragraph in _PARAGRAPH_BREAK.split(text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if len(paragraph) <= size:
            yield paragraph
            continue
        for line in paragraph.split("\n"):
            line = line.strip()
            while len(line) > size:
                cut = line.rfind(" ", 0, size)
                if cut <= size // 2:  # no usable space: cut hard
                    cut = size
                yield line[:cut].strip()
                line = line[cut:].strip()
            if line:
                yield line


def split_text(text: str, size: int = 1000, overlap: int = 150) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []

    def length(parts: list[str]) -> int:
        return sum(len(p) for p in parts) + len(_SEPARATOR) * max(0, len(parts) - 1)

    for piece in _pieces(text, size):
        if current and length([*current, piece]) > size:
            chunks.append(_SEPARATOR.join(current))
            # Carry trailing paragraphs forward as overlap.
            tail: list[str] = []
            for previous in reversed(current):
                if length([previous, *tail]) > overlap:
                    break
                tail.insert(0, previous)
            current = tail if length([*tail, piece]) <= size else []
        current.append(piece)
    if current:
        chunks.append(_SEPARATOR.join(current))
    return chunks


def chunk_document(doc: Document, size: int = 1000, overlap: int = 150) -> list[Chunk]:
    return [
        Chunk(
            chunk_id=f"{doc.doc_id}:{i}",
            doc_id=doc.doc_id,
            source_type=doc.source_type,
            title=doc.title,
            text=text,
            position=i,
            access_groups=doc.access_groups,
        )
        for i, text in enumerate(split_text(doc.content, size, overlap))
    ]


def embedding_text(chunk: Chunk) -> str:
    """What gets embedded: the title gives a chunk from mid-document its topic."""
    return f"{chunk.title}\n\n{chunk.text}" if chunk.title else chunk.text
