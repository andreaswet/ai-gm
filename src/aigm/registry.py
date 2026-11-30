"""Load rulesets by id. Core code uses this instead of importing rulesets."""

from __future__ import annotations

import importlib
import pkgutil

from aigm import rulesets as _pkg
from aigm.ruleset import Ruleset


def available() -> list[str]:
    return sorted(m.name for m in pkgutil.iter_modules(_pkg.__path__) if m.ispkg)


def load(ruleset_id: str) -> Ruleset:
    module = importlib.import_module(f"aigm.rulesets.{ruleset_id}")
    rs = module.RULESET
    if not isinstance(rs, Ruleset):
        raise TypeError(f"{ruleset_id}.RULESET does not implement Ruleset")
    return rs
