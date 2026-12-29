import pytest
from pydantic import ValidationError

from enterprise_rag.models import Answer, Chunk, Citation, Document, Query, User

ENG = frozenset({"engineering"})
SALES = frozenset({"sales"})


def test_user_reads_only_shared_groups():
    user = User(user_id="u1", name="Eng User", groups=ENG)
    assert user.can_read(ENG)
    assert user.can_read(ENG | SALES)
    assert not user.can_read(SALES)


def test_access_fails_closed_when_item_has_no_groups():
    user = User(user_id="u1", name="Eng User", groups=ENG)
    doc = Document(doc_id="d1", source_type="slack", content="hello")
    assert not user.can_read(doc.access_groups)


def test_user_without_groups_reads_nothing():
    assert not User(user_id="u2", name="Nobody").can_read(ENG)


def test_models_are_immutable():
    chunk = Chunk(chunk_id="d1:0", doc_id="d1", source_type="slack", text="hello", position=0)
    with pytest.raises(ValidationError):
        chunk.text = "changed"


def test_empty_question_rejected():
    with pytest.raises(ValidationError):
        Query(question="", user_id="u1")


def test_citation_markers_start_at_one():
    with pytest.raises(ValidationError):
        Citation(marker=0, chunk_id="d1:0", doc_id="d1")


def test_answer_defaults_to_not_refused_with_no_citations():
    answer = Answer(text="42")
    assert answer.citations == ()
    assert not answer.refused
