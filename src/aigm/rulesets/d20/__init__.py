"""d20 — a general roll-under ruleset (D-024, D-033 step 2).

A roll is one d20 against a skill, or an attribute when no skill fits: equal to
or under succeeds. A natural 1 always succeeds and a natural 20 always fails;
both are special results. Each boon or bane adds a d20: keep the lowest for a
boon, the highest for a bane. Boons and banes cancel one for one, and each one
carries a reason. Every condition gives a bane on its attribute and that
attribute's skills.

Characters have six attributes, skills (a base chance from the attribute,
double when trained), HP, WP and conditions. The skill list, attribute links,
base-chance table, conditions and starting character come from a rules pack.

Combat is not built yet. Foes' attacks follow the contract's minimal shape
(D-033) until the combat issues replace it: a foe's first fight gives it HP, an
attack chance and a damage die from its danger word, and each foe still up
rolls one attack.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from aigm.core.names import entity_title
from aigm.dice import Dice
from aigm.ruleset import DANGER_WORDS, JSON, Action, Foe, Resolution, StateDelta
from aigm.rulesets.d20.pack import RulesPack, load_rules_pack

SIDES = 20
NATURAL_SUCCESS = 1
NATURAL_FAILURE = 20
ODDS = ("easier", "normal", "harder")
ODDS_REASON = {"easier": "the GM judged it easier", "harder": "the GM judged it harder"}


@dataclass(frozen=True)
class Danger:
    hp: tuple[int, int]
    """Lowest and highest starting HP, rolled with seeded dice."""
    attack: int
    """The chance a foe's attack roll must be equal to or under."""
    damage: int
    """Sides of the damage die."""


# Our own stopgap numbers for foes' first fights (D-033), until d20 combat is built.
DANGER = {
    "weak": Danger((2, 6), 8, 4),
    "normal": Danger((5, 10), 11, 6),
    "tough": Danger((10, 18), 14, 8),
}
DEFAULT_DANGER = "normal"
NOT_FIGHTERS = ("place", "item")


@dataclass(frozen=True)
class D20Roll:
    target: int
    dice: tuple[int, ...]
    kept: int
    success: bool

    @property
    def natural(self) -> int | None:
        return self.kept if self.kept in (NATURAL_SUCCESS, NATURAL_FAILURE) else None


def roll_under(target: int, boons: list[str], banes: list[str], dice: Dice, label: str) -> D20Roll:
    """Roll a d20 against ``target``, one extra die per boon or bane left after netting."""
    net = len(boons) - len(banes)
    results = dice.roll(1 + abs(net), SIDES, label=label)
    kept = min(results) if net >= 0 else max(results)
    success = kept == NATURAL_SUCCESS or (kept != NATURAL_FAILURE and kept <= target)
    return D20Roll(target, results, kept, success)


def _whole(value: object, low: int) -> bool:
    return type(value) is int and value >= low


def _hp(char: JSON, name: str) -> int:
    hp = char.get("hp")
    if not _whole(hp, 0):
        raise ValueError(f"{name} has no HP")
    return hp


def _condition(char: JSON) -> str:
    hp = char["hp"]
    max_hp = char.get("max_hp", hp)
    return "at 0 HP" if hp == 0 else "wounded" if hp < max_hp else "unhurt"


class _Changes:
    """Working copies of the characters a resolution changes, and the deltas it makes."""

    def __init__(self, state: JSON) -> None:
        self._entities: dict[str, JSON] = state["entities"]
        self._copies: dict[str, JSON] = {}
        self.deltas: list[StateDelta] = []

    def __getitem__(self, entity_id: str) -> JSON:
        if entity_id not in self._copies:
            self._copies[entity_id] = dict(self._entities[entity_id])
        return self._copies[entity_id]

    def name(self, entity_id: str) -> str:
        return entity_title(self[entity_id]) or entity_id

    def set(self, entity_id: str, path: str, value: object) -> None:
        self[entity_id][path] = value
        self.deltas.append(StateDelta("set", entity_id, path, value))


class D20:
    id = "d20"
    version = "0.1.0"

    def __init__(self, pack: RulesPack) -> None:
        self.pack = pack
        self.name = f"d20 roll-under ({pack.name})"

    def character_schema(self) -> JSON:
        attr = {"type": "integer", "minimum": 1, "maximum": self.pack.max_attribute}
        return {
            "type": "object",
            "required": [
                "name",
                *self.pack.attributes,
                "skills",
                "hp",
                "max_hp",
                "wp",
                "max_wp",
                "conditions",
            ],
            "properties": {
                "name": {"type": "string"},
                **{a: attr for a in self.pack.attributes},
                "skills": {
                    "type": "object",
                    "properties": {s: {"type": "integer", "minimum": 1} for s in self.pack.skills},
                },
                "hp": {"type": "integer", "minimum": 0},
                "max_hp": {"type": "integer", "minimum": 1},
                "wp": {"type": "integer", "minimum": 0},
                "max_wp": {"type": "integer", "minimum": 1},
                "conditions": {
                    "type": "array",
                    "items": {"enum": list(self.pack.conditions)},
                    "uniqueItems": True,
                },
                "attack": {"type": "integer", "minimum": 1},
                "damage": {"type": "integer", "minimum": 1},
                "danger": {"enum": list(DANGER_WORDS)},
            },
        }

    def new_character(self, spec: JSON) -> JSON:
        """The pack's starting character with the given name (D-024)."""
        pack = self.pack
        values: dict[str, int] = pack.character["attributes"]
        trained = pack.character["trained"]
        skills = {
            skill: pack.base(values[attribute]) * (2 if skill in trained else 1)
            for skill, attribute in pack.skills.items()
        }
        hp, wp = values[pack.hp_attribute], values[pack.wp_attribute]
        return {
            "name": spec.get("name", "Nameless"),
            **values,
            "skills": skills,
            "hp": hp,
            "max_hp": hp,
            "wp": wp,
            "max_wp": wp,
            "conditions": [],
        }

    def action_schema(self) -> JSON:
        return {
            "oneOf": [
                {
                    "description": "Roll a d20 equal to or under a skill, or under an "
                    "attribute when no skill fits.",
                    "properties": {
                        "kind": {"const": "test"},
                        "params": {
                            "required": ["skill"],
                            "properties": {
                                "skill": {"enum": [*self.pack.skills, *self.pack.attributes]},
                                "odds": {"enum": list(ODDS), "default": "normal"},
                            },
                        },
                    },
                }
            ]
        }

    def _target(self, char: JSON, skill: str, name: str) -> tuple[str, int]:
        """The attribute a roll uses and the chance to roll under."""
        pack = self.pack
        if skill in pack.attributes:
            attribute = skill
        elif skill in pack.skills:
            attribute = pack.skills[skill]
            value = char.get("skills", {}).get(skill)
            if _whole(value, 1):
                return attribute, value
        else:
            raise ValueError(f"unknown skill {skill!r}")
        value = char.get(attribute)
        if not _whole(value, 1):
            raise ValueError(f"{name} has no {attribute}")
        return attribute, value if skill == attribute else pack.base(value)

    def resolve(self, action: Action, state: JSON, dice: Dice) -> Resolution:
        if action.kind != "test":
            raise ValueError(f"unknown action kind {action.kind!r}")
        char = state["entities"][action.actor]
        name = entity_title(char) or action.actor
        skill = action.params.get("skill")
        if not isinstance(skill, str):
            raise ValueError("a test needs a skill or attribute")
        attribute, target = self._target(char, skill, name)
        odds = action.params.get("odds")
        odds = odds if odds in ODDS else "normal"
        boons = [ODDS_REASON[odds]] if odds == "easier" else []
        banes = [ODDS_REASON[odds]] if odds == "harder" else []
        banes += [
            f"{condition} condition"
            for condition in char.get("conditions", [])
            if self.pack.conditions.get(condition) == attribute
        ]
        roll = roll_under(target, boons, banes, dice, f"{skill} roll")
        reasons = "".join(
            f"; {word}: {', '.join(items)}"
            for word, items in (("boons", boons), ("banes", banes))
            if items
        )
        return Resolution(
            success=roll.success,
            summary=f"{name} {'succeeds' if roll.success else 'fails'} at {skill} "
            f"(rolled {roll.kept} against {target}{reasons})",
            details={
                "skill": skill,
                "target": target,
                "roll": roll.kept,
                "dice": list(roll.dice),
                "boons": boons,
                "banes": banes,
                "natural": roll.natural,
                "odds": odds,
            },
        )

    def _first_fight(self, changes: _Changes, foe: Foe, dice: Dice) -> None:
        """Give a character its fight numbers, once. Characters that have them keep them."""
        char = changes[foe.id]
        if "attack" in char:
            return
        word = foe.danger if foe.danger in DANGER else DEFAULT_DANGER
        danger = DANGER[word]
        low, high = danger.hp
        (roll,) = dice.roll(1, high - low + 1, label=f"{changes.name(foe.id)} HP")
        hp = low + roll - 1
        changes.set(foe.id, "hp", hp)
        changes.set(foe.id, "max_hp", hp)
        changes.set(foe.id, "attack", danger.attack)
        changes.set(foe.id, "damage", danger.damage)
        changes.set(foe.id, "danger", word)

    def resolve_attacks(
        self, action: Action, resolution: Resolution | None, state: JSON, dice: Dice
    ) -> Resolution:
        changes = _Changes(state)
        defender = action.actor
        defender_name = changes.name(defender)
        _hp(changes[defender], defender_name)
        attacks: list[JSON] = []
        for foe in action.foes:
            if changes[foe.id].get("kind") in NOT_FIGHTERS:
                continue
            self._first_fight(changes, foe, dice)
            char = changes[foe.id]
            name = changes.name(foe.id)
            if _hp(char, name) == 0:
                continue  # down: no attack
            roll = roll_under(char["attack"], [], [], dice, f"{name} attack")
            damage = (
                sum(dice.roll(1, char["damage"], label=f"{name} damage")) if roll.success else 0
            )
            attacks.append(
                {"attacker": foe.id, "name": name, "hit": roll.success, "damage": damage}
            )
            if damage:
                changes.set(defender, "hp", max(0, _hp(changes[defender], defender_name) - damage))
        fight = [
            {"id": eid, "name": changes.name(eid), "state": _condition(changes[eid])}
            for eid in (defender, *(foe.id for foe in action.foes))
            if "hp" in changes[eid]
        ]
        base = resolution or Resolution(success=True, summary="")
        details = {**base.details, "defender": defender_name, "attacks": attacks, "fight": fight}
        return Resolution(base.success, base.summary, [*base.deltas, *changes.deltas], details)

    def health(self, character: JSON) -> tuple[int, int] | None:
        hp = character.get("hp")
        if not isinstance(hp, int):
            return None
        max_hp = character.get("max_hp")
        return hp, max(hp, max_hp if isinstance(max_hp, int) else hp)

    def validate_delta(self, delta: StateDelta, state: JSON) -> bool:
        pack, path, value = self.pack, delta.path, delta.value
        if path in ("hp", "wp"):
            return _whole(value, 0)
        if path in ("max_hp", "max_wp", "attack", "damage"):
            return _whole(value, 1)
        if path == "danger":
            return value in DANGER_WORDS
        if path in pack.attributes:
            return _whole(value, 1) and value <= pack.max_attribute
        if path == "skills":
            return isinstance(value, dict) and all(
                skill in pack.skills and _whole(chance, 1) for skill, chance in value.items()
            )
        if path.startswith("skills."):
            return path.removeprefix("skills.") in pack.skills and _whole(value, 1)
        if path == "conditions":
            if delta.op in ("add", "remove"):
                return value in pack.conditions
            return (
                isinstance(value, list)
                and all(isinstance(c, str) and c in pack.conditions for c in value)
                and len(set(value)) == len(value)
            )
        return True

    def narration_brief(self, resolution: Resolution) -> str:
        lines = [resolution.summary + "."] if resolution.summary else []
        details = resolution.details
        natural = details.get("natural")
        if natural == NATURAL_SUCCESS:
            lines.append("A natural 1: a special success, better than a plain one.")
        elif natural == NATURAL_FAILURE:
            lines.append("A natural 20: a special failure, worse than a plain one.")
        if "fight" not in details:
            return " ".join(lines)
        for attack in resolution.foe_attacks:
            outcome = f"hit for {attack.damage} damage" if attack.hit else "miss"
            lines.append(f"{attack.attacker} attacks {attack.target}: {outcome}.")
        if details["fight"]:
            states = "; ".join(f"{f['name']} is {f['state']}" for f in details["fight"])
            lines.append(f"Now: {states}.")
        return " ".join(lines)


def with_rules_pack(folder: Path) -> D20:
    """The ruleset with the rules pack in ``folder`` (see :mod:`aigm.registry`)."""
    return D20(load_rules_pack(folder))
