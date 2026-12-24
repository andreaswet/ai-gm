"""OpenAI Chat Completions adapter."""

import json
from collections.abc import Sequence

from aigm.ruleset import JSON

from .provider import Completion, CompletionError, Message, Pricing, Usage


class OpenAIProvider:
    def __init__(self, model: str, pricing: Pricing) -> None:
        try:
            from openai import OpenAI
        except ModuleNotFoundError as exc:
            if exc.name != "openai":
                raise
            raise ImportError("Install aigm[openai] to use OpenAIProvider") from exc

        self._client = OpenAI()
        self._model = model
        self._pricing = pricing

    def complete(
        self, messages: Sequence[Message], *, json_schema: JSON | None = None
    ) -> Completion:
        if json_schema is None:
            response = self._client.chat.completions.create(model=self._model, messages=messages)
        else:
            response = self._client.chat.completions.create(
                model=self._model,
                messages=messages,
                tools=[
                    {
                        "type": "function",
                        "function": {
                            "name": "respond",
                            "parameters": {"type": "object", **json_schema},
                            "strict": False,
                        },
                    }
                ],
                tool_choice={"type": "function", "function": {"name": "respond"}},
                parallel_tool_calls=False,
            )

        if response.usage is None:
            raise CompletionError("OpenAI response did not include token usage", Usage(0, 0, 0.0))
        details = response.usage.prompt_tokens_details
        usage = self._pricing.usage(
            response.usage.prompt_tokens,
            response.usage.completion_tokens,
            cache_read_tokens=(details.cached_tokens or 0) if details else 0,
        )
        if not response.choices:
            raise CompletionError("OpenAI response did not include a choice", usage)
        choice = response.choices[0]
        message = choice.message
        if json_schema is None and choice.finish_reason == "stop" and message.content is not None:
            return Completion(message.content, usage)
        if json_schema is not None and choice.finish_reason in {"stop", "tool_calls"}:
            for call in message.tool_calls or ():
                if call.type == "function" and call.function.name == "respond":
                    try:
                        value = json.loads(call.function.arguments)
                    except ValueError as exc:
                        raise CompletionError("OpenAI returned invalid JSON", usage) from exc
                    if isinstance(value, dict):
                        return Completion(call.function.arguments, usage)
        raise CompletionError(f"OpenAI returned no usable output ({choice.finish_reason})", usage)
