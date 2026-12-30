"""Keyword search with BM25: matches the words of the question exactly.

Built on an inverted index (word -> the chunks containing it), so a search
only touches chunks that share a word with the question. The first version
used the rank-bm25 package, which visits every chunk for every word and took
about 200 ms a question on 35,000 chunks.
"""

import math
import re
from collections import Counter
from collections.abc import Sequence

import numpy as np

from enterprise_rag.models import Chunk

_WORD = re.compile(r"[a-z0-9]+")
# Words too common to help; dropping them also makes search faster.
_STOP = frozenset(
    "a an and are as at be by for from has have how in is it its of on or that the this to "
    "was were what when where which who why will with".split()
)

# Standard BM25 constants: K1 limits the effect of repeated words, B is how
# strongly long chunks are penalised.
K1 = 1.5
B = 0.75


def tokenize(text: str) -> list[str]:
    return [w for w in _WORD.findall(text.lower()) if w not in _STOP]


class KeywordIndex:
    def __init__(self, chunks: Sequence[Chunk]) -> None:
        self._ids = [c.chunk_id for c in chunks]
        lengths = np.zeros(len(chunks), dtype=np.float32)
        postings: dict[str, tuple[list[int], list[int]]] = {}
        for i, chunk in enumerate(chunks):
            counts = Counter(tokenize(f"{chunk.title} {chunk.text}"))
            lengths[i] = sum(counts.values())
            for word, n in counts.items():
                rows, freqs = postings.setdefault(word, ([], []))
                rows.append(i)
                freqs.append(n)

        average = float(lengths.mean()) if len(chunks) and lengths.sum() else 1.0
        norm = K1 * (1 - B + B * lengths / average)
        # For each word: the chunks containing it and that word's score in each.
        self._postings: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        for word, (rows, freqs) in postings.items():
            r = np.asarray(rows, dtype=np.int32)
            tf = np.asarray(freqs, dtype=np.float32)
            idf = math.log(1 + (len(chunks) - len(rows) + 0.5) / (len(rows) + 0.5))
            self._postings[word] = (r, (idf * tf * (K1 + 1) / (tf + norm[r])).astype(np.float32))

    def search(self, question: str, limit: int) -> list[tuple[str, float]]:
        """Best-matching chunk IDs with scores, highest first."""
        scores = np.zeros(len(self._ids), dtype=np.float32)
        matched = False
        for word in set(tokenize(question)):
            if word in self._postings:
                rows, values = self._postings[word]
                scores[rows] += values
                matched = True
        if not matched:
            return []
        limit = min(limit, len(scores))
        top = np.argpartition(-scores, limit - 1)[:limit]
        top = top[np.argsort(-scores[top], kind="stable")]
        return [(self._ids[i], float(scores[i])) for i in top if scores[i] > 0]
