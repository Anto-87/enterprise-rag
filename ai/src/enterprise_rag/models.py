"""Core data types passed between pipeline stages.

`Document` mirrors the dataset's four columns. The dataset carries no owner,
team or timestamp, so `access_groups` is assigned by this project.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Groups = frozenset[str]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class Document(_Frozen):
    doc_id: str
    source_type: str
    title: str = ""
    content: str
    access_groups: Groups = frozenset()


class Chunk(_Frozen):
    chunk_id: str
    doc_id: str
    source_type: str
    title: str = ""
    text: str
    position: int = Field(ge=0)
    # Copied from the parent document so the filter runs inside retrieval.
    access_groups: Groups = frozenset()


class User(_Frozen):
    user_id: str
    name: str
    groups: Groups = frozenset()

    def can_read(self, access_groups: Groups) -> bool:
        """True if the user shares a group with the item.

        Fails closed: an item with no groups is readable by nobody.
        """
        return bool(self.groups & access_groups)


class Query(_Frozen):
    question: str = Field(min_length=1)
    user_id: str


class RetrievalResult(_Frozen):
    chunk: Chunk
    score: float
    stage: Literal["keyword", "semantic", "hybrid", "rerank"]


class Citation(_Frozen):
    marker: int = Field(ge=1)  # the [n] shown in the answer text
    chunk_id: str
    doc_id: str


class Answer(_Frozen):
    text: str
    citations: tuple[Citation, ...] = ()
    refused: bool = False
    timings_ms: dict[str, float] = Field(default_factory=dict)
