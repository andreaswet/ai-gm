"""What a ship's hold carries (D-123, D-264).

A ship's block keeps ``cargo``, the slots that are full, and ``hold``, the slots each of its
goods fills. A ship of an older campaign has only the count; its goods are then called
``cargo``. How many slots there are is fixed by the ship's type. The GM picks what a captured
ship carries, and a ship that has no ``hold`` yet still waits for that.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from aigm.ruleset import JSON, IntentError

UNNAMED = "cargo"
NAME_MOST = 40
"""The most letters in the name of a cargo."""
_PEOPLE = re.compile(
    r"slave|\b(captives?|prisoners?|hostages?|convicts?|passengers?|castaways?|stowaways?"
    r"|refugees?|people|persons?|humans?|child(ren)?|boys?|girls?|servants?|labou?rers?"
    r"|(wo|sea|crew|fisher|noble|gentle|work)?m[ae]n|crews?(?! (rations|provisions|supplies))"
    # As one word before another these may describe a thing: a pirate flag, sailor knives.
    r"|sailors|soldiers|marines|pirates|officers|workers|natives|settlers|colonists|families"
    r"|nobles|priests|monks|nuns)\b(?!['’])",
    re.IGNORECASE,
)


def goods(block: JSON) -> dict[str, int]:
    """The slots each cargo fills, the most first."""
    held = block.get("hold")
    if isinstance(held, dict):
        return dict(sorted(held.items(), key=lambda row: -row[1]))
    return {UNNAMED: block["cargo"]} if block.get("cargo") else {}


def free(block: JSON) -> int:
    """The empty slots; the full ones whose goods nobody has picked yet count as full."""
    return block["cargo_max"] - block["cargo"] - block.get("laden", 0)


def slots(count: int) -> str:
    return f"{count} slot{'' if count == 1 else 's'}"


def filled(held: dict[str, int]) -> JSON:
    """The entries of a ship's block for these goods."""
    return {"hold": held, "cargo": sum(held.values())}


def ok(value: object) -> bool:
    return isinstance(value, dict) and all(
        isinstance(what, str) and what and type(slots) is int and slots > 0
        for what, slots in value.items()
    )


def named(what: object) -> str:
    """The name of a cargo as it is kept. People are never cargo (D-260)."""
    name = " ".join(what.split()) if isinstance(what, str) else ""
    if not name or len(name) > NAME_MOST:
        raise IntentError(f"name the goods in up to {NAME_MOST} letters")
    if _PEOPLE.search(name):
        raise IntentError(f"people are never cargo: {name}")
    return name


def find(held: dict[str, int], what: str) -> str | None:
    """The cargo in ``held`` called ``what``, however it is written."""
    return next((name for name in held if name.casefold() == what.casefold()), None)


def add(held: dict[str, int], what: str, slots: int) -> None:
    name = find(held, what) or what
    held[name] = held.get(name, 0) + slots


def take(held: dict[str, int], what: str, slots: int) -> None:
    held[what] -= slots
    if not held[what]:
        del held[what]


def move(
    source: JSON, into: JSON, order: Iterable[str] | None = None
) -> tuple[JSON, JSON, dict[str, int]]:
    """Shift what fits of the goods in ``order``, or of everything, from one ship's hold to
    another's: the new entries of both blocks, and the slots moved."""
    left, held, room = goods(source), goods(into), free(into)
    moved: dict[str, int] = {}
    for name in list(left if order is None else order):
        count = min(left[name], room)
        if count > 0:
            take(left, name, count)
            add(held, name, count)
            moved[name], room = count, room - count
    return filled(left), filled(held), moved


def words(held: dict[str, int]) -> str:
    """The goods in a line, such as "sugar 3, rum 1"."""
    return ", ".join(f"{what} {slots}" for what, slots in held.items())


def facts(block: JSON) -> tuple[tuple[str, str], ...]:
    """The ship's hold for the player, or nothing for a ship without one."""
    if not block["cargo_max"]:
        return ()
    held = words(goods(block))
    full = f"{block['cargo']} of {block['cargo_max']} full"
    return (("Hold", f"{full} · {held}" if held else full),)
