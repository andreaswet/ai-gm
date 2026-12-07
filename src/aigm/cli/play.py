"""Interactive play: terminal input and output over :class:`aigm.session.CampaignSession`."""

import sys
from pathlib import Path

from aigm.llm import CompletionError
from aigm.pipeline import TurnError
from aigm.session import (
    CampaignEndedError,
    CampaignSession,
    TurnView,
    fake_providers,
    live_providers,
)


def play(path: Path, *, fake: bool, config: Path | None) -> None:
    if fake:
        factory = fake_providers
    else:
        providers = live_providers(config)
        factory = lambda _line: providers  # noqa: E731
    session = CampaignSession.open(path, providers_factory=factory)

    summary = session.summary()
    print(f"{path} · {summary.ruleset_name} · turn {summary.turn}")
    latest = session.latest()
    if latest is None:
        print(summary.scene)
    else:
        _print_narration(latest, fake=fake)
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
            _print_rolls(session)
        elif line.startswith("/"):
            print("Unknown command. Use /rolls, /save, or /quit.")
        else:
            try:
                view = session.play_turn(line)
            except CampaignEndedError as exc:
                print(exc)  # the story and /rolls stay readable
                continue
            except (CompletionError, TurnError) as exc:
                print(f"Turn could not be completed. Try again. ({exc})", file=sys.stderr)
                continue
            if view.intent_error is not None:
                print(view.intent_error)
            _print_narration(view, fake=fake)
            print(f"Turn {view.turn} cost: ${view.cost_usd:.6f} USD")


def _print_narration(view: TurnView, *, fake: bool) -> None:
    print(view.narration)
    if fake and view.outcome is not None:
        print(view.outcome)


def _print_rolls(session: CampaignSession) -> None:
    latest = session.latest_rolls()
    if latest is None:
        print("No turns played yet.")
    elif not latest.rolls:
        print(f"No rolls on turn {latest.turn}.")
    else:
        print(f"Rolls for turn {latest.turn}:")
        for roll in latest.rolls:
            results = ", ".join(str(value) for value in roll.results)
            print(f"  {roll.label} ({len(roll.results)}d{roll.sides}): {results}")
