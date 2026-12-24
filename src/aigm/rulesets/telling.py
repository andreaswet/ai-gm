"""When the GM tells a fight played by buttons, for rulesets that count rounds (D-253)."""

from __future__ import annotations

from aigm.ruleset import JSON

_FLAGS = ("dead", "surrendered")
_SHIP_FLAGS = ("sunk", "broken")
"""A ship going down, and its crew striking its colours."""


def round_over(before: JSON, now: JSON) -> bool:
    """Whether the fight has gone on to another round."""
    return (before.get("fight") or {}).get("round") != (now.get("fight") or {}).get("round")


def big_moment(before: JSON, now: JSON) -> bool:
    """Whether anyone fell, died or surrendered in between, or a ship did."""
    for eid, char in now["entities"].items():
        old = before["entities"].get(eid, {})
        if any(char.get(flag) is True and old.get(flag) is not True for flag in _FLAGS):
            return True
        if char.get("hp") == 0 and old.get("hp") != 0:
            return True
        ship, was = char.get("ship"), old.get("ship")
        if isinstance(ship, dict) and isinstance(was, dict):
            if any(ship.get(flag) is True and was.get(flag) is not True for flag in _SHIP_FLAGS):
                return True
    return False
