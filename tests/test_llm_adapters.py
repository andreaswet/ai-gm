"""Test adapter request and response handling with stub SDK clients."""

import json
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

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
CACHE = {"type": "ephemeral", "ttl": "1h"}
FORCED_TOOL_CHOICE_ERROR = 'tool_choice: type "tool" and "any" are not supported for this model'


class AnthropicBadRequestError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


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
                cache_creation=None,
            ),
        )
    )
    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    sdk = SimpleNamespace(Anthropic=lambda: client, BadRequestError=AnthropicBadRequestError)
    with patch.dict("sys.modules", anthropic=sdk):
        provider = AnthropicProvider("test-model", PRICING, max_tokens=128)
    return provider, create


def openai_stub(
    finish_reason: str, message: SimpleNamespace, *, include_usage: bool = True
) -> tuple[OpenAIProvider, Mock]:
    create = Mock(
        return_value=SimpleNamespace(
            choices=[SimpleNamespace(finish_reason=finish_reason, message=message)],
            usage=SimpleNamespace(prompt_tokens=20, completion_tokens=5, prompt_tokens_details=None)
            if include_usage
            else None,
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
        system=[
            {"type": "text", "text": "Narrate the scene.\n\nKeep it short.", "cache_control": CACHE}
        ],
    )


def test_anthropic_prices_cache_reads_and_writes_at_their_own_rates() -> None:
    provider, _ = anthropic_stub("end_turn", SimpleNamespace(type="text", text="test"))
    provider._pricing = Pricing(2, 8, cache_read_per_million=0.1, cache_write_per_million=4)

    usage = provider.complete(MESSAGES).usage

    # 10 uncached at 2, 6 read at 0.1, 4 written at 4, 5 output at 8.
    assert usage.input_tokens == 20
    assert usage.cost_usd == pytest.approx((10 * 2 + 6 * 0.1 + 4 * 4 + 5 * 8) / 1_000_000)


def test_anthropic_prices_five_minute_and_one_hour_writes_apart() -> None:
    provider, create = anthropic_stub("end_turn", SimpleNamespace(type="text", text="test"))
    create.return_value.usage.cache_creation = SimpleNamespace(
        ephemeral_5m_input_tokens=3, ephemeral_1h_input_tokens=1
    )
    provider._pricing = Pricing(2, 8, cache_read_per_million=0.1, cache_write_per_million=4)

    # 1 written for an hour at 4, 3 for five minutes at 1.25 times the input rate.
    cost = 10 * 2 + 6 * 0.1 + 1 * 4 + 3 * 2.5 + 5 * 8
    assert provider.complete(MESSAGES).usage.cost_usd == pytest.approx(cost / 1_000_000)

    provider._pricing = PRICING  # no cache rates: everything at the input rate
    assert provider.complete(MESSAGES).usage == USAGE


def test_openai_prices_cached_input_at_its_own_rate() -> None:
    provider, create = openai_stub("stop", SimpleNamespace(content="test", tool_calls=None))
    create.return_value.usage.prompt_tokens_details = SimpleNamespace(cached_tokens=12)
    provider._pricing = Pricing(2, 8, cache_read_per_million=0.5)

    cost = (8 * 2 + 12 * 0.5 + 5 * 8) / 1_000_000
    assert provider.complete(MESSAGES).usage.cost_usd == pytest.approx(cost)


def test_anthropic_caches_the_first_part_of_a_split_user_prompt() -> None:
    provider, create = anthropic_stub("end_turn", SimpleNamespace(type="text", text="test"))

    provider.complete(
        [
            {"role": "system", "content": "Narrate."},
            {"role": "user", "content": "Sheets."},
            {"role": "user", "content": "This turn."},
        ]
    )

    assert create.call_args.kwargs["messages"] == [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "Sheets.", "cache_control": {"type": "ephemeral"}},
                {"type": "text", "text": "This turn."},
            ],
        }
    ]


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


def test_anthropic_retries_unsupported_forced_tool_choice_and_remembers_it() -> None:
    provider, create = anthropic_stub(
        "tool_use", SimpleNamespace(type="tool_use", name="respond", input={"kind": "test"})
    )
    response = create.return_value
    create.side_effect = [
        AnthropicBadRequestError(FORCED_TOOL_CHOICE_ERROR),
        response,
        response,
    ]
    messages = [{"role": "system", "content": "Return JSON only."}, *MESSAGES]

    for _ in range(2):
        result = provider.complete(messages, json_schema=SCHEMA)
        assert json.loads(result.text) == {"kind": "test"}
        assert result.usage == USAGE

    request = {
        "model": "test-model",
        "max_tokens": 128,
        "messages": list(MESSAGES),
        "tools": [{"name": "respond", "input_schema": SCHEMA}],
    }
    auto_call = call(
        **request,
        system=[
            {
                "type": "text",
                "text": (
                    "Return JSON only.\n\n"
                    "Call the `respond` tool exactly once with the JSON object for your final "
                    "response.\nReturn the object as tool input only."
                ),
                "cache_control": CACHE,
            }
        ],
        tool_choice={"type": "auto", "disable_parallel_tool_use": True},
    )
    assert create.call_args_list == [
        call(
            **request,
            system=[{"type": "text", "text": "Return JSON only.", "cache_control": CACHE}],
            tool_choice={"type": "tool", "name": "respond", "disable_parallel_tool_use": True},
        ),
        auto_call,
        auto_call,
    ]


def test_anthropic_reports_usage_when_auto_tool_choice_returns_plain_text() -> None:
    provider, create = anthropic_stub(
        "end_turn", SimpleNamespace(type="text", text='{"kind":"test"}')
    )
    create.side_effect = [AnthropicBadRequestError(FORCED_TOOL_CHOICE_ERROR), create.return_value]

    with pytest.raises(CompletionError, match="end_turn") as error:
        provider.complete(MESSAGES, json_schema=SCHEMA)

    assert error.value.usage == USAGE
    assert create.call_count == 2
    assert create.call_args.kwargs["tool_choice"]["type"] == "auto"
    assert create.call_args.kwargs["system"][0]["text"].startswith("Call the `respond` tool")


def test_anthropic_does_not_retry_other_bad_requests() -> None:
    provider, create = anthropic_stub("tool_use")
    create.side_effect = AnthropicBadRequestError("tools: invalid schema")

    with pytest.raises(AnthropicBadRequestError, match="invalid schema"):
        provider.complete(MESSAGES, json_schema=SCHEMA)

    assert create.call_count == 1


def test_anthropic_rejects_late_system_message_before_call() -> None:
    provider, create = anthropic_stub("end_turn")

    with pytest.raises(ValueError, match="system messages before"):
        provider.complete([*MESSAGES, {"role": "system", "content": "Keep it short."}])

    create.assert_not_called()


def test_openai_returns_text_and_usage() -> None:
    provider, create = openai_stub("stop", SimpleNamespace(content="The dice land."))

    assert provider.complete(MESSAGES) == Completion("The dice land.", USAGE)
    create.assert_called_once_with(model="test-model", messages=MESSAGES)


@pytest.mark.parametrize("finish_reason", ["stop", "tool_calls"])
def test_openai_returns_structured_tool_arguments(finish_reason: str) -> None:
    arguments = '{"kind":"test"}'
    provider, create = openai_stub(finish_reason, openai_tool_message(arguments))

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


@pytest.mark.parametrize("finish_reason", ["length", "content_filter"])
def test_openai_rejects_incomplete_tool_replies_with_usage(finish_reason: str) -> None:
    provider, _ = openai_stub(finish_reason, openai_tool_message('{"kind":"test"}'))

    with pytest.raises(CompletionError, match=finish_reason) as error:
        provider.complete(MESSAGES, json_schema=SCHEMA)

    assert error.value.usage == USAGE


def test_openai_rejects_missing_tool_call_with_usage() -> None:
    provider, _ = openai_stub("stop", SimpleNamespace(content='{"kind":"test"}', tool_calls=None))

    with pytest.raises(CompletionError, match="no usable output") as error:
        provider.complete(MESSAGES, json_schema=SCHEMA)

    assert error.value.usage == USAGE


@pytest.mark.parametrize(
    ("arguments", "error_message"), [("{invalid", "invalid JSON"), ("[]", "no usable output")]
)
def test_openai_rejects_invalid_tool_arguments_with_usage(
    arguments: str, error_message: str
) -> None:
    provider, _ = openai_stub("stop", openai_tool_message(arguments))

    with pytest.raises(CompletionError, match=error_message) as error:
        provider.complete(MESSAGES, json_schema=SCHEMA)

    assert error.value.usage == USAGE


def test_openai_reports_missing_usage_as_completion_error() -> None:
    provider, _ = openai_stub(
        "stop", SimpleNamespace(content="The dice land."), include_usage=False
    )

    with pytest.raises(CompletionError, match="did not include token usage") as error:
        provider.complete(MESSAGES)

    assert error.value.usage == Usage(0, 0, 0.0)
