"""Retrieval metrics, measured on documents (not chunks).

A question is scored by the distinct documents retrieved, best first, against
the documents the dataset says contain the answer.
"""

from collections.abc import Collection, Sequence


def recall_at_k(retrieved: Sequence[str], expected: Collection[str], k: int) -> float:
    """Share of the expected documents found in the first k results."""
    return len(set(retrieved[:k]) & set(expected)) / len(expected)


def precision_at_k(retrieved: Sequence[str], expected: Collection[str], k: int) -> float:
    """Share of the first k results that are expected documents.

    Divides by k even when fewer were returned, so most questions, which have
    one expected document, cannot score above 1/k.
    """
    return len(set(retrieved[:k]) & set(expected)) / k


def reciprocal_rank(retrieved: Sequence[str], expected: Collection[str]) -> float:
    """1 / position of the first expected document; 0 if none was retrieved."""
    for position, doc_id in enumerate(retrieved, start=1):
        if doc_id in expected:
            return 1.0 / position
    return 0.0


def percentile(values: Sequence[float], q: float) -> float:
    """Nearest-rank percentile, q in 0..100."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, -(-len(ordered) * q // 100))  # ceiling
    return ordered[int(rank) - 1]
