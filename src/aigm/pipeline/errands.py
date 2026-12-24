"""Companions sent off on errands (D-149, issue #644).

The extractor reports an errand when the player sends a present companion, or someone the
ruleset says works for the party, off to ask around, buy something, scout or deliver a
message, quoting the player's words. Code checks they can go (a companion who refuses
orders won't, D-067), marks them away with a return time on the game clock and takes them
out of the scene.

When the time has come and no fight is on, the ruleset (:class:`~aigm.ruleset.Errands`)
rolls with the turn's dice: done, part done (a lead), failed, or held (caught somewhere,
alive). The person comes back to the party, or word comes when they are held. A held person
stays away until the extractor reports, with a quote from the narration, that the party
freed them by talk, coin, stealth or force, where they are held. The narrator only tells it.

One that didn't go well may turn out worse (D-275): they come back with news that is wrong, hurt,
or with somebody on their trail.
"""

from __future__ import annotations

import itertools
from collections.abc import Collection, Mapping, Sequence
from string import Template

from aigm.core import SCENE_TARGET, GameState
from aigm.core.names import entity_title
from aigm.dice import BACKGROUND, Dice
from aigm.llm import load_fragment
from aigm.pipeline.appointments import _quoted
from aigm.pipeline.companions import LADDER, bond
from aigm.pipeline.deaths import dead
from aigm.pipeline.orders import REFUSES
from aigm.ruleset import JSON, ClockUnit, Errands, Ruleset, StateDelta, Tasks

ERRAND = "errand"
"""A person's errand while they are away, kept by code."""
KINDS = ("ask", "buy", "scout", "deliver")
HOWS = ("talk", "coin", "stealth", "force")
DAYS = {False: 1, True: 3}
"""Days an errand takes: near, or far (``far``)."""
WORDS = 15
"""The most words in an errand's ``what`` or ``where``."""
OUTCOMES = {
    "done": "it went well: they did what they were sent to do",
    "part": "part done: they bring back a lead, not the whole thing",
    "failed": "it failed; trouble may follow them",
}

TWISTS = {"part": ("false", None, None), "failed": ("hurt", "followed", None)}
"""What an outcome may turn into, each as likely, with ``None`` for no more than it was."""
NEWS = ("ask", "scout")
"""The kinds of errand that bring news, which can be wrong."""
HURT_DIE = 6
"""HP somebody hurt on an errand loses, never the last one."""
MISLED = "misled"
"""Wrong news somebody brought back and believes: ``what`` and ``until``, kept by code."""
MISLED_DAYS = 7


def twist_lines() -> dict[str, str]:
    """What the narrator is told of each turn an errand took, by its name (D-275)."""
    lines = load_fragment("errand_twists", 1).splitlines()
    return dict(line.split(": ", 1) for line in lines if line)


_TEXT = {"type": "string"}
ERRAND_SCHEMA: JSON = {
    "type": "array",
    "description": "People the player sends off this turn to do something away from the party.",
    "items": {
        "type": "object",
        "properties": {
            "who": _TEXT,
            "kind": {"type": "string", "enum": list(KINDS)},
            "what": _TEXT,
            "where": _TEXT,
            "place": {"type": "string", "description": "The place's ID, when it has one."},
            "far": {"type": "boolean"},
            "quote": {"type": "string", "description": "The player's words sending them."},
        },
        "required": ["who", "kind", "what", "where", "quote"],
    },
}
FREED_SCHEMA: JSON = {
    "type": "array",
    "description": "Held people the narration shows the party freeing this turn.",
    "items": {
        "type": "object",
        "properties": {
            "who": _TEXT,
            "how": {"type": "string", "enum": list(HOWS)},
            "quote": {"type": "string", "description": "The narration's words."},
        },
        "required": ["who", "how", "quote"],
    },
}


def _name(state: GameState, eid: str) -> str:
    entity = state.entities.get(eid)
    return (entity_title(entity.attrs) if entity else None) or eid


def _errand(state: GameState, eid: str) -> JSON | None:
    entity = state.entities.get(eid)
    value = entity.attrs.get(ERRAND) if entity else None
    return value if isinstance(value, dict) else None


def away(state: GameState) -> list[str]:
    """Everyone on an errand or held, by ID."""
    return [eid for eid in sorted(state.entities) if _errand(state, eid) is not None]


def _cannot_go(
    state: GameState,
    ruleset: Ruleset,
    eid: str,
    pcs: Collection[str],
    here: Collection[str] | None = None,
) -> str | None:
    """Why ``eid`` can't be sent off now, or ``None``. ``here`` is who was present this
    turn, so someone the narration already walked off still counts."""
    here = state.scene.present if here is None else here
    if eid in pcs or eid not in here or eid not in state.entities or dead(state, eid):
        return "not someone present to send"
    if state.fight:
        return "not during a fight"
    if _errand(state, eid) is not None:
        return "already away on an errand"
    if (record := bond(state, eid)) is not None:
        # D-067 by the companion's own step, whether or not the narration walked them off.
        step = record.get("step", 0)
        return LADDER[min(step, len(LADDER) - 1)] if type(step) is int and step >= REFUSES else None
    if isinstance(ruleset, Errands) and ruleset.hired(eid, state.to_json()):
        return None
    return "not a companion or a hire"


def _held_here(state: GameState) -> list[str]:
    return [
        eid
        for eid in away(state)
        if (e := _errand(state, eid)) is not None
        and e.get("held") is True
        and e.get("place") == state.scene.location
    ]


def errand_fields(state: GameState, ruleset: Ruleset, pcs: Collection[str]) -> JSON:
    """The extractor's fields: ``errands`` while someone here can be sent, ``freed`` while
    someone is held where the party is."""
    if not isinstance(ruleset, Errands):
        return {}
    fields: JSON = {}
    if any(_cannot_go(state, ruleset, e, pcs) is None for e in state.scene.present):
        fields["errands"] = ERRAND_SCHEMA
    if _held_here(state):
        fields["freed"] = FREED_SCHEMA
    return fields


def _short(value: object) -> bool:
    return isinstance(value, str) and 0 < len(value.split()) <= WORDS


def errand_deltas(
    output: object,
    state: GameState,
    ruleset: Ruleset,
    units: Sequence[ClockUnit],
    pcs: Collection[str],
    player_input: str,
    narration: str,
    was_here: Collection[str] = (),
) -> tuple[list[StateDelta], list[tuple[JSON, str]]]:
    """Errands sent and held people freed this turn, and the rows code refused.
    ``was_here`` is who was present before this turn's scene report."""
    here = {*state.scene.present, *was_here}
    data = output if isinstance(output, dict) else {}
    deltas: list[StateDelta] = []
    bad: list[tuple[JSON, str]] = []
    sent: set[str] = set()
    rows = data.get("errands")
    for row in rows if isinstance(rows, list) and isinstance(ruleset, Errands) else []:
        if not isinstance(row, dict):
            continue
        eid = row.get("who")
        why = _cannot_go(state, ruleset, eid, pcs, here) if isinstance(eid, str) else "no ID"
        if why is None and eid in sent:
            why = "one errand at a time"
        if why is None and not units:
            why = "no game clock"
        if why is None and row.get("kind") not in KINDS:
            why = "unknown kind of errand"
        if why is None and not (_short(row.get("what")) and _short(row.get("where"))):
            why = f"what and where need 1 to {WORDS} words"
        if why is None and not _quoted(row.get("quote"), player_input):
            why = "quote not in the player's words"
        if why is not None:
            bad.append((row, why))
            continue
        assert isinstance(eid, str)
        place = row.get("place")
        record: JSON = {
            "kind": row["kind"],
            "what": row["what"],
            "where": row["where"],
            "due": state.clock + DAYS[row.get("far") is True] * units[-1].size,
        }
        # Where they can be held and freed: the place named, else where they set out from.
        if isinstance(place, str) and (p := state.entities.get(place)) and p.kind == "place":
            record["place"] = place
        elif state.scene.location is not None:
            record["place"] = state.scene.location
        sent.add(eid)
        deltas.append(StateDelta("set", eid, ERRAND, record))
        if eid in state.scene.present:
            deltas.append(StateDelta("remove", SCENE_TARGET, "present", eid))
    rows = data.get("freed")
    held = _held_here(state)
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        eid = row.get("who")
        if eid not in held:
            bad.append((row, "not held here"))
        elif row.get("how") not in HOWS:
            bad.append((row, "unknown way of freeing them"))
        elif not _quoted(row.get("quote"), narration):
            bad.append((row, "quote not in the narration"))
        else:
            assert isinstance(eid, str)
            held.remove(eid)
            deltas += [
                StateDelta("set", eid, ERRAND, None),
                StateDelta("add", SCENE_TARGET, "present", eid),
            ]
    return deltas, bad


def _twist(
    state: GameState,
    ruleset: Ruleset,
    dice: Dice,
    units: Sequence[ClockUnit],
    eid: str,
    record: JSON,
    outcome: str,
    made: set[str],
    lines: Mapping[str, str],
) -> tuple[list[StateDelta], str]:
    """What an errand that didn't go well turned into: the changes and the narrator's words,
    or nothing (D-275). The die is a hidden one, so it gives no wrong news away."""
    twists = TWISTS.get(outcome)
    if twists is None or (outcome == "part" and record["kind"] not in NEWS):
        return [], ""
    (roll,) = dice.roll(1, len(twists), f"{BACKGROUND}how the errand turned out")
    twist, who = twists[roll - 1], _name(state, eid)
    if twist == "false":
        until = state.clock + MISLED_DAYS * units[-1].size
        news = {"what": f"{record['what']} ({record['where']})", "until": until}
        return [StateDelta("set", eid, MISLED, news)], (lines[twist])
    if twist == "hurt" and isinstance(ruleset, Tasks):
        (lost,) = dice.roll(1, HURT_DIE, f"{BACKGROUND}hurt on the errand")
        wound = ruleset.task_points(eid, {"hp": lost}, state.to_json(), most=True)
        if wound:
            return wound, lines[twist]
    if twist == "followed":
        numbers = itertools.count(1)
        ids = (f"follower_{n}" for n in numbers)
        new = next(i for i in ids if i not in state.entities and i not in made)
        made.add(new)
        label = f"stranger on {who}'s trail"
        return [
            StateDelta("create", new, "", {"kind": "character", "label": label}),
            StateDelta("add", SCENE_TARGET, "present", new),
        ], Template(lines[twist]).substitute(follower=f"{label} ({new})")
    return [], ""


def errand_upkeep(
    state: GameState,
    ruleset: Ruleset,
    dice: Dice,
    units: Sequence[ClockUnit],
    twists: Mapping[str, str],
) -> tuple[list[StateDelta], str]:
    """Errands whose time has come, rolled by the ruleset; outside fights only."""
    if not isinstance(ruleset, Errands) or state.fight or not units:
        return [], ""
    deltas: list[StateDelta] = []
    lines: list[str] = []
    made: set[str] = set()  # IDs of the people who followed someone back this turn
    for eid in away(state):
        record = _errand(state, eid)
        assert record is not None
        if record.get("held") is True or record.get("due", 0) > state.clock:
            continue
        if dead(state, eid):
            deltas.append(StateDelta("set", eid, ERRAND, None))
            continue
        outcome, rolled = ruleset.errand(eid, record["kind"], state.to_json(), dice)
        task = f"{record['what']} ({record['where']})"
        if outcome == "held":
            deltas.append(StateDelta("set", eid, ERRAND, {**record, "held": True}))
            lines.append(
                f"Word comes that {_name(state, eid)} was caught on the errand {task} and is "
                f"held, alive, at {record['where']} until the party frees them ({rolled})."
            )
            continue
        deltas.append(StateDelta("set", eid, ERRAND, None))
        if eid not in state.scene.present:
            deltas.append(StateDelta("add", SCENE_TARGET, "present", eid))
        worse, result = _twist(state, ruleset, dice, units, eid, record, outcome, made, twists)
        deltas += worse
        result = result or OUTCOMES.get(outcome, OUTCOMES["failed"])
        lines.append(f"{_name(state, eid)} is back from the errand {task}: {result} ({rolled}).")
    return deltas, "".join(f"\n{line}" for line in lines)


def errands_brief(state: GameState, units: Sequence[ClockUnit], twists: Mapping[str, str]) -> str:
    """The narrator's lines for errands still running and people held."""
    day = units[-1].size if units else 0
    lines = []
    for eid in away(state):
        record = _errand(state, eid)
        assert record is not None
        if record.get("held") is True:
            lines.append(f"{_name(state, eid)} is held at {record['where']}; not in the scene.")
        elif day:
            left = max(1, -(-(record.get("due", 0) - state.clock) // day))
            lines.append(
                f"{_name(state, eid)} is away: {record['what']} ({record['where']}), back in "
                f"about {left} day{'s' if left > 1 else ''}; not in the scene."
            )
    for eid in state.scene.present:
        news = state.entities[eid].attrs.get(MISLED) if eid in state.entities else None
        if isinstance(news, dict) and news.get("until", 0) > state.clock:
            lines.append(
                Template(twists["misled"]).substitute(name=_name(state, eid), news=news["what"])
            )
    return "".join(f"\n{line}" for line in lines)


def away_deltas(state: GameState) -> list[StateDelta]:
    """Someone away or held is never in the scene, whatever the narration said."""
    return [
        StateDelta("remove", SCENE_TARGET, "present", eid)
        for eid in away(state)
        if eid in state.scene.present
    ]
