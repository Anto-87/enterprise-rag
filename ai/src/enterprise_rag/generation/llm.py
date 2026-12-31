"""One interface over the language-model providers.

The rest of the service only sees `LLM`. Each provider turns its own errors
into `LLMError`, whose message is written for the person using the UI and
never contains the API key or the provider's raw response.
"""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Provider:
    id: str
    label: str
    key_env: str  # the environment variable that can hold the key
    # Offered before the live list is loaded. Empty: the provider's own list is used.
    suggested_models: tuple[str, ...] = ()


PROVIDERS: dict[str, Provider] = {
    p.id: p
    for p in (
        Provider(
            "claude",
            "Claude",
            "ANTHROPIC_API_KEY",
            ("claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5", "claude-fable-5-2"),
        ),
        Provider("openai", "OpenAI", "OPENAI_API_KEY"),
        Provider("groq", "Groq", "GROQ_API_KEY"),
    )
}


@dataclass(frozen=True)
class Completion:
    text: str
    refused: bool = False  # the provider declined to answer
    input_tokens: int = 0
    output_tokens: int = 0


class LLMError(Exception):
    """A provider call failed. `str(error)` is safe to show to the user."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind  # auth | model | rate_limit | bad_request | unavailable


class LLM(Protocol):
    def generate(self, system: str, user: str, max_tokens: int) -> Completion: ...

    def list_models(self) -> list[str]: ...


def use_system_certificates() -> None:
    """Corporate networks re-sign TLS; trust the operating system's store."""
    try:
        import truststore

        truststore.inject_into_ssl()
    except Exception:  # noqa: BLE001 - optional; the default store is used instead
        pass


def make_llm(provider: str, api_key: str, model: str, timeout: float = 40.0) -> LLM:
    """Build the client for a provider. Imports are local so tests need no network."""
    if provider not in PROVIDERS:
        raise LLMError("bad_request", "Unknown provider.")
    use_system_certificates()
    if provider == "claude":
        from enterprise_rag.generation.claude import ClaudeLLM

        return ClaudeLLM(api_key, model, timeout)
    from enterprise_rag.generation.openai_compatible import OpenAICompatibleLLM

    return OpenAICompatibleLLM(provider, api_key, model, timeout)
