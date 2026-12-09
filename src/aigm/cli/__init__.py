"""Command-line entry point for creating, playing and play-testing campaigns."""

import argparse
import logging
import shlex
import sqlite3
import sys
from collections.abc import Sequence
from pathlib import Path

from aigm import registry, session
from aigm.core import DeltaError
from aigm.llm import CompletionError
from aigm.pipeline import TurnError

from . import play, playtest


def main() -> int:
    parser = argparse.ArgumentParser(prog="aigm")
    commands = parser.add_subparsers(dest="command", required=True)

    new = commands.add_parser("new", help="create a campaign")
    new.add_argument("campaign", type=Path, nargs="?", default=Path("campaign.sqlite3"))
    new.add_argument("--ruleset", required=True, choices=registry.available())
    new.add_argument("--setting", help="setting pack ID")
    new.add_argument("--rules", help="rules pack ID, for rulesets that use one")
    new.add_argument("--name", default="Adventurer", help="player character name")
    new.add_argument(
        "--also",
        action="append",
        default=[],
        metavar="NAME",
        help="another player character in the party (repeat up to twice)",
    )
    new.add_argument("--seed", type=int, default=0, help="campaign dice seed (default: 0)")

    resume = commands.add_parser("play", help="play or resume a campaign")
    resume.add_argument("campaign", type=Path)
    resume.add_argument("--fake", action="store_true", help="play offline using scripted responses")
    resume.add_argument(
        "--config", type=Path, help="model config (default: $AIGM_CONFIG or aigm.toml)"
    )
    resume.add_argument("--verbose", action="store_true", help="show pipeline diagnostics")

    scripted = commands.add_parser("playtest", help="play scripted scenarios and write a report")
    scripted.add_argument("scenario", type=Path, help="a TOML scenario or a directory of them")
    scripted.add_argument("--runs", type=int, default=1, help="runs per scenario (default: 1)")
    scripted.add_argument(
        "--config", type=Path, help="model config (default: $AIGM_CONFIG or aigm.toml)"
    )
    scripted.add_argument(
        "--out",
        type=Path,
        default=playtest.DEFAULT_OUT,
        help="report directory (default: %(default)s)",
    )
    scripted.add_argument(
        "--max-turns",
        type=int,
        default=playtest.DEFAULT_MAX_TURNS,
        help="maximum turns across all runs (default: %(default)s)",
    )

    scripted.add_argument(
        "--narrator",
        type=int,
        help="narrator prompt version to test, such as a candidate (default: the current one)",
    )

    args = parser.parse_args()
    try:
        if args.command == "new":
            create_campaign(
                args.campaign,
                args.ruleset,
                args.name,
                args.seed,
                setting_id=args.setting,
                rules_pack=args.rules,
                more_names=args.also,
            )
        elif args.command == "playtest":
            playtest.playtest(
                args.scenario,
                runs=args.runs,
                config=args.config,
                out=args.out,
                max_turns=args.max_turns,
                narrator=args.narrator,
            )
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


def create_campaign(
    path: Path,
    ruleset_id: str,
    name: str,
    seed: int,
    *,
    setting_id: str | None = None,
    rules_pack: str | None = None,
    more_names: Sequence[str] = (),
) -> None:
    ruleset = session.create_campaign(
        path,
        ruleset_id,
        name,
        seed,
        setting_id=setting_id,
        rules_pack=rules_pack,
        more_names=more_names,
    )
    print(f"Created {path} ({ruleset.name}).")
    print(f"Play offline with: aigm play --fake -- {shlex.quote(str(path))}")
