"""Command-line entry point for creating and playing a campaign."""

import argparse
import logging
import shlex
import sqlite3
import sys
from pathlib import Path

from aigm import registry, session
from aigm.core import DeltaError
from aigm.llm import CompletionError
from aigm.pipeline import TurnError

from . import play


def main() -> int:
    parser = argparse.ArgumentParser(prog="aigm")
    commands = parser.add_subparsers(dest="command", required=True)

    new = commands.add_parser("new", help="create a campaign")
    new.add_argument("campaign", type=Path, nargs="?", default=Path("campaign.sqlite3"))
    new.add_argument("--ruleset", required=True, choices=registry.available())
    new.add_argument("--name", default="Adventurer", help="player character name")
    new.add_argument("--seed", type=int, default=0, help="campaign dice seed (default: 0)")

    resume = commands.add_parser("play", help="play or resume a campaign")
    resume.add_argument("campaign", type=Path)
    resume.add_argument("--fake", action="store_true", help="play offline using scripted responses")
    resume.add_argument(
        "--config", type=Path, help="model config (default: $AIGM_CONFIG or aigm.toml)"
    )
    resume.add_argument("--verbose", action="store_true", help="show pipeline diagnostics")

    args = parser.parse_args()
    try:
        if args.command == "new":
            create_campaign(args.campaign, args.ruleset, args.name, args.seed)
        else:
            if not args.campaign.is_file():
                raise FileNotFoundError(f"Campaign not found: {args.campaign}")
            logging.basicConfig(
                level=logging.WARNING if args.verbose else logging.ERROR,
                format="%(levelname)s: %(message)s",
            )
            play.play(args.campaign, fake=args.fake, config=args.config)
    except KeyboardInterrupt:
        print()
        return 130
    except (
        CompletionError,
        DeltaError,
        ImportError,
        OSError,
        ValueError,
        sqlite3.Error,
        TurnError,
    ) as exc:
        print(f"aigm: {exc}", file=sys.stderr)
        return 1
    return 0


def create_campaign(path: Path, ruleset_id: str, name: str, seed: int) -> None:
    ruleset = session.create_campaign(path, ruleset_id, name, seed)
    print(f"Created {path} ({ruleset.name}).")
    print(f"Play offline with: aigm play --fake -- {shlex.quote(str(path))}")
