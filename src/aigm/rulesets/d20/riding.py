"""Riding in a fight and saddle bags (book pp. 44 and 78, issue #413).

Only a combat-trained mount (``trained`` in ``[mounts]``) can be ridden in a fight. Its
rider moves with the mount's movement, attacks with the lower of the riding skill and the
weapon skill, and dodges or breaks away with the riding skill; without the pack's saddle,
both get a bane. A lance (``mounted`` weapon) needs a trained mount. Foes may strike the
mount instead of the rider; a melee attack from the ground on a rider gets a bane. A mount
heals as a player character does while resting, but dies at 0 HP and throws its rider.
Saddle bags add rows on an animal, at most two bags an animal.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from aigm.core.names import entity_title
from aigm.ruleset import JSON, Action, IntentError, Resolution, StateDelta

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm.rulesets.d20 import D20, _Changes
    from aigm.rulesets.d20.journey import Mount
    from aigm.rulesets.d20.pack import ItemRule, RulesPack

RIDING = "riding"
"""Kept on a rider: the mount ridden."""
MOUNT_HP = "mount_hp"
"""Kept on a character whose mounts are hurt: HP left by mount."""
BAGS = 2
"""Saddle bags an animal carries."""


@dataclass(frozen=True)
class Riding:
    skill: str
    saddle: str | None = None
    """The item without which riding rolls get a bane."""


def read_riding(raw: object, skills: dict[str, str], items: dict[str, ItemRule]) -> Riding | None:
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) - {"skill", "saddle"}:
        raise ValueError("riding takes skill and saddle")
    if raw.get("skill") not in skills:
        raise ValueError("riding.skill must come from the skill list")
    saddle = raw.get("saddle")
    if saddle is not None and saddle not in items:
        raise ValueError("riding.saddle must name an item in the pack")
    return Riding(raw["skill"], saddle)


def mount(rules: D20, char: JSON) -> Mount | None:
    ridden = char.get(RIDING)
    return rules.pack.mounts.get(ridden) if isinstance(ridden, str) else None


def _carries(char: JSON, item: str) -> bool:
    return ((char.get("items") or {}).get(item) or 0) > 0


def schema(rules: D20) -> list[JSON]:
    from aigm.rulesets.d20.schema import _action_spec

    animals = [k for k, m in rules.pack.mounts.items() if m.riders and not m.pullers]
    if rules.pack.riding is None or not animals:
        return []
    return [
        _action_spec(
            "ride",
            "Mount an animal the character has, or get off it (off). In a fight this takes "
            "the action, and only a combat-trained mount can be ridden.",
            {"mount": {"enum": animals}, "off": {"type": "boolean"}},
        )
    ]


def resolve(rules: D20, action: Action, state: JSON) -> Resolution:
    char = state["entities"][action.actor]
    name = entity_title(char) or action.actor
    if action.params.get("off"):
        if not char.get(RIDING):
            raise IntentError(f"{name} isn't riding")
        return Resolution(
            True,
            f"{name} gets off the {char[RIDING].lower()}",
            [StateDelta("set", action.actor, RIDING, None)],
        )
    ridden = action.params.get("mount")
    animal = rules.pack.mounts.get(ridden) if isinstance(ridden, str) else None
    if animal is None or not animal.riders or animal.pullers:
        raise IntentError("name an animal that can be ridden")
    assert isinstance(ridden, str)
    if not _carries(char, ridden):
        raise IntentError(f"{name} has no {ridden.lower()}")
    if state.get("fight") and not animal.trained:
        raise IntentError(
            f"the {ridden.lower()} isn't trained for combat: it won't be ridden in a fight"
        )
    return Resolution(
        True,
        f"{name} mounts the {ridden.lower()}",
        [StateDelta("set", action.actor, RIDING, ridden)],
    )


def movement(rules: D20, char: JSON) -> int | None:
    animal = mount(rules, char)
    if animal is None or not animal.movement:
        return None
    return max(0, animal.movement - armor(rules, char))  # barding slows it (D-140)


def armor(rules: D20, char: JSON) -> int:
    """The armor value the ridden mount wears, or 0 (D-140)."""
    from aigm.rulesets.d20.equipment import MOUNT_ARMOR

    worn = (char.get(MOUNT_ARMOR) or {}).get(char.get(RIDING) or "")
    piece = rules.pack.armor.get(worn or "") if rules.pack.gear.mount_armor else None
    return piece.value if piece else 0


def skill(rules: D20, char: JSON) -> str | None:
    """The riding skill for a rider, else ``None``."""
    return rules.pack.riding.skill if rules.pack.riding and mount(rules, char) else None


def banes(rules: D20, char: JSON) -> list[str]:
    riding = rules.pack.riding
    if riding is None or riding.saddle is None or mount(rules, char) is None:
        return []
    return [] if _carries(char, riding.saddle) else [f"riding without a {riding.saddle.lower()}"]


def lance(rules: D20, char: JSON, name: str, mounted: bool) -> None:
    animal = mount(rules, char)
    if mounted and (animal is None or not animal.trained):
        raise IntentError(f"{name} needs a combat-trained mount to use a lance")


def from_ground(rules: D20, target: JSON, attacker: JSON) -> list[str]:
    """A bane on a melee attack from the ground on a rider."""
    if mount(rules, target) is not None and mount(rules, attacker) is None:
        return ["striking a rider from the ground"]
    return []


def strikable(rules: D20, char: JSON) -> bool:
    animal = mount(rules, char)
    return animal is not None and animal.hp > 0


def hurt(rules: D20, changes: _Changes, fight: JSON, eid: str, damage: int) -> tuple[JSON, str]:
    """Damage the rider's mount; at 0 HP it dies and throws its rider."""
    from aigm.rulesets.d20 import fights

    char = changes[eid]
    ridden = char[RIDING]
    animal = rules.pack.mounts[ridden]
    damage = max(0, damage - armor(rules, char))
    left = max(0, (char.get(MOUNT_HP) or {}).get(ridden, animal.hp) - damage)
    owner = changes.name(eid)
    if left > 0:
        changes.set(eid, MOUNT_HP, {**(char.get(MOUNT_HP) or {}), ridden: left})
        return fight, f"{owner}'s {ridden.lower()} takes {damage} damage"
    hp = {k: v for k, v in (char.get(MOUNT_HP) or {}).items() if k != ridden}
    changes.set(eid, MOUNT_HP, hp or None)
    items = dict(char.get("items") or {})
    items[ridden] = items.get(ridden, 1) - 1
    if items[ridden] <= 0:
        del items[ridden]
    changes.set(eid, "items", items)
    changes.set(eid, RIDING, None)
    return fights.with_prone(fight, eid, True), f"{owner}'s {ridden.lower()} dies and throws them"


def rest(rules: D20, changes: _Changes, eid: str, unit: str, sides: int, dice: Dice) -> list[str]:
    """A rest heals the character's hurt mounts as it would a player character."""
    hurt_ones = changes[eid].get(MOUNT_HP) or {}
    if unit not in ("stretch", "shift") or not hurt_ones:
        return []
    healed: dict[str, int] = {}
    for ridden, hp in hurt_ones.items():
        top = rules.pack.mounts[ridden].hp if ridden in rules.pack.mounts else hp
        more = top if unit == "shift" else sum(dice.roll(1, sides, label=f"{ridden} rest HP"))
        if hp + more < top:
            healed[ridden] = hp + more
    changes.set(eid, MOUNT_HP, healed or None)
    return ["the mounts rest too"]


def bag_rows(pack: RulesPack, char: JSON) -> int:
    """Rows saddle bags add: at most two bags an animal the character has."""
    held = char.get("items") or {}
    animals = sum(n for k, n in held.items() if (m := pack.mounts.get(k)) and not m.pullers)
    room, rows = BAGS * animals, 0
    bags = sorted(
        ((r.saddle_bag, n) for k, n in held.items() if (r := pack.items.get(k)) and r.saddle_bag),
        reverse=True,
    )
    for size, count in bags:
        take = min(count, room)
        rows, room = rows + take * size, room - take
    return rows
