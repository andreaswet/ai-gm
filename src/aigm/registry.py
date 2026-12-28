"""Load rulesets by id. Core code uses this instead of importing rulesets.

A game is an installed package that names its ruleset in the ``aigm.games`` entry point group
of its ``pyproject.toml`` (D-399). Its module exposes ``RULESET``, or, if it reads a rules data pack
(D-024), ``with_rules_pack(folder)`` that returns the ruleset for that pack.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import cache
from importlib.metadata import EntryPoint, entry_points
from pathlib import Path
from types import ModuleType

from aigm.ruleset import Ruleset, RulesPackError


@cache
def _games() -> dict[str, EntryPoint]:
    return {game.name: game for game in entry_points(group="aigm.games")}


def available() -> list[str]:
    return sorted(_games())


def _module(ruleset_id: str) -> ModuleType:
    if ruleset_id not in _games():
        raise ModuleNotFoundError(f"No game with the ruleset {ruleset_id!r} is installed.")
    return _games()[ruleset_id].load()


def look_folder(ruleset_id: str) -> Path | None:
    """The game's folder ``look``: its ``look.css`` for the new screens, with the fonts that
    names (D-419). Anyone can fetch these files, so nothing private goes there."""
    folder = Path(_module(ruleset_id).__file__ or "").parent / "look"
    return folder if folder.is_dir() else None


def uses_rules_pack(ruleset_id: str) -> bool:
    return hasattr(_module(ruleset_id), "with_rules_pack")


PackCheck = Callable[[object], tuple[object, list[str]]]
"""Reads one field of a setting pack: the value to keep, or ``None`` for nothing, and every
reason it can't be used."""


def pack_fields(kind: str) -> dict[str, PackCheck]:
    """The fields the games add to a setting pack's ``place`` or table ``row``, each with its
    check. A game lists its own in ``PACK_FIELDS`` (D-399)."""
    found: dict[str, PackCheck] = {}
    for ruleset_id in available():
        found |= getattr(_module(ruleset_id), "PACK_FIELDS", {}).get(kind, {})
    return found


def load(ruleset_id: str, rules_pack: Path | None = None) -> Ruleset:
    """The ruleset, with the rules pack in folder ``rules_pack`` if it uses one."""
    module = _module(ruleset_id)
    if hasattr(module, "with_rules_pack"):
        if rules_pack is None:
            raise RulesPackError(f"Ruleset {ruleset_id} needs a rules pack.")
        rs = module.with_rules_pack(rules_pack)
    elif rules_pack is not None:
        raise RulesPackError(f"Ruleset {ruleset_id} doesn't use a rules pack.")
    else:
        rs = module.RULESET
    if not isinstance(rs, Ruleset):
        raise TypeError(f"{ruleset_id} does not implement Ruleset")
    return rs
