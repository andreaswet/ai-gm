"""Resolve role-to-model mappings from aigm.toml."""

import tomllib
from dataclasses import dataclass
from pathlib import Path

from .anthropic import AnthropicProvider
from .openai import OpenAIProvider
from .provider import Pricing, Provider

_PROVIDERS = {"openai": OpenAIProvider, "anthropic": AnthropicProvider}


@dataclass(frozen=True)
class ModelSpec:
    provider: str
    model: str

    def create_provider(self, pricing: Pricing) -> Provider:
        return _PROVIDERS[self.provider](self.model, pricing)


def load_models(path: str | Path = "aigm.toml") -> dict[str, ModelSpec]:
    with Path(path).open("rb") as config:
        document = tomllib.load(config)

    models = document.get("models")
    if not isinstance(models, dict):
        raise ValueError("aigm.toml must contain a [models] table")

    result: dict[str, ModelSpec] = {}
    for role, value in models.items():
        if isinstance(value, str):
            provider, _, model = value.partition(":")
            if provider in _PROVIDERS and model and not any(char.isspace() for char in model):
                result[role] = ModelSpec(provider, model)
                continue
        raise ValueError(f"[models].{role} must be openai:<model> or anthropic:<model>")
    return result
