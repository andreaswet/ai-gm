"""Model providers for a session: live ones from a config file, or scripted fakes."""

import os
import tomllib
from pathlib import Path

from aigm.llm import Completion, FakeProvider, Pricing, Provider, Usage, load_models
from aigm.pipeline import Providers

DEFAULT_CONFIG = Path("aigm.toml")


def config_path() -> Path:
    """The model config file: ``AIGM_CONFIG`` if set, else ``aigm.toml``."""
    return Path(os.environ.get("AIGM_CONFIG") or DEFAULT_CONFIG)


def live_providers(path: Path | None = None) -> Providers:
    """Build the three role providers from ``[models]`` and ``[pricing]`` in a TOML file.
    People sheets are written by the extractor's model (D-068), the story so far by the
    intent model (D-085)."""
    path = config_path() if path is None else path
    models = load_models(path)
    with path.open("rb") as config:
        prices = tomllib.load(config).get("pricing", {})
    providers: dict[str, Provider] = {}
    for role in ("intent", "narrator", "extractor"):
        if role not in models:
            raise ValueError(f"Missing [models].{role} in {path}")
        try:
            rates = prices[role]
            pricing = Pricing(
                rates["input_per_million"],
                rates["output_per_million"],
                rates.get("cache_read_per_million"),
                rates.get("cache_write_per_million"),
            )
        except (KeyError, TypeError) as exc:
            raise ValueError(
                f"Set input_per_million and output_per_million in [pricing.{role}] in {path}"
            ) from exc
        model = models[role]
        api_key_var = f"{model.provider.upper()}_API_KEY"
        if not (os.environ.get(api_key_var) or "").strip():
            raise ValueError(f"Set {api_key_var} for [models].{role} in {path}")
        providers[role] = model.create_provider(pricing)
    return Providers(
        **providers,
        sheet=providers["extractor"],
        summary=providers["intent"],
        prep=providers["narrator"],
    )


def fake_providers(line: str) -> Providers:
    """Offline providers for one turn.

    Input starting with ``{`` is passed through as the parsed action, so the
    ruleset still resolves it; anything else becomes a freeform action.
    """
    usage = Usage(0, 0, 0.0)
    intent = line if line.startswith("{") else '{"kind":"freeform"}'
    narration = "You make your move." if line.startswith("{") else f"You act: {line}"
    return Providers(
        FakeProvider([Completion(intent, usage)]),
        FakeProvider([Completion(narration, usage)]),
        FakeProvider([Completion('{"deltas":[]}', usage)]),
    )
