"""Bonds between player characters (D-102, D-104).

Each player character keeps, under ``bonds``, a record of every other player character:
a starting ``line`` the player wrote and a score on the same seven levels and the same
pricing as an NPC's relationship (``relations.py``). The extractor names the kind of act
one PC did toward another; code moves the score. A bond records what happened between the
characters; the AI never decides how a PC feels, and the player can change a bond at any
time. Bonds cost nothing unless two player characters share the scene.
"""

from __future__ import annotations

import re
from collections.abc import Collection

from aigm.core import GameState
from aigm.core.names import entity_name, entity_title
from aigm.core.standing import LOW, STEPS, step
from aigm.dice import BACKGROUND, Dice
from aigm.pipeline.relations import ACTS, WITNESS, price
from aigm.ruleset import JSON, StateDelta

BONDS = "bonds"
"""On a player character: ``{other PC ID: bond}``, kept by code and the player only."""
BOND_SCENE = "bond_scene"
"""On each player character: the session number of the party's last bond scene."""
LINE_WORDS = 25
"""The most words in a bond's starting line (D-102)."""
SCENE_ODDS = 6
"""A bond scene comes on a 1 on this die, on a turn where one may come."""
LEVELS = {
    name: ((LOW if i == 0 else STEPS[i - 1][1] + 1) + top) // 2
    for i, (name, top) in enumerate(STEPS)
}
"""Where the player's choice of level puts a bond's score: the middle of each step."""

BOND_ACTS_SCHEMA: JSON = {
    "type": "array",
    "description": "Acts of one player character toward another this turn.",
    "items": {
        "type": "object",
        "required": ["by", "toward", "kind", "witness"],
        "properties": {
            "by": {"type": "string"},
            "toward": {"type": "string"},
            "kind": {"enum": list(ACTS)},
            "witness": {"enum": list(WITNESS)},
        },
    },
}


def new_bond(line: str = "", score: int = 0) -> JSON:
    return {"line": line, "score": score, "lost": 0, "last_help": None, "defining": False}


def bonds_of(state: GameState, pc: str) -> dict[str, JSON]:
    entity = state.entities.get(pc)
    value = entity.attrs.get(BONDS) if entity else None
    return dict(value) if isinstance(value, dict) else {}


def together(state: GameState, pcs: Collection[str]) -> list[str]:
    """The player characters in the scene, if at least two are; otherwise none."""
    here = [pc for pc in pcs if pc in state.scene.present and pc in state.entities]
    return here if len(here) > 1 else []


def _name(state: GameState, pc: str) -> str:
    return entity_title(state.entities[pc].attrs) or pc


def bonds_brief(state: GameState, pcs: Collection[str]) -> str:
    """Brief text while two or more player characters share the scene: each one's bond
    with the others, as a record of what happened between them."""
    here = together(state, pcs)
    lines = []
    for pc in here:
        for other, bond in bonds_of(state, pc).items():
            if other in here and other != pc and isinstance(bond, dict):
                line = f"- {_name(state, pc)} toward {_name(state, other)}: "
                line += step(bond.get("score", 0))
                if bond.get("line"):
                    line += f'. "{bond["line"]}"'
                lines.append(line)
    if not lines:
        return ""
    return (
        "\nBonds between the player characters here, a record of what has happened between "
        "them. Never write a player character's feelings or choices from it:\n" + "\n".join(lines)
    )


def acts_asked(state: GameState, pcs: Collection[str], acting: str, text: str) -> bool:
    """Whether the extractor gets the bond-act field: two player characters share the
    scene and the player's words name one other than the acting one (D-102)."""
    words = text.lower()
    for pc in together(state, pcs):
        if pc == acting:
            continue
        name = entity_name(state.entities[pc].attrs) or ""
        names = [pc, *name.lower().split()[:1]]
        if any(n and re.search(rf"\b{re.escape(n.lower())}\b", words) for n in names):
            return True
    return False


def bond_deltas(
    report: object, state: GameState, pcs: Collection[str], turn: int
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Bond changes from the extractor's ``bond_acts``, priced like an NPC's relationship
    (D-104), and the rejected rows with why. One change per pair a turn; ``changed`` keeps
    the turn a bond last moved to another level."""
    rows = report.get("bond_acts") if isinstance(report, dict) else None
    if rows is None:
        return [], []
    if not isinstance(rows, list):
        return [], [(rows, "bond_acts must be a list")]
    here = together(state, pcs)
    after: dict[str, dict[str, JSON]] = {}
    bad: list[tuple[object, str]] = []
    for row in rows:
        by = row.get("by") if isinstance(row, dict) else None
        toward = row.get("toward") if isinstance(row, dict) else None
        kind = row.get("kind") if isinstance(row, dict) else None
        witness = row.get("witness") if isinstance(row, dict) else None
        if by not in here or toward not in here or by == toward:
            bad.append((row, "a bond act is between two player characters in the scene"))
        elif kind not in ACTS or witness not in WITNESS:
            bad.append((row, "kind and witness must be from the lists"))
        elif by in after.get(toward, {}):
            bad.append((row, "one change per pair per turn"))
        else:
            assert isinstance(toward, str) and isinstance(by, str)
            bonds = after.setdefault(toward, bonds_of(state, toward))
            old = bonds.get(by) if isinstance(bonds.get(by), dict) else new_bond()
            _, new = price(old, kind, witness)
            if step(new["score"]) != step(old["score"]):
                new["changed"] = turn
            bonds[by] = new
    deltas = [StateDelta("set", pc, BONDS, bonds) for pc, bonds in after.items()]
    return deltas, bad


def set_bond(state: GameState, pc: str, other: str, level: str, line: str) -> StateDelta:
    """The player's own change to a bond on the sheet: a level and the starting line.
    A changed level counts as a fresh start there; it is not a change that earns a mark."""
    if pc == other or pc not in state.party or other not in state.party:
        raise ValueError("a bond is between two of the party's player characters")
    if level not in LEVELS:
        raise ValueError(f"level must be one of {', '.join(LEVELS)}")
    words = line.split()
    if len(words) > LINE_WORDS:
        raise ValueError(f"a bond's line has at most {LINE_WORDS} words")
    bonds = bonds_of(state, pc)
    bond = bonds.get(other) if isinstance(bonds.get(other), dict) else new_bond()
    bond = {**bond, "line": " ".join(words)}
    if step(bond["score"]) != level:
        bond = {**bond, **new_bond(bond["line"], LEVELS[level])}
    return StateDelta("set", pc, BONDS, {**bonds, other: bond})


def bond_scene(
    state: GameState, pcs: Collection[str], session: int | None, dice: Dice
) -> tuple[str, list[StateDelta]]:
    """Now and then, at most once a session, the GM sets up a moment that tests a bond
    (D-102). Code rolls when, records it on each player character, and the GM picks the
    bond and the moment. Needs a ruleset that counts sessions, two PCs with a bond here,
    and no fight."""
    here = together(state, pcs)
    if session is None or state.fight or not here:
        return "", []
    if not any(o in here for pc in here for o in bonds_of(state, pc) if o != pc):
        return "", []
    if any(state.entities[pc].attrs.get(BOND_SCENE) == session for pc in pcs):
        return "", []
    (roll,) = dice.roll(1, SCENE_ODDS, f"{BACKGROUND}bond scene")
    if roll != 1:
        return "", []
    text = (
        "\nThis turn, as GM, set up a moment that tests one of these bonds, such as a choice "
        "between two of them's wants or an old debt called in. Offer it; never decide what "
        "they feel or choose."
    )
    return text, [StateDelta("set", pc, BOND_SCENE, session) for pc in pcs]
