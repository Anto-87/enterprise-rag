"""OpenAI and Groq. Groq serves the same chat-completions API at its own address."""

import openai

from enterprise_rag.generation.llm import PROVIDERS, Completion, LLMError

BASE_URLS = {"openai": None, "groq": "https://api.groq.com/openai/v1"}

# Models these providers list that cannot answer a chat question.
NOT_CHAT = (
    "embedding",
    "whisper",
    "tts",
    "dall-e",
    "image",
    "moderation",
    "audio",
    "guard",
    "realtime",
    "transcribe",
    "sora",
)


class OpenAICompatibleLLM:
    def __init__(self, provider: str, api_key: str, model: str, timeout: float) -> None:
        self._name = PROVIDERS[provider].label
        self._client = openai.OpenAI(
            api_key=api_key, base_url=BASE_URLS[provider], timeout=timeout, max_retries=1
        )
        self._model = model

    def generate(self, system: str, user: str, max_tokens: int) -> Completion:
        try:
            response = self._client.chat.completions.create(
                model=self._model,
                max_completion_tokens=max_tokens,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            )
        except openai.APIError as error:
            raise _translate(error, self._name) from None
        message = response.choices[0].message
        usage = response.usage
        return Completion(
            text=(message.content or "").strip(),
            refused=bool(getattr(message, "refusal", None)),
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
        )

    def list_models(self) -> list[str]:
        try:
            ids = [model.id for model in self._client.models.list()]
        except openai.APIError as error:
            raise _translate(error, self._name) from None
        return sorted(i for i in ids if not any(word in i.lower() for word in NOT_CHAT))


def _translate(error: openai.APIError, name: str) -> LLMError:
    if isinstance(error, openai.AuthenticationError):
        return LLMError("auth", f"{name} rejected the API key.")
    if isinstance(error, openai.PermissionDeniedError):
        return LLMError("auth", f"This API key is not allowed to use that {name} model.")
    if isinstance(error, openai.NotFoundError):
        return LLMError("model", f"{name} does not have a model with that name.")
    if isinstance(error, openai.RateLimitError):
        return LLMError("rate_limit", f"{name} is rate limiting this key, or it has no credit.")
    if isinstance(error, openai.BadRequestError):
        return LLMError("bad_request", f"{name} did not accept the request for this model.")
    if isinstance(error, openai.APIConnectionError):  # includes timeouts
        return LLMError("unavailable", f"{name} could not be reached.")
    return LLMError("unavailable", f"{name} returned an error. Try again shortly.")
