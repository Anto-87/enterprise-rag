"""Claude, through the official Anthropic SDK."""

import anthropic

from enterprise_rag.generation.llm import Completion, LLMError

# Current Claude models think before answering, and thinking counts towards the
# limit, so a small limit can cut an answer short.
MIN_MAX_TOKENS = 16000


class ClaudeLLM:
    def __init__(self, api_key: str, model: str, timeout: float) -> None:
        self._client = anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=1)
        self._model = model

    def generate(self, system: str, user: str, max_tokens: int) -> Completion:
        # Only the parameters every Claude model accepts are sent, because the
        # model is chosen by the user at run time.
        try:
            message = self._client.messages.create(
                model=self._model,
                max_tokens=max(max_tokens, MIN_MAX_TOKENS),
                system=system,
                messages=[{"role": "user", "content": user}],
            )
        except anthropic.APIError as error:
            raise _translate(error) from None
        text = "".join(block.text for block in message.content if block.type == "text")
        return Completion(
            text=text.strip(),
            refused=message.stop_reason == "refusal",
            input_tokens=message.usage.input_tokens,
            output_tokens=message.usage.output_tokens,
        )

    def list_models(self) -> list[str]:
        try:
            return [model.id for model in self._client.models.list()]
        except anthropic.APIError as error:
            raise _translate(error) from None


def _translate(error: anthropic.APIError) -> LLMError:
    if isinstance(error, anthropic.AuthenticationError):
        return LLMError("auth", "Claude rejected the API key.")
    if isinstance(error, anthropic.PermissionDeniedError):
        return LLMError("auth", "This API key is not allowed to use that Claude model.")
    if isinstance(error, anthropic.NotFoundError):
        return LLMError("model", "Claude does not have a model with that name.")
    if isinstance(error, anthropic.RateLimitError):
        return LLMError("rate_limit", "Claude is rate limiting this key. Try again shortly.")
    if isinstance(error, anthropic.BadRequestError):
        return LLMError("bad_request", "Claude did not accept the request for this model.")
    if isinstance(error, anthropic.APIConnectionError):  # includes timeouts
        return LLMError("unavailable", "Claude could not be reached.")
    return LLMError("unavailable", "Claude returned an error. Try again shortly.")
