"""Animals of the characters' own: companions in the scene, never gear (D-243)."""

from __future__ import annotations

import re
from collections.abc import Collection

from aigm.core.delta import SCENE_TARGET
from aigm.ruleset import StateDelta
from aigm.rulesets.d20_dr.sheet import Changes


def free_id(changes: Changes, name: str) -> str:
    """An ID made from ``name`` that nothing has yet: "rope-monkey-1"."""
    slug = re.sub(r"[^a-z0-9_-]+", "-", name.lower()).strip("-_")[:50] or "helper"
    n = 1
    while changes.taken(f"{slug}-{n}"):
        n += 1
    return f"{slug}-{n}"


def let_out(pets: Collection[str], changes: Changes, heroes: list[str]) -> None:
    """Each pet among the heroes' things becomes a living companion at their side. It has a
    label and no name, so the player can still name it."""
    for hero in heroes:
        items = changes[hero].get("items") if hero in changes else None
        found = [k for k in items if k in pets] if isinstance(items, dict) else []
        if not found:
            continue
        assert isinstance(items, dict)
        changes.set(hero, "items", {k: n for k, n in items.items() if k not in found})
        for pet in found:
            for _ in range(items[pet]):
                eid, label = free_id(changes, pet), f"{changes.name(hero)}'s {pet}"
                changes.create(
                    eid,
                    {
                        "kind": "character",
                        "label": label,
                        "creature": "animal",
                        "companion": True,
                        "pet_of": hero,
                    },
                )
                changes.deltas.append(StateDelta("add", SCENE_TARGET, "present", eid))
                changes.notes.append(f"{label} travels along as a companion.")
