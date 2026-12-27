"""Plain-word orders to companions (D-146, issue #641).

When the player orders a present, living companion ("Brin, drink your potion"), the intent
model lists it in ``also`` with the companion as the actor, as for another player
character. Code checks it and the ruleset resolves it as for a player character, so the
companion's own items are used up and the rules heal, cast or strike.

- **Refused by code.** A companion who refuses to take part or is leaving (D-067's ladder)
  does not obey. A risky ask (``risky``) needs the ordering character to pass the
  ruleset's persuasion test first (:class:`~aigm.ruleset.Orders`, D-035); the test is
  rolled just before the order, and a failed test drops the order.
- **In a fight** companions have no turn of their own, so an order is carried out at once,
  after the player's action, and a companion follows at most one order a round.
- Anyone else named in ``also`` who is not a player character is still dropped.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from aigm.core import GameState
from aigm.core.names import entity_title
from aigm.pipeline.companions import LADDER, bond
from aigm.pipeline.deaths import dead
from aigm.pipeline.intent import FREEFORM
from aigm.ruleset import Action, Orders, Ruleset, StateDelta

log = logging.getLogger(__name__)

RISKY = "@order_risky"
"""Marks an order that needs the persuasion test just before it; stripped before the rules
see the action."""
TEST = "@order_test"
"""Marks the persuasion test for a risky order; stripped before the rules see it."""
PERSUADED = "order_test"
"""The detail code sets on the test's result, so only that result can let the order go."""
ORDERED = "order_round"
"""The fight round a companion last followed an order in, kept by code. Its own name, so no
ruleset mark (such as d20's tactician order) is mistaken for it."""
REFUSES = LADDER.index("refuses to take part")


def _round(state: GameState) -> int | None:
    value = (state.fight or {}).get("round")
    return value if type(value) is int else None


def refusal(state: GameState, eid: str) -> str | None:
    """Why a present companion won't follow an order now, or ``None``."""
    record = bond(state, eid)
    if record is None or eid not in state.scene.present or dead(state, eid):
        return "not a companion here"
    step = record.get("step", 0)
    if type(step) is int and step >= REFUSES:
        return LADDER[min(step, len(LADDER) - 1)]
    if state.fight and _round(state) is not None:
        if state.entities[eid].attrs.get(ORDERED) == _round(state):
            return "already followed an order this round"
    return None


def _entries(data: Any) -> list[dict]:
    raw = data.get("also") if isinstance(data, dict) else None
    return [r for r in raw if isinstance(r, dict)] if isinstance(raw, list) else []


def parse_orders(
    data: Any, state: GameState, pcs: Sequence[str], lead: str, ruleset: Ruleset, turn: int
) -> list[Action]:
    """The orders to companions in the intent's ``also``, checked; a risky one comes after
    the ordering character's persuasion test. Refused ones are logged and dropped."""
    actions: list[Action] = []
    taken: set[str] = set()
    for item in _entries(data):
        actor, kind, params = item.get("actor"), item.get("kind"), item.get("params") or {}
        if actor in pcs or not isinstance(actor, str) or bond(state, actor) is None:
            continue  # player characters are parsed elsewhere; others are dropped there
        if not isinstance(kind, str) or kind == FREEFORM or not isinstance(params, dict):
            reason: str | None = "not an action"
        elif actor in taken:
            reason = "already acting"
        else:
            reason = refusal(state, actor)
        if reason is None and item.get("risky") is True:
            test = ruleset.order_test(lead, actor) if isinstance(ruleset, Orders) else None
            if test is None:
                reason = "these rules can't persuade a companion"
            else:
                actions.append(replace(test, params={**test.params, TEST: True}))
                params = {**params, RISKY: True}
        if reason is not None:
            log.warning("turn %d: refused an order to %r: %s", turn, actor, reason)
            continue
        taken.add(actor)
        actions.append(Action(kind=kind, actor=actor, params=params))
    return actions


def unmarked(action: Action, mark: str = RISKY) -> tuple[Action, bool]:
    """The action without ``mark`` (the risky order's or the test's), and whether it had it."""
    if mark not in action.params:
        return action, False
    params = {k: v for k, v in action.params.items() if k != mark}
    return replace(action, params=params), True


def persuaded(result: object) -> bool:
    """Whether ``result`` is a persuasion test for an order, and it passed."""
    details = getattr(result, "details", {})
    return details.get(PERSUADED) is True and getattr(result, "success", False) is True


def order_marks(state: GameState, done: Sequence[str]) -> list[StateDelta]:
    """In a fight, the round each companion who followed an order did so."""
    now = _round(state)
    if not state.fight or now is None:
        return []
    return [StateDelta("set", eid, ORDERED, now) for eid in dict.fromkeys(done)]


def orders_brief(state: GameState, data: Any, pcs: Sequence[str], done: Sequence[str]) -> str:
    """Narrator context: orders to companions that code did not carry out, and why."""
    lines = []
    seen: set[str] = set()
    for item in _entries(data):
        eid = item.get("actor")
        if not isinstance(eid, str) or eid in pcs or bond(state, eid) is None:
            continue
        if eid in done and eid not in seen:
            seen.add(eid)
            continue
        name = entity_title(state.entities[eid].attrs) or eid
        why = (
            "already following another order"
            if eid in seen
            else refusal(state, eid) or "they weren't persuaded, or the rules didn't allow it"
        )
        lines.append(f"- {name} does not follow the order: {why}.")
    if not lines:
        return ""
    return "\nOrders to companions that code refused (tell it; don't carry them out):\n" + (
        "\n".join(lines)
    )
