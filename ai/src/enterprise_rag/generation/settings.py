"""Which model answers questions, and with which key.

The choice is made in the UI and held in memory only: the key is never written
to disk, logged or returned, and is gone when the service restarts. A key in
the environment (for example ``GROQ_API_KEY`` in ``.env``) is used when no key
was entered.
"""

import threading
from collections.abc import Callable

from enterprise_rag.generation.llm import LLM, PROVIDERS, LLMError, make_llm

Factory = Callable[[str, str, str], LLM]


class LLMSettings:
    def __init__(
        self,
        env_keys: dict[str, str] | None = None,
        provider: str = "",
        model: str = "",
        factory: Factory = make_llm,
    ) -> None:
        self._lock = threading.Lock()
        self._env_keys = {p: k for p, k in (env_keys or {}).items() if k}
        self._keys: dict[str, str] = {}  # entered in the UI, by provider
        self._provider = provider if provider in PROVIDERS else ""
        self._model = model if self._provider else ""
        self._factory = factory

    def _key(self, provider: str) -> str:
        return self._keys.get(provider) or self._env_keys.get(provider, "")

    def public(self) -> dict:
        """The settings as the UI may see them. The key itself is never included."""
        with self._lock:
            providers = []
            for p in PROVIDERS.values():
                key = self._key(p.id)
                providers.append(
                    {
                        "id": p.id,
                        "label": p.label,
                        "key_env": p.key_env,
                        "suggested_models": list(p.suggested_models),
                        "key_set": bool(key),
                        "key_source": "entered"
                        if p.id in self._keys
                        else ("environment" if key else ""),
                        # Enough to recognise a key, far too little to use it.
                        "key_hint": key[-4:] if len(key) >= 12 else "",
                    }
                )
            ready = bool(self._provider and self._model and self._key(self._provider))
            return {
                "provider": self._provider,
                "model": self._model,
                "ready": ready,
                "providers": providers,
            }

    def update(self, provider: str, model: str, api_key: str = "") -> dict:
        if provider not in PROVIDERS:
            raise LLMError("bad_request", "Unknown provider.")
        model = model.strip()
        if not model:
            raise LLMError("bad_request", "Choose a model.")
        with self._lock:
            if api_key.strip():
                self._keys[provider] = api_key.strip()
            if not self._key(provider):
                raise LLMError("bad_request", "Enter an API key for this provider.")
            self._provider, self._model = provider, model
        return self.public()

    def forget_key(self, provider: str) -> dict:
        """Drop a key entered in the UI. A key from the environment stays."""
        with self._lock:
            self._keys.pop(provider, None)
        return self.public()

    def models(self, provider: str, api_key: str = "") -> list[str]:
        """Ask the provider which models this key can use. Doubles as a key check."""
        if provider not in PROVIDERS:
            raise LLMError("bad_request", "Unknown provider.")
        with self._lock:
            key = api_key.strip() or self._key(provider)
        if not key:
            raise LLMError("bad_request", "Enter an API key for this provider.")
        return self._factory(provider, key, "").list_models()

    def current(self) -> tuple[LLM, str] | None:
        """The model to answer with, or None when nothing usable is set."""
        with self._lock:
            provider, model = self._provider, self._model
            key = self._key(provider) if provider else ""
        if not (provider and model and key):
            return None
        return self._factory(provider, key, model), f"{PROVIDERS[provider].label} · {model}"
