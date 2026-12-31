"""Generation: citation checking, the settings store, and search with a fake model."""

import json

import pytest

from enterprise_rag.generation.answer import (
    NO_ANSWER,
    REFUSAL_TEXT,
    build_user_message,
    check_answer,
)
from enterprise_rag.generation.llm import PROVIDERS, Completion, LLMError
from enterprise_rag.generation.settings import LLMSettings
from test_retrieval import service  # noqa: F401 - the shared fixture

SECRET = "sk-test-not-a-real-key-9f3c"


class FakeLLM:
    """Replies with a fixed text and records what it was asked."""

    def __init__(self, reply="", error=None, refused=False):
        self.reply, self.error, self.refused = reply, error, refused
        self.calls = []

    def generate(self, system, user, max_tokens):
        self.calls.append((system, user, max_tokens))
        if self.error:
            raise self.error
        return Completion(self.reply, refused=self.refused)

    def list_models(self):
        if self.error:
            raise self.error
        return ["model-a", "model-b"]


def settings_with(fake, **kwargs):
    made = []

    def factory(provider, key, model):
        made.append((provider, key, model))
        return fake

    return LLMSettings(factory=factory, **kwargs), made


# --------------------------------------------------------------- answers


def test_valid_citations_are_kept_in_order_of_first_use():
    answer = check_answer("Roll back first [2]. Then tell ops [1][2].", {1, 2, 3})
    assert answer.refused is False
    assert answer.cited == (2, 1)
    assert answer.text == "Roll back first [2]. Then tell ops [1][2]."


def test_citations_to_sources_that_were_not_retrieved_are_removed():
    answer = check_answer("It takes two signatures [7]. Finance signs last [1] [9].", {1, 2})
    assert answer.cited == (1,)
    assert answer.text == "It takes two signatures. Finance signs last [1]."


@pytest.mark.parametrize("text", [NO_ANSWER, f" {NO_ANSWER}\n", "", f"Sorry. {NO_ANSWER}"])
def test_no_answer_becomes_a_refusal(text):
    assert check_answer(text, {1}) == check_answer("", {1})
    assert check_answer(text, {1}).refused is True
    assert check_answer(text, {1}).text == REFUSAL_TEXT


def test_a_provider_refusal_is_a_refusal_whatever_the_text():
    assert check_answer("Here you go [1]", {1}, provider_refused=True).refused is True


def test_user_message_numbers_the_sources_and_ends_with_the_question():
    message = build_user_message(
        "How do I roll back?",
        [{"marker": 1, "source_type": "jira", "title": 'The "big" one\nx', "text": "Run it."}],
    )
    assert (
        '<source number="1" type="jira" title="The \'big\' one x">\nRun it.\n</source>' in message
    )
    assert message.endswith("Question: How do I roll back?")


# --------------------------------------------------------------- settings


def test_settings_never_expose_the_key():
    settings, _ = settings_with(FakeLLM())
    assert settings.public()["ready"] is False and settings.current() is None

    public = settings.update("groq", " model-a ", SECRET)
    assert public["provider"] == "groq" and public["model"] == "model-a" and public["ready"]
    groq = next(p for p in public["providers"] if p["id"] == "groq")
    assert groq["key_set"] and groq["key_source"] == "entered" and groq["key_hint"] == SECRET[-4:]
    assert SECRET not in json.dumps(public)
    assert [p["id"] for p in public["providers"]] == list(PROVIDERS)


def test_settings_validate_and_keep_the_key_when_only_the_model_changes():
    settings, made = settings_with(FakeLLM())
    for provider, model, key in [("nope", "m", SECRET), ("groq", " ", SECRET), ("groq", "m", "")]:
        with pytest.raises(LLMError):
            settings.update(provider, model, key)
    assert settings.public()["ready"] is False

    settings.update("openai", "model-a", SECRET)
    settings.update("openai", "model-b")  # no key sent: the held one is used
    llm, label = settings.current()
    assert made[-1] == ("openai", SECRET, "model-b") and label == "OpenAI · model-b"


def test_environment_key_is_used_until_one_is_entered_and_survives_forgetting():
    settings, made = settings_with(FakeLLM(), env_keys={"claude": "env-key-000000001234"})
    claude = settings.public()["providers"][0]
    assert claude["key_source"] == "environment" and claude["key_hint"] == "1234"

    settings.update("claude", "claude-opus-5-6", SECRET)
    settings.current()
    assert made[-1][1] == SECRET
    settings.forget_key("claude")
    settings.current()
    assert made[-1][1] == "env-key-000000001234"


def test_models_use_the_given_key_and_pass_on_provider_errors():
    settings, made = settings_with(FakeLLM())
    assert settings.models("groq", SECRET) == ["model-a", "model-b"]
    assert made == [("groq", SECRET, "")]
    with pytest.raises(LLMError, match="Enter an API key"):
        settings.models("openai")

    failing, _ = settings_with(FakeLLM(error=LLMError("auth", "Groq rejected the API key.")))
    with pytest.raises(LLMError, match="rejected"):
        failing.models("groq", SECRET)


# --------------------------------------------------------------- search


def ready(service, fake):  # noqa: F811
    made, parts, settings, ingest = service
    ingest(["jira", "slack"], **parts, chunk_size=300, chunk_overlap=0)
    made.reload()
    llm, _ = settings_with(fake)
    llm.update("groq", "model-a", SECRET)
    made._llm = llm
    return made, llm, parts, settings


def test_search_without_a_model_returns_the_sources_alone(service):  # noqa: F811
    made, parts, _, ingest = service
    ingest(["jira", "slack"], **parts, chunk_size=300, chunk_overlap=0)
    made.reload()
    found = made.search("how do I roll back a deploy")
    assert found["model"] == "" and found["refused"] is False
    assert "No language model is set up" in found["answer"] and len(found["citations"]) == 2


def test_search_returns_a_cited_answer_and_only_the_cited_sources(service):  # noqa: F811
    fake = FakeLLM("Roll the deploy back [1]. Ask finance too [5].")
    made, *_ = ready(service, fake)
    found = made.search("how do I roll back a deploy")

    assert found["answer"] == "Roll the deploy back [1]. Ask finance too."
    assert [c["marker"] for c in found["citations"]] == [1]
    assert found["model"] == "Groq · model-a" and found["refused"] is False
    assert "generate" in found["timings_ms"]

    system, user, max_tokens = fake.calls[0]
    assert NO_ANSWER in system and max_tokens == 4096
    assert user.count("<source number=") == 2 and "Question: how do I roll back a deploy" in user
    assert "example.com" not in user  # the model reads redacted text
    assert SECRET not in json.dumps(found)


def test_search_refuses_when_the_model_finds_no_answer(service):  # noqa: F811
    made, *_ = ready(service, FakeLLM(NO_ANSWER))
    found = made.search("how do I roll back a deploy")
    assert found["refused"] is True and found["answer"] == REFUSAL_TEXT
    assert len(found["citations"]) == 2  # still listed, so the refusal can be checked


def test_search_flags_an_answer_with_no_citation(service):  # noqa: F811
    made, *_ = ready(service, FakeLLM("Just roll it back."))
    found = made.search("how do I roll back a deploy")
    assert found["answer"].startswith("Just roll it back.")
    assert "cites no source" in found["answer"] and len(found["citations"]) == 2


def test_search_survives_a_provider_failure(service):  # noqa: F811
    made, *_ = ready(service, FakeLLM(error=LLMError("auth", "Groq rejected the API key.")))
    found = made.search("how do I roll back a deploy")
    assert "Groq rejected the API key." in found["answer"] and "[1] [2]" in found["answer"]
    assert len(found["citations"]) == 2 and "generate" not in found["timings_ms"]


def test_llm_endpoints(service):  # noqa: F811
    from fastapi.testclient import TestClient

    from enterprise_rag.ingestion.jobs import JobManager
    from enterprise_rag.server import create_app

    made, llm, parts, settings = ready(service, FakeLLM("Roll it back [1]."))
    llm.forget_key("groq")
    jobs = JobManager(lambda sources, on_progress: None)
    http = TestClient(create_app(settings, jobs, parts["index"].count, made, llm))

    assert http.get("/internal/llm").json()["ready"] is False
    missing = http.put("/internal/llm", json={"provider": "groq", "model": "model-a"})
    assert missing.status_code == 400 and "API key" in missing.json()["detail"]

    listed = http.post("/internal/llm/models", json={"provider": "groq", "api_key": SECRET})
    assert listed.json() == {"models": ["model-a", "model-b"]}

    saved = http.put(
        "/internal/llm", json={"provider": "groq", "model": "model-b", "api_key": SECRET}
    )
    assert saved.status_code == 200 and saved.json()["ready"] is True
    assert SECRET not in saved.text and SECRET not in http.get("/internal/llm").text

    found = http.post("/internal/search", json={"question": "roll back a deploy"}).json()
    assert found["answer"] == "Roll it back [1]." and found["model"] == "Groq · model-b"

    forgotten = http.post("/internal/llm/forget-key", json={"provider": "groq"}).json()
    assert forgotten["ready"] is False

    # A malformed request must not echo the key back in the validation error.
    bad = http.put("/internal/llm", json={"provider": "", "model": "m", "api_key": SECRET})
    assert bad.status_code == 422 and SECRET not in bad.text
