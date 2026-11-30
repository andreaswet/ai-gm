"""Test adapter request and response handling with stub SDK clients."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from aigm.llm import (
    AnthropicProvider,
    Completion,
    CompletionError,
    Message,
    OpenAIProvider,
    Pricing,
    Usage,
)
from aigm.ruleset import JSON

MESSAGES: tuple[Message, ...] = ({"role": "user", "content": "Roll the dice"},)
SCHEMA = {"type": "object", "properties": {"kind": {"type": "string"}}}
PRICING = Pricing(2, 8)
USAGE = Usage(20, 5, 0.00008)


def anthropic_stub(stop_reason: str, *blocks: SimpleNamespace) -> tuple[AnthropicProvider, Mock]:
    create = Mock(
        return_value=SimpleNamespace(
            stop_reason=stop_reason,
            content=blocks,
            usage=SimpleNamespace(
                input_tokens=10,
                output_tokens=5,
                cache_creation_input_tokens=4,
                cache_read_input_tokens=6,
            ),
        )
    )
    provider = object.__new__(AnthropicProvider)
    provider._client = SimpleNamespace(messages=SimpleNamespace(create=create))
    provider._model = "test-model"
    provider._pricing = PRICING
    provider._max_tokens = 128
    return provider, create


def openai_stub(
    finish_reason: str, message: SimpleNamespace, *, include_usage: bool = True
) -> tuple[OpenAIProvider, Mock]:
    create = Mock(
        return_value=SimpleNamespace(
            choices=[SimpleNamespace(finish_reason=finish_reason, message=message)],
            usage=SimpleNamespace(prompt_tokens=20, completion_tokens=5) if include_usage else None,
        )
    )
    provider = object.__new__(OpenAIProvider)
    provider._client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))
    )
    provider._model = "test-model"
    provider._pricing = PRICING
    return provider, create


def openai_tool_message(arguments: str) -> SimpleNamespace:
    return SimpleNamespace(
        tool_calls=[
            SimpleNamespace(
                type="function", function=SimpleNamespace(name="respond", arguments=arguments)
            )
        ]
    )


def test_anthropic_combines_system_messages_and_counts_cache_tokens() -> None:
    provider, create = anthropic_stub(
        "end_turn",
        SimpleNamespace(type="text", text="The dice "),
        SimpleNamespace(type="text", text="land."),
    )

    result = provider.complete(
        [
            {"role": "system", "content": "Narrate the scene."},
            {"role": "system", "content": "Keep it short."},
            *MESSAGES,
        ]
    )

    assert result == Completion("The dice land.", USAGE)
    create.assert_called_once_with(
        model="test-model",
        max_tokens=128,
        messages=list(MESSAGES),
        system="Narrate the scene.\n\nKeep it short.",
    )


def test_anthropic_omits_system_in_plain_text_request() -> None:
    provider, create = anthropic_stub("end_turn", SimpleNamespace(type="text", text="test"))

    assert provider.complete(MESSAGES) == Completion("test", USAGE)
    create.assert_called_once_with(model="test-model", max_tokens=128, messages=list(MESSAGES))


def test_anthropic_returns_structured_tool_input_without_system() -> None:
    provider, create = anthropic_stub(
        "tool_use", SimpleNamespace(type="tool_use", name="respond", input={"kind": "test"})
    )

    result = provider.complete(MESSAGES, json_schema=SCHEMA)
    assert json.loads(result.text) == {"kind": "test"}
    assert result.usage == USAGE
    create.assert_called_once_with(
        model="test-model",
        max_tokens=128,
        messages=list(MESSAGES),
        tools=[{"name": "respond", "input_schema": SCHEMA}],
        tool_choice={"type": "tool", "name": "respond", "disable_parallel_tool_use": True},
    )


def test_anthropic_rejects_late_system_message_before_call() -> None:
    provider, create = anthropic_stub("end_turn")

    with pytest.raises(ValueError, match="system messages before"):
        provider.complete([*MESSAGES, {"role": "system", "content": "Keep it short."}])

    create.assert_not_called()


def test_openai_returns_text_and_usage() -> None:
    provider, create = openai_stub("stop", SimpleNamespace(content="The dice land."))

    assert provider.complete(MESSAGES) == Completion("The dice land.", USAGE)
    create.assert_called_once_with(model="test-model", messages=MESSAGES)


def test_openai_returns_structured_tool_arguments() -> None:
    arguments = '{"kind":"test"}'
    provider, create = openai_stub("tool_calls", openai_tool_message(arguments))

    assert provider.complete(MESSAGES, json_schema=SCHEMA) == Completion(arguments, USAGE)
    create.assert_called_once_with(
        model="test-model",
        messages=MESSAGES,
        tools=[
            {
                "type": "function",
                "function": {"name": "respond", "parameters": SCHEMA, "strict": False},
            }
        ],
        tool_choice={"type": "function", "function": {"name": "respond"}},
        parallel_tool_calls=False,
    )


@pytest.mark.parametrize("schema", [None, SCHEMA])
def test_adapters_reject_truncated_replies_with_usage(schema: JSON | None) -> None:
    anthropic, _ = anthropic_stub("max_tokens", SimpleNamespace(type="text", text="Partial"))
    openai, _ = openai_stub("length", SimpleNamespace(content="Partial"))

    with pytest.raises(CompletionError, match="max_tokens") as anthropic_error:
        anthropic.complete(MESSAGES, json_schema=schema)
    with pytest.raises(CompletionError, match="length") as openai_error:
        openai.complete(MESSAGES, json_schema=schema)
    assert anthropic_error.value.usage == openai_error.value.usage == USAGE


def test_openai_rejects_invalid_json_with_usage() -> None:
    provider, _ = openai_stub("tool_calls", openai_tool_message("{invalid"))

    with pytest.raises(CompletionError, match="invalid JSON") as error:
        provider.complete(MESSAGES, json_schema=SCHEMA)

    assert error.value.usage == USAGE


def test_openai_reports_missing_usage_as_completion_error() -> None:
    provider, _ = openai_stub(
        "stop", SimpleNamespace(content="The dice land."), include_usage=False
    )

    with pytest.raises(CompletionError, match="did not include token usage") as error:
        provider.complete(MESSAGES)

    assert error.value.usage == Usage(0, 0, 0.0)
