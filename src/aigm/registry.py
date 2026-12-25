"""Load rulesets by id. Core code uses this instead of importing rulesets.

A ruleset package exposes ``RULESET``, or, if it reads a rules data pack
(D-024), ``with_rules_pack(folder)`` that returns the ruleset for that pack.
"""

from __future__ import annotations

import importlib
import pkgutil
from collections.abc import Callable, Mapping
from pathlib import Path
from types import ModuleType

from aigm import rulesets as _pkg
from aigm.ruleset import Ruleset, RulesPackError


def available() -> list[str]:
    return sorted(m.name for m in pkgutil.iter_modules(_pkg.__path__) if m.ispkg)


def _module(ruleset_id: str) -> ModuleType:
    return importlib.import_module(f"aigm.rulesets.{ruleset_id}")


def uses_rules_pack(ruleset_id: str) -> bool:
    return hasattr(_module(ruleset_id), "with_rules_pack")


def pack_fields(kind: str) -> dict[str, Callable[[object], tuple[object, str | None]]]:
    """The fields the games add to a setting pack's rows of a ``kind`` (``person`` or
    ``place``), each with its check: the value to keep, and why it can't be used. A ``file``
    field names a TOML file of the pack, and its check gets the text. A game lists its own in
    ``PACK_FIELDS``."""
    found: dict[str, Callable[[object], tuple[object, str | None]]] = {}
    for ruleset_id in available():
        own: Mapping[str, Mapping[str, Callable[[object], tuple[object, str | None]]]]
        own = getattr(_module(ruleset_id), "PACK_FIELDS", {})
        found |= own.get(kind, {})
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
