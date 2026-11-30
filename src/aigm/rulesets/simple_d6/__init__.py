"""simple_d6 — a tiny original reference ruleset.

Characters have four attributes (body, mind, reflex, charm) rated 1-5 and
`hp`. A test rolls (attribute) d6; each 5 or 6 is a hit. Hits >= difficulty
succeeds. An `attack` that succeeds deals (hits) damage to the target's hp.
"""

from __future__ import annotations

from aigm.dice import Dice
from aigm.ruleset import JSON, Action, Resolution, StateDelta

ATTRIBUTES = ("body", "mind", "reflex", "charm")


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
            char[a] = max(1, min(5, int(spec.get(a, 2))))
        char["hp"] = 6 + char["body"] * 2
        return char

    def action_schema(self) -> JSON:
        return {
            "oneOf": [
                {
                    "properties": {
                        "kind": {"const": "test"},
                        "params": {
                            "required": ["attribute", "difficulty"],
                            "properties": {
                                "attribute": {"enum": list(ATTRIBUTES)},
                                "difficulty": {"type": "integer", "minimum": 1},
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

    def _test(self, actor: JSON, attribute: str, difficulty: int, dice: Dice) -> tuple[bool, int]:
        rolls = dice.roll(actor[attribute], 6, label=f"{attribute} test")
        hits = sum(1 for r in rolls if r >= 5)
        return hits >= difficulty, hits

    def resolve(self, action: Action, state: JSON, dice: Dice) -> Resolution:
        actor = state["entities"][action.actor]
        if action.kind == "test":
            attr, diff = action.params["attribute"], int(action.params["difficulty"])
            ok, hits = self._test(actor, attr, diff, dice)
            return Resolution(
                success=ok,
                summary=f"{actor['name']} {'passes' if ok else 'fails'} a {attr} test "
                f"({hits}/{diff} hits)",
                details={"hits": hits, "difficulty": diff},
            )
        if action.kind == "attack":
            target_id = action.params["target"]
            target = state["entities"][target_id]
            ok, hits = self._test(actor, "reflex", 1, dice)
            deltas = []
            if ok:
                deltas.append(StateDelta("set", target_id, "hp", max(0, target["hp"] - hits)))
            return Resolution(
                success=ok,
                summary=f"{actor['name']} attacks {target['name']}: "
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
