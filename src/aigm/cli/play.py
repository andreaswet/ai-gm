"""Interactive play backed by the turn pipeline and campaign event log."""

import sys
import tomllib
from pathlib import Path

from aigm import registry
from aigm.core import Event, apply_delta
from aigm.llm import (
    Completion,
    CompletionError,
    FakeProvider,
    Pricing,
    Provider,
    Usage,
    load_models,
)
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnError, TurnPipeline, TurnPrompts, turn_seed
from aigm.ruleset import Ruleset


def play(path: Path, *, fake: bool, config: Path) -> None:
    with MemoryStore(path, require_campaign=True) as store:
        ruleset_id, campaign_seed, player_id, state = store.load_campaign()
        if ruleset_id not in registry.available():
            raise ValueError(f"Campaign ruleset is unavailable: {ruleset_id}")
        ruleset = registry.load(ruleset_id)
        latest = None
        for event in store.iter_events():
            for delta in event.resolution.deltas if event.resolution else ():
                state = apply_delta(state, delta)
            for delta in event.extracted:
                state = apply_delta(state, delta)
            state.turn = event.turn
            latest = event

        providers = None if fake else _live_providers(config)
        prompts = TurnPrompts.load()
        print(f"{path} · {ruleset.name} · turn {state.turn}")
        if latest is None:
            print(state.scene.summary)
        else:
            _print_narration(latest, ruleset, fake=fake)
        print("/rolls  /save  /quit")
        if fake:
            print("Offline mode. Enter prose or a JSON action to use the ruleset.")

        while True:
            try:
                line = input("> ").strip()
            except EOFError:
                print()
                break
            if not line:
                continue
            if line in ("/quit", "/save"):
                print(f"Saved {path}.")
                if line == "/quit":
                    break
            elif line == "/rolls":
                _print_rolls(latest)
            elif line.startswith("/"):
                print("Unknown command. Use /rolls, /save, or /quit.")
            else:
                turn_providers = providers or _fake_providers(line)
                pipeline = TurnPipeline(ruleset, turn_providers, store, prompts, player_id)
                seed = turn_seed(campaign_seed, state.turn + 1)
                try:
                    result = pipeline.run(line, state, seed)
                except (CompletionError, TurnError) as exc:
                    print(f"Turn could not be completed. Try again. ({exc})", file=sys.stderr)
                    continue
                state, latest = result.state, result.event
                if result.intent_error is not None:
                    print("I couldn't resolve that action. Try rephrasing or naming your target.")
                _print_narration(latest, ruleset, fake=fake)
                print(f"Turn {state.turn} cost: ${result.usage.cost_usd:.6f} USD")


def _print_narration(event: Event, ruleset: Ruleset, *, fake: bool) -> None:
    print(event.narration)
    if fake and event.resolution:
        print(ruleset.narration_brief(event.resolution))


def _print_rolls(event: Event | None) -> None:
    if event is None:
        print("No turns played yet.")
    elif not event.rolls:
        print(f"No rolls on turn {event.turn}.")
    else:
        print(f"Rolls for turn {event.turn}:")
        for roll in event.rolls:
            results = ", ".join(str(value) for value in roll.results)
            print(f"  {roll.label or 'Roll'} ({len(roll.results)}d{roll.sides}): {results}")


def _fake_providers(line: str) -> Providers:
    usage = Usage(0, 0, 0.0)
    intent = line if line.startswith("{") else '{"kind":"freeform"}'
    narration = "You make your move." if line.startswith("{") else f"You act: {line}"
    return Providers(
        FakeProvider([Completion(intent, usage)]),
        FakeProvider([Completion(narration, usage)]),
        FakeProvider([Completion('{"deltas":[]}', usage)]),
    )


def _live_providers(path: Path) -> Providers:
    models = load_models(path)
    with path.open("rb") as config:
        prices = tomllib.load(config).get("pricing", {})
    providers: dict[str, Provider] = {}
    for role in ("intent", "narrator", "extractor"):
        if role not in models:
            raise ValueError(f"Missing [models].{role} in {path}")
        try:
            rates = prices[role]
            pricing = Pricing(rates["input_per_million"], rates["output_per_million"])
        except (KeyError, TypeError) as exc:
            raise ValueError(
                f"Set input_per_million and output_per_million in [pricing.{role}] in {path}"
            ) from exc
        providers[role] = models[role].create_provider(pricing)
    return Providers(**providers)
