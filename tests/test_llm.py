import json
from pathlib import Path

import pytest

from aigm.llm import (
    Completion,
    FakeProvider,
    Message,
    ModelSpec,
    Pricing,
    Provider,
    Usage,
    load_models,
)


def test_fake_provider_returns_scripted_text_json_and_usage() -> None:
    messages: list[Message] = [{"role": "user", "content": "Roll the dice"}]
    schema = {"type": "object", "properties": {"kind": {"type": "string"}}}
    pricing = Pricing(2, 8)
    prose = Completion("The dice land.", pricing.usage(12, 4))
    structured = Completion('{"kind":"test"}', pricing.usage(20, 5))
    fake = FakeProvider([prose, structured])
    provider: Provider = fake

    assert provider.complete(messages) == prose
    result = provider.complete(messages, json_schema=schema)
    assert json.loads(result.text) == {"kind": "test"}
    assert result.usage == Usage(20, 5, pytest.approx(0.00008))
    assert result.usage.total_tokens == 25
    assert fake.calls[0].json_schema is None
    assert fake.calls[1].json_schema == schema
    schema["properties"].clear()
    messages[0]["content"] = "changed"
    assert fake.calls[1].json_schema != schema
    assert fake.calls[1].messages[0]["content"] == "Roll the dice"
    with pytest.raises(RuntimeError, match="no scripted completion"):
        provider.complete(messages)


def test_load_models_resolves_roles_without_constructing_clients(tmp_path: Path) -> None:
    path = tmp_path / "aigm.toml"
    path.write_text(
        '[models]\nnarrator = "openai:strong"\nintent = "anthropic:cheap"\n'
        'extractor = "anthropic:cheap"\n',
        encoding="utf-8",
    )

    assert load_models(path) == {
        "narrator": ModelSpec("openai", "strong"),
        "intent": ModelSpec("anthropic", "cheap"),
        "extractor": ModelSpec("anthropic", "cheap"),
    }


@pytest.mark.parametrize("value", ['"unknown:model"', '"openai:"', '"anthropic: "', "42"])
def test_load_models_rejects_invalid_role_entry(tmp_path: Path, value: str) -> None:
    path = tmp_path / "aigm.toml"
    path.write_text(f"[models]\nintent = {value}\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"\[models\]\.intent"):
        load_models(path)
