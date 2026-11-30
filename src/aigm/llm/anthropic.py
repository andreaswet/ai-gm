"""Anthropic Messages adapter."""

import json
from collections.abc import Sequence
from typing import TYPE_CHECKING

from aigm.ruleset import JSON

from .provider import Completion, CompletionError, Message, Pricing

if TYPE_CHECKING:
    from anthropic.types import MessageParam


class AnthropicProvider:
    def __init__(self, model: str, pricing: Pricing, *, max_tokens: int = 4096) -> None:
        try:
            from anthropic import Anthropic
        except ModuleNotFoundError as exc:
            if exc.name != "anthropic":
                raise
            raise ImportError("Install aigm[anthropic] to use AnthropicProvider") from exc

        self._client = Anthropic()
        self._model = model
        self._pricing = pricing
        self._max_tokens = max_tokens

    def complete(
        self, messages: Sequence[Message], *, json_schema: JSON | None = None
    ) -> Completion:
        system: list[str] = []
        conversation: list[MessageParam] = []
        for message in messages:
            role = message["role"]
            if role == "system":
                if conversation:
                    raise ValueError("Anthropic requires system messages before the conversation")
                system.append(message["content"])
            else:
                conversation.append({"role": role, "content": message["content"]})

        if json_schema is None:
            response = self._client.messages.create(
                model=self._model,
                max_tokens=self._max_tokens,
                messages=conversation,
                system="\n\n".join(system),
            )
        else:
            response = self._client.messages.create(
                model=self._model,
                max_tokens=self._max_tokens,
                messages=conversation,
                system="\n\n".join(system),
                tools=[{"name": "respond", "input_schema": {"type": "object", **json_schema}}],
                tool_choice={"type": "tool", "name": "respond", "disable_parallel_tool_use": True},
            )

        tokens = response.usage
        usage = self._pricing.usage(
            tokens.input_tokens
            + (tokens.cache_creation_input_tokens or 0)
            + (tokens.cache_read_input_tokens or 0),
            tokens.output_tokens,
        )
        if json_schema is None and response.stop_reason in ("end_turn", "stop_sequence"):
            text_blocks = [block.text for block in response.content if block.type == "text"]
            if text_blocks:
                return Completion("".join(text_blocks), usage)
        if json_schema is not None and response.stop_reason == "tool_use":
            for block in response.content:
                if block.type == "tool_use" and block.name == "respond":
                    if isinstance(block.input, dict):
                        return Completion(json.dumps(block.input), usage)
        raise CompletionError(
            f"Anthropic returned no usable output ({response.stop_reason})", usage
        )
