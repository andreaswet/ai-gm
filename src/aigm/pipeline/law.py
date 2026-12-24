"""The law answers the player's crimes in town (D-143, issue #637).

A setting pack place may say who keeps the law there, as a short ``law`` text, or
``law = "none"`` for no patrols; a place without one uses the place it is inside. The
crimes a keeper answers are the wanted and owed ones at places under the same keeper
(D-083 keeps them). Code works out the fine and the stay in the cells from each crime's
size with the ruleset's :class:`~aigm.ruleset.Sentences`; the narrator only tells them.

- **The law comes.** When the party is under a keeper and a crime there is wanted, the
  brief says the law arrives this turn or the next, with what it asks. During a fight it
  waits, until the fight runs :data:`FIGHT_ROUNDS` rounds; then it comes to stop it.
- **The player's answer.** While the law is here, the extractor may report ``law``:
  ``pay``, ``cells``, ``run`` or ``fight``. Code takes the fine from the party's coins;
  what they can't pay is owed, due :data:`DEBT_DAYS` days on. The cells move the clock
  and settle the crimes. Running or fighting changes nothing here.
- **Owed fines.** An owed fine not paid by its date makes the crime wanted again.
- **Found out later.** Once a game day, each crime nobody saw may come to light with the
  turn's dice (one in :data:`FOUND_OUT`): it becomes common talk where it happened.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace

from aigm.coins import COINS, pay, pay_worth, purse, words, worth
from aigm.core import CLOCK_TARGET, FIGHT_TARGET, GameState
from aigm.core.clock import clock_label
from aigm.dice import Dice
from aigm.pipeline.crimes import COMMON, CRIMES, crimes, size
from aigm.ruleset import ALLY, JSON, ClockUnit, Ruleset, Sentences, StateDelta

LAW = "law"
NO_LAW = "none"
CHOICES = ("pay", "cells", "run", "fight")
FIGHT_ROUNDS = 3
"""Rounds of a fight under a keeper before the law comes to stop it."""
DEBT_DAYS = 7
"""Days, in the ruleset's largest clock unit, to pay what the party couldn't."""
FOUND_OUT = 6
"""A crime nobody saw comes to light on a roll of 1 on this die, once a game day."""

LAW_SCHEMA: JSON = {
    "type": "object",
    "description": "How the player answered the law this turn, if they did.",
    "required": ["choice"],
    "properties": {"choice": {"enum": list(CHOICES)}},
}


YIELD_SCHEMA: JSON = {
    "yield_to_law": {
        "type": "boolean",
        "description": "True only when the player's words give up the fight to the law that "
        "has come to stop it.",
    }
}


def gives_up(intent: object, state: GameState, ruleset: Ruleset) -> bool:
    """Whether the player gave up a fight to the law that came to stop it: the foes then
    strike no more this turn, and the extractor reports the terms taken (D-143)."""
    return (
        isinstance(intent, dict)
        and intent.get("yield_to_law") is True
        and bool(state.fight)
        and law_here(state, ruleset) is not None
    )


def keeper(state: GameState, pid: str | None) -> str | None:
    """The place whose ``law`` text holds at ``pid``, or ``None`` where nobody keeps it."""
    for place in state.place_chain(pid):
        law = place.attrs.get(LAW)
        if isinstance(law, str):
            return None if law == NO_LAW else place.id
    return None


def _answered(state: GameState, at: str) -> list[tuple[str, JSON]]:
    """Wanted and owed crimes at places under the keeper place ``at``, oldest first."""
    return [
        (pid, c)
        for pid, e in sorted(state.entities.items())
        if e.kind == "place" and keeper(state, pid) == at
        for c in crimes(state, pid)
        if c.get("status") in ("wanted", "owed")
    ]


def _fine(crime: JSON, ruleset: Sentences) -> int:
    owed = crime.get("owed")
    return owed if type(owed) is int else ruleset.sentence(size(crime))[0]


def wanted(state: GameState, at: str) -> bool:
    """Whether a crime under the keeper place ``at`` is wanted now."""
    return any(c.get("status") == "wanted" for _, c in _answered(state, at))


def helped(state: GameState) -> list[str]:
    """Those the law sent to fight on the party's side (D-279)."""
    return [eid for eid, e in state.entities.items() if e.attrs.get(ALLY) is True]


def fight_round(state: GameState) -> int:
    value = (state.fight or {}).get("round")
    return value if type(value) is int else 0


def law_here(state: GameState, ruleset: Ruleset) -> tuple[str, list[tuple[str, JSON]]] | None:
    """The keeper place and the crimes the law answers now, when it is at the party's
    place this turn: a crime is wanted there and no fight holds it back."""
    at = keeper(state, state.scene.location)
    if at is None or not isinstance(ruleset, Sentences):
        return None
    rows = _answered(state, at)
    if state.fight and (fight_round(state) < FIGHT_ROUNDS or helped(state)):
        return None
    if not any(c.get("status") == "wanted" for _, c in rows) and not state.fight:
        return None
    return at, rows


def law_open(state: GameState, ruleset: Ruleset) -> bool:
    """Whether the player may answer the law this turn: it is here, or a fine is owed to
    the law here, which the player may pay before its date."""
    if law_here(state, ruleset) is not None:
        return True
    at = keeper(state, state.scene.location)
    return (
        at is not None
        and isinstance(ruleset, Sentences)
        and not state.fight
        and any(c.get("status") == "owed" for _, c in _answered(state, at))
    )


def law_brief(
    state: GameState, ruleset: Ruleset, units: tuple[ClockUnit, ...], coins: Mapping[str, int]
) -> str:
    """Narrator context: the law arriving, with what code asks, and fines still owed."""
    at = keeper(state, state.scene.location)
    if at is None or not isinstance(ruleset, Sentences) or not coins:
        return ""
    who = state.entities[at].attrs[LAW]
    rows = _answered(state, at)
    parts: list[str] = []
    if state.fight and fight_round(state) >= FIGHT_ROUNDS and not helped(state):
        parts.append(
            f"The fight has run {fight_round(state)} rounds in a place with a law: {who} arrive "
            "now to stop it."
        )
    if law_here(state, ruleset) and rows:
        fine = sum(_fine(c, ruleset) for _, c in rows)
        cells = sum(ruleset.sentence(size(c))[1] for _, c in rows)
        listed = "; ".join(f"{c.get('what')} [{c.get('status')}]" for _, c in rows)
        line = (
            f"The law here ({who}) comes for the player this turn or the next, for: {listed}. "
            f"Code sets what it asks: a fine of {words(fine, coins)}"
        )
        if units and cells:
            line += f", or {_span(cells, units)} in the cells"
        parts.append(
            line + ". The player chooses: come quietly and pay (what they can't pay is owed, "
            f"due in {DEBT_DAYS} {units[-1].name if units else 'days'}s), come quietly and "
            "sit in the cells, run, or fight. Giving up in a fight is coming quietly. Tell "
            "these terms; never change them."
        )
    owed = [(p, c) for p, c in rows if c.get("status") == "owed"]
    if owed and not law_here(state, ruleset):
        due = min(c.get("due", 0) for _, c in owed)
        total = sum(_fine(c, ruleset) for _, c in owed)
        parts.append(
            f"The player owes the law here ({who}) {words(total, coins)}, due "
            f"{clock_label(due, units) or 'soon'}. Paying it settles the crimes; unpaid by "
            "then, they are wanted again."
        )
    return "\n\nThe law:\n" + "\n".join(parts) if parts else ""


def _span(amount: int, units: tuple[ClockUnit, ...]) -> str:
    """A stay in the cells in the largest unit it fills, such as "3 days"."""
    unit = next((u for u in reversed(units) if amount >= u.size), units[0])
    count = max(1, round(amount / unit.size))
    return f"{count} {unit.name}{'s' if count > 1 else ''}"


def law_deltas(
    report: object,
    state: GameState,
    ruleset: Ruleset,
    units: tuple[ClockUnit, ...],
    coins: Mapping[str, int],
    pcs: Sequence[str],
    where: str | None = None,
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Code's changes from the player's answer to the law: coins paid, crimes settled or
    owed, and time in the cells. ``where`` is the place the law met the player, before
    this turn's move. Rejected rows come back with why."""
    data = report if isinstance(report, dict) else {}
    row = data.get(LAW)
    if row is None:
        return [], []
    if where is not None and where != state.scene.location:
        met = state.copy()  # coins and crimes as they are now, at the place of the answer
        met.scene = replace(state.scene, location=where)
        deltas, bad = law_deltas(report, met, ruleset, units, coins, pcs)
        return deltas, bad
    choice = row.get("choice") if isinstance(row, dict) else None
    here = law_here(state, ruleset)
    if choice not in CHOICES:
        return [], [(row, f"choice must be one of {', '.join(CHOICES)}")]
    if here is None and law_open(state, ruleset):  # paying an owed fine before its date
        at = keeper(state, state.scene.location)
        assert at is not None
        if choice != "pay":
            return [], [(row, "with the law not here, the player can only pay what is owed")]
        here = at, _answered(state, at)
    if here is not None and not here[1] and state.fight and choice in ("pay", "cells"):
        return [StateDelta("set", FIGHT_TARGET, "", None)], []  # they stop when told to
    if here is None or not here[1]:
        return [], [(row, "the law isn't here for any of the player's crimes")]
    if choice in ("run", "fight"):
        return [], []
    assert isinstance(ruleset, Sentences)
    if choice == "cells" and not units:
        return [], [(row, "a game without a clock has no time in the cells")]
    changed: dict[str, list[JSON]] = {}
    for pid, _ in here[1]:
        changed.setdefault(pid, [dict(c) for c in crimes(state, pid)])
    answered = [
        c for pid, rows in changed.items() for c in rows if c.get("status") in ("wanted", "owed")
    ]
    deltas: list[StateDelta] = []
    if choice == "cells":
        stay = sum(ruleset.sentence(size(c))[1] for c in answered)
        reason = f"served {_span(stay, units)} in the cells"
        for crime in answered:
            crime.pop("owed", None), crime.pop("due", None)
            crime["status"], crime["reason"] = "settled", reason
        if stay:
            deltas.append(StateDelta("add", CLOCK_TARGET, "", stay))
    else:
        purses = {pc: purse(state.entities[pc].attrs, coins) for pc in pcs if pc in state.entities}
        money = sum(worth(p, coins) for p in purses.values())
        paid = 0
        due = state.clock + DEBT_DAYS * (units[-1].size if units else 0)
        for crime in answered:
            fine = _fine(crime, ruleset)
            part = min(fine, money - paid)
            paid += part
            if part == fine:
                crime.pop("owed", None), crime.pop("due", None)
                crime["status"], crime["reason"] = "settled", "fine paid to the law"
            else:
                crime["status"], crime["owed"] = "owed", fine - part
                crime.setdefault("due", due)
        for pc, held in purses.items():  # each pays in party order until the fine is met
            take = min(paid, worth(held, coins))
            if take:
                paid -= take
                _pay(held, take, coins)
                deltas.append(StateDelta("set", pc, COINS, held))
    deltas += [StateDelta("set", pid, CRIMES, rows) for pid, rows in sorted(changed.items())]
    if state.fight:  # giving up to the law ends the fight (D-143)
        deltas.append(StateDelta("set", FIGHT_TARGET, "", None))
    return deltas, []


def _pay(held: dict[str, int], total: int, coins: Mapping[str, int]) -> None:
    """Take ``total`` from ``held`` in one kind of coin when it can, else making change."""
    for unit, value in sorted(coins.items(), key=lambda c: -c[1]):
        if total % value == 0 and held.get(unit, 0) >= total // value:
            pay(held, unit, total // value, coins)
            return
    pay_worth(held, total, coins)


def law_upkeep(state: GameState, dice: Dice, units: tuple[ClockUnit, ...]) -> list[StateDelta]:
    """Before the brief: owed fines past their date are wanted again, and once a game day
    each crime nobody saw may come to light as common talk where it happened."""
    today = state.clock // units[-1].size if units else 0
    deltas: list[StateDelta] = []
    for pid, e in sorted(state.entities.items()):
        if e.kind != "place" or not crimes(state, pid):
            continue
        rows = [dict(c) for c in crimes(state, pid)]
        for crime in rows:
            if crime.get("status") == "owed" and crime.get("due", 0) <= state.clock and units:
                crime["status"] = "wanted"
                crime.pop("due", None)
            if crime.get("status") != "suspected" or crime.get("known_by") or not units:
                continue
            if crime.get("checked") is None:
                crime["checked"] = today  # the day it happened rolls nothing
            elif crime["checked"] < today:
                crime["checked"] = today
                (roll,) = dice.roll(1, FOUND_OUT, label=f"crime at {pid} found out")
                if roll == 1:
                    crime["known_by"] = [f"{COMMON}{pid}"]
        if rows != crimes(state, pid):
            deltas.append(StateDelta("set", pid, CRIMES, rows))
    return deltas
