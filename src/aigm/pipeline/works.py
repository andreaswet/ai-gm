"""Things the player and the captains build together (D-364, issue #1190).

A place in a setting pack may list ``works``: a harbour to clear, a wall to raise. Each has a
price in silver, the ambitions it suits and what the place looks like once it is done. The
player pays first; after a tenth of the price each captain here can be asked, and those it
suits add some by themselves over the months. The intent model only names what the player does;
code moves the silver, decides each answer from what the captain wants, has and thinks, and
gives the narrator the reason. An answer is never rolled, so asking twice changes nothing.
"""

from __future__ import annotations

import copy
from collections.abc import Collection, Mapping
from string import Template

from aigm.coins import COINS, pay, purse, worth
from aigm.core import GameState, apply_delta
from aigm.core.standing import NEUTRAL, standing
from aigm.dice import BACKGROUND, Dice
from aigm.llm import load_fragment
from aigm.pipeline.captains import (
    AMBITIONS,
    CAPTAIN,
    CAPTAINS,
    MONTH,
    TEMPERS,
    captains,
    captains_name,
    news_delta,
)
from aigm.ruleset import JSON, StateDelta

WORKS = "works"
"""A place's works; code adds ``gave``, who gave how much, ``asked``, the month each captain
last gave when asked, and the ``status``."""
WORK = "work"
"""The intent's field."""
PLAYER = "player"
FIRST = 10
"""The player gives one part in this many before a captain will listen."""
AGAIN = 6
"""Months before a captain who gave can be asked again."""
LEAST = 200
"""Silver below which a captain has nothing to spare."""
WARM = 20
"""What a captain thinks of the player before they pay for something that does not suit them."""
KEYS = {"id", "name", "price", "suits", "done", "news"}


def work_lines() -> dict[str, str]:
    """What the narrator is told of each answer, by its name."""
    lines = load_fragment("works", 1).splitlines()
    return dict(line.split(": ", 1) for line in lines if line)


def works_problem(value: object) -> str | None:
    """Why a pack's ``works`` can't be used, or ``None``."""
    if not isinstance(value, list) or not 1 <= len(value) <= 5:
        return "works needs a list of 1 to 5"
    for row in value:
        if not isinstance(row, dict) or set(row) != KEYS:
            return f"each of the works needs {', '.join(sorted(KEYS))}"
        texts = [row[k] for k in ("id", "name", "done", "news")]
        if not all(isinstance(t, str) and t.strip() for t in texts):
            return "the id, name, done and news of works are texts"
        if len(row["done"].split()) > 60:
            return "done must be at most 60 words, as it becomes the place's description"
        if type(row["price"]) is not int or row["price"] < FIRST:
            return f"the price of works is a whole number of at least {FIRST}"
        if not isinstance(row["suits"], list) or any(a not in [*AMBITIONS] for a in row["suits"]):
            return f"suits lists ambitions: {', '.join(AMBITIONS)}"
    if len({row["id"] for row in value}) < len(value):
        return "two works have the same id"
    return None


def open_works(state: GameState) -> list[tuple[str, JSON]]:
    """The works still to be paid for at the party's place and the places it is inside."""
    return [
        (place.id, w)
        for place in state.place_chain(state.scene.location)
        for w in place.attrs.get(WORKS) or []
        if w.get("status") != "done"
    ]


def paid(work: JSON) -> int:
    return sum(work.get("gave", {}).values())


def _here(state: GameState) -> list[str]:
    return [c for c in captains(state) if c in state.scene.present]


def work_schema(state: GameState) -> JSON:
    """The intent's ``work`` field while something is being built here, else nothing."""
    ids = [w["id"] for _, w in open_works(state)]
    if not ids or state.fight:
        return {}
    fields: JSON = {
        "id": {"enum": ids},
        "give": {"type": "integer", "minimum": 1, "description": "Silver the player pays in."},
    }
    if here := _here(state):
        fields["ask"] = {"enum": here, "description": "The captain the player asks to pay too."}
    about = "Only when the player pays for this or asks a captain here to pay for it this turn."
    return {
        WORK: {"type": "object", "required": ["id"], "properties": fields, "description": about}
    }


def works_lines(state: GameState) -> str:
    """For the intent and the narrator: what is being built here and who has paid."""
    lines = []
    for _, w in open_works(state):
        gave = [
            f"{'the player' if who == PLAYER else captains_name(state, who)} {n}"
            for who, n in w.get("gave", {}).items()
        ]
        line = f"- {w['id']}: {w['name']}, {paid(w)} of {w['price']} silver paid"
        lines.append(line + (f" ({', '.join(gave)})" if gave else ""))
    return "\n".join(lines)


def _answer(state: GameState, work: JSON, who: str) -> tuple[str, dict[str, object]]:
    """The line that tells what captain ``who`` says to paying for ``work``, and its words."""
    captain, score = captains(state)[who], standing(state.entities[who].attrs) or 0
    gave, mine = work.get("gave", {}), work.get("gave", {}).get(PLAYER, 0)
    month = _month(state)
    if mine * FIRST < work["price"]:
        return "first", {"silver": -(-work["price"] // FIRST) - mine}
    if score < NEUTRAL:
        return "distrust", {}
    if month - work.get("asked", {}).get(who, month - AGAIN) < AGAIN:
        return "gave_already", {}
    hated = next((c for c in gave if captain["feels"].get(c, 0) <= -35), None)
    if hated is not None and score < WARM:
        return "rival", {"other": captains_name(state, hated)}
    if work["suits"] and captain["ambition"] not in work["suits"] and score < WARM:
        return "not_for_me", {"wants": AMBITIONS[captain["ambition"]], "vision": captain["vision"]}
    if captain["silver"] < LEAST:
        return "poor", {}
    # A tenth of what they have, more for a cause that suits them and for a friend.
    share = 10 + 10 * (captain["ambition"] in work["suits"]) + max(0, score) // 5
    silver = min(captain["silver"] * share // 100, work["price"] - paid(work))
    if TEMPERS[captain["temper"]][1] >= 4 and score < WARM and mine < silver:
        return "match", {"silver": silver}  # the greedy want to see the player pay as much
    return "yes", {"silver": silver}


def _month(state: GameState) -> int:
    return ((state.campaign or {}).get(CAPTAINS) or {}).get("month", 0)


def _paid_in(
    state: GameState, place: str, wid: str, who: str, silver: int, day: int, asked: bool = False
) -> tuple[list[StateDelta], bool]:
    """``silver`` from ``who`` added, and the works finished once they are paid for."""
    rows = copy.deepcopy(state.entities[place].attrs[WORKS])
    work = next(w for w in rows if w["id"] == wid)
    gave = work.setdefault("gave", {})
    gave[who] = gave.get(who, 0) + silver
    if asked:
        work.setdefault("asked", {})[who] = _month(state)
    done = paid(work) >= work["price"]
    if done:
        work["status"] = "done"
    deltas = [StateDelta("set", place, WORKS, rows)]
    if done:
        deltas.append(StateDelta("set", place, "description", work["done"]))
        deltas.append(news_delta(state, day, work["news"], [c for c in gave if c != PLAYER]))
    return deltas, done


def work_deltas(
    data: object,
    state: GameState,
    actor: str,
    pcs: Collection[str],
    units: Mapping[str, int],
    day: int,
    lines: Mapping[str, str],
) -> tuple[list[StateDelta], str]:
    """What the player does for the works here this turn: silver paid in, then a captain asked;
    with the brief's lines."""
    row = data.get(WORK) if isinstance(data, dict) else None
    if not isinstance(row, dict) or state.fight or not units:
        return [], ""
    found = next(((p, w) for p, w in open_works(state) if w["id"] == row.get("id")), None)
    if found is None:
        return [], ""
    place, wid = found[0], found[1]["id"]
    deltas: list[StateDelta] = []
    told: list[str] = []

    def tell(line: str, **words: object) -> None:
        told.append(Template(lines[line]).safe_substitute(words, work=found[1]["name"]))

    def lay(new: list[StateDelta]) -> None:
        nonlocal state
        for delta in new:
            state = apply_delta(state, delta)
        deltas.extend(new)

    done, give = False, row.get("give")
    if type(give) is int and give > 0:
        give = min(give, found[1]["price"] - paid(found[1]))
        unit = "silver" if "silver" in units else min(units, key=lambda u: units[u])
        payers = [e for e in dict.fromkeys([actor, *pcs]) if e in state.entities and e in pcs]
        purses = {e: purse(state.entities[e].attrs, units) for e in payers}
        if sum(worth(p, units) // units[unit] for p in purses.values()) < give:
            tell("short", silver=give)
        else:
            left = give
            for eid, held in purses.items():
                part = min(left, worth(held, units) // units[unit])
                if part and pay(held, unit, part, units):
                    left -= part
                    lay([StateDelta("set", eid, COINS, held)])
            new, done = _paid_in(state, place, wid, PLAYER, give, day)
            lay(new)
            tell("paid", silver=give)
    who = row.get("ask")
    if not done and who in _here(state):
        work = next(w for w in state.entities[place].attrs[WORKS] if w["id"] == wid)
        line, words = _answer(state, work, who)
        if line == "yes":
            captain = copy.deepcopy(state.entities[who].attrs[CAPTAIN])
            captain["silver"] -= words["silver"]
            lay([StateDelta("set", who, CAPTAIN, captain)])
            new, done = _paid_in(state, place, wid, who, int(str(words["silver"])), day, True)
            lay(new)
        tell(line, name=captains_name(state, who), **words)
    if done:
        tell("done", now=found[1]["done"])
    return deltas, "".join(f"\n{line}" for line in told)


def spent_on_works(
    before: GameState, after: GameState, pcs: Collection[str], units: Mapping[str, int] | None
) -> dict[str, dict[str, int]]:
    """What each of ``pcs`` paid into works between the two, as a count of every coin it may
    be told in: a payment in pennies may have broken a crown, and is not taken twice."""

    def given(state: GameState) -> int:
        rows = [w for e in state.entities.values() for w in e.attrs.get(WORKS) or []]
        return sum(w.get("gave", {}).get(PLAYER, 0) for w in rows)

    if not units or given(after) == given(before):
        return {}
    lost = {
        pc: worth(purse(before.entities[pc].attrs, units), units)
        - worth(purse(after.entities[pc].attrs, units), units)
        for pc in pcs
        if pc in before.entities and pc in after.entities
    }
    return {pc: {u: n // v for u, v in units.items()} for pc, n in lost.items() if n > 0}


def works_upkeep(state: GameState, months: int, dice: Dice) -> list[StateDelta]:
    """The ``months`` the captains just lived: those a begun work suits may add silver to it."""
    out: list[StateDelta] = []
    last = _month(state)
    for month in range(last - months + 1, last + 1):
        for who, captain in captains(state).items():
            home = state.entities[who].attrs.get("home")
            place = state.entities.get(home) if isinstance(home, str) else None
            work = next(
                (
                    w
                    for w in (place.attrs.get(WORKS) or [] if place else [])
                    if w.get("status") != "done"
                    and w.get("gave", {}).get(PLAYER, 0) * FIRST >= w["price"]
                    and captain["ambition"] in w["suits"]
                ),
                None,
            )
            if work is None or who in state.scene.present or captain["silver"] < 2 * LEAST:
                continue
            if dice.roll(1, 6, f"{BACKGROUND}captains: paying for the town")[0] > 1:
                continue
            silver = min(captain["silver"] // 10, work["price"] - paid(work))
            after = {**captain, "silver": captain["silver"] - silver}
            new, _ = _paid_in(state, str(home), work["id"], who, silver, month * MONTH)
            for delta in [StateDelta("set", who, CAPTAIN, after), *new]:
                state = apply_delta(state, delta)
                out.append(delta)
    return out
