"""Anthropic Messages adapter."""

import json
from collections.abc import Sequence
from importlib.resources import files
from typing import TYPE_CHECKING

from aigm.ruleset import JSON

from .provider import Completion, CompletionError, Message, Pricing

if TYPE_CHECKING:
    from anthropic.types import Message as AnthropicMessage
    from anthropic.types import MessageParam


_UNSUPPORTED_FORCED_TOOL_CHOICE = 'tool_choice: type "tool" and "any" are not supported'
# Each role's system prompt and tool are the same on every turn, so they are cached
# for an hour: a player's pause between turns can be longer than the 5-minute default.
# Prefixes under the model's minimum (512 tokens on current models) are simply not cached.
_CACHE = {"type": "ephemeral", "ttl": "1h"}
# The part of a user prompt above its cache mark (people's sheets) changes every few turns,
# when someone comes or goes, so it uses the 5-minute cache: its writes cost 1.25x input
# against 2x for an hour, and turns in play are usually minutes apart (D-078).
_SHORT_CACHE = {"type": "ephemeral"}


class AnthropicProvider:
    def __init__(self, model: str, pricing: Pricing, *, max_tokens: int = 4096) -> None:
        try:
            from anthropic import Anthropic, BadRequestError
        except ModuleNotFoundError as exc:
            if exc.name != "anthropic":
                raise
            raise ImportError("Install aigm[anthropic] to use AnthropicProvider") from exc

        self._client = Anthropic()
        self._bad_request_error = BadRequestError
        self._force_tool_choice = True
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
            elif conversation and conversation[-1]["role"] == role == "user":
                # A prompt split at its cache mark: one turn, the earlier part cached.
                last = conversation[-1]
                content = last["content"]
                if isinstance(content, str):
                    content = [{"type": "text", "text": content}]
                content[-1]["cache_control"] = _SHORT_CACHE
                last["content"] = [*content, {"type": "text", "text": message["content"]}]
            else:
                conversation.append({"role": role, "content": message["content"]})

        request: JSON = {
            "model": self._model,
            "max_tokens": self._max_tokens,
            "messages": conversation,
        }
        if system:
            request["system"] = "\n\n".join(system)
        if json_schema is not None:
            request["tools"] = [
                {"name": "respond", "input_schema": {"type": "object", **json_schema}}
            ]
        response = self._create_message(request)

        tokens = response.usage
        read = tokens.cache_read_input_tokens or 0
        written = tokens.cache_creation_input_tokens or 0
        split = tokens.cache_creation  # the writes by how long they last
        usage = self._pricing.usage(
            tokens.input_tokens + read + written,
            tokens.output_tokens,
            cache_read_tokens=read,
            cache_write_tokens=written,
            short_write_tokens=split.ephemeral_5m_input_tokens if split else 0,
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

    def _create_message(self, request: JSON) -> "AnthropicMessage":
        def create(**kwargs: object) -> "AnthropicMessage":
            system = kwargs.get("system")
            if isinstance(system, str):
                kwargs["system"] = [{"type": "text", "text": system, "cache_control": _CACHE}]
            return self._client.messages.create(**kwargs)

        if "tools" not in request:
            return create(**request)
        if self._force_tool_choice:
            try:
                return create(
                    **request,
                    tool_choice={
                        "type": "tool",
                        "name": "respond",
                        "disable_parallel_tool_use": True,
                    },
                )
            except self._bad_request_error as exc:
                if _UNSUPPORTED_FORCED_TOOL_CHOICE not in exc.message.lower():
                    raise
                self._force_tool_choice = False

        instruction = (
            files("aigm.llm._prompt_data")
            .joinpath("anthropic-respond.v1.md")
            .read_text(encoding="utf-8")
            .strip()
        )
        system = request.get("system")
        request["system"] = f"{system}\n\n{instruction}" if system else instruction
        return create(**request, tool_choice={"type": "auto", "disable_parallel_tool_use": True})
