"""simple_d6 — a tiny original reference ruleset.

Characters have four attributes (body, mind, reflex, charm) rated 1-5 and
`hp`. A test rolls d6 equal to the attribute adjusted by the odds. A 5 or 6
is a hit, and one hit is enough to succeed. An `attack` deals one damage per hit.
"""

from __future__ import annotations

from aigm.core.names import entity_title
from aigm.dice import Dice
from aigm.ruleset import JSON, Action, Resolution, StateDelta, UnknownTargetError

ATTRIBUTES = ("body", "mind", "reflex", "charm")
DEFAULT_ATTRIBUTE = 2
ODDS_DICE = {"easier": 1, "normal": 0, "harder": -1}


def _starting_hp(body: int) -> int:
    return 6 + body * 2


class SimpleD6:
    id = "simple_d6"
    name = "Simple d6"
    version = "0.1.0"

    def character_schema(self) -> JSON:
        attr = {"type": "integer", "minimum": 1, "maximum": 5}
        return {
            "type": "object",
            "required": ["name", "hp", *ATTRIBUTES],
            "properties": {
                "name": {"type": "string"},
                "hp": {"type": "integer", "minimum": 0},
                **{a: attr for a in ATTRIBUTES},
            },
        }

    def new_character(self, spec: JSON) -> JSON:
        char: JSON = {"name": spec.get("name", "Nameless")}
        for a in ATTRIBUTES:
            char[a] = max(1, min(5, int(spec.get(a, DEFAULT_ATTRIBUTE))))
        char["hp"] = _starting_hp(char["body"])
        return char

    def action_schema(self) -> JSON:
        return {
            "oneOf": [
                {
                    "properties": {
                        "kind": {"const": "test"},
                        "params": {
                            "required": ["attribute"],
                            "properties": {
                                "attribute": {"enum": list(ATTRIBUTES)},
                                "odds": {"enum": list(ODDS_DICE), "default": "normal"},
                            },
                        },
                    }
                },
                {
                    "properties": {
                        "kind": {"const": "attack"},
                        "params": {
                            "required": ["target"],
                            "properties": {"target": {"type": "string"}},
                        },
                    }
                },
            ]
        }

    def _test(self, actor: JSON, attribute: str, odds: str, dice: Dice) -> tuple[bool, int]:
        if attribute not in ATTRIBUTES:
            raise ValueError(f"unknown attribute {attribute!r}")
        pool = max(1, actor.get(attribute, DEFAULT_ATTRIBUTE) + ODDS_DICE[odds])
        rolls = dice.roll(pool, 6, label=f"{attribute} test")
        hits = sum(1 for r in rolls if r >= 5)
        return hits > 0, hits

    def resolve(self, action: Action, state: JSON, dice: Dice) -> Resolution:
        actor = state["entities"][action.actor]
        actor_name = entity_title(actor) or action.actor
        if action.kind == "test":
            attr = action.params["attribute"]
            odds = action.params.get("odds")
            if not isinstance(odds, str) or odds not in ODDS_DICE:
                odds = "normal"
            ok, hits = self._test(actor, attr, odds, dice)
            hit_label = "hit" if hits == 1 else "hits"
            return Resolution(
                success=ok,
                summary=f"{actor_name} {'passes' if ok else 'fails'} a {attr} test "
                f"({odds} odds, {hits} {hit_label})",
                details={"hits": hits, "odds": odds},
            )
        if action.kind == "attack":
            target_id = action.params["target"]
            if not isinstance(target_id, str):
                raise ValueError("attack target must be an entity ID")
            if target_id not in state["entities"]:
                raise UnknownTargetError(target_id)
            target = state["entities"][target_id]
            target_name = entity_title(target) or target_id
            ok, hits = self._test(actor, "reflex", "normal", dice)
            deltas = []
            if ok:
                hp = target.get("hp")
                if hp is None:
                    hp = _starting_hp(target.get("body", DEFAULT_ATTRIBUTE))
                deltas.append(StateDelta("set", target_id, "hp", max(0, hp - hits)))
            return Resolution(
                success=ok,
                summary=f"{actor_name} attacks {target_name}: "
                + (f"hit for {hits} damage" if ok else "miss"),
                deltas=deltas,
                details={"hits": hits, "damage": hits if ok else 0},
            )
        raise ValueError(f"unknown action kind {action.kind!r}")

    def validate_delta(self, delta: StateDelta, state: JSON) -> bool:
        if delta.path == "hp":
            return isinstance(delta.value, int) and delta.value >= 0
        if delta.path in ATTRIBUTES:
            return isinstance(delta.value, int) and 1 <= delta.value <= 5
        return True

    def narration_brief(self, resolution: Resolution) -> str:
        return resolution.summary + "."


RULESET = SimpleD6()
