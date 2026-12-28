"""simple_d6 — a tiny original reference ruleset.

Characters have four attributes (body, mind, reflex, charm) rated 1-5, `hp` and
`max_hp`. A test rolls d6 equal to the attribute adjusted by the odds. A 5 or 6
is a hit, and one hit is enough to succeed. An `attack` deals one damage per hit.

Combat follows D-033: after the player acts, each foe still up attacks once. A
character's first fight gives it HP rolled from its danger word, `max_hp`, an
`attack` (dice per attack) and the word; from then on they are kept. A player
brought to 0 HP is defeated and comes to with 1 HP.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from aigm.core.names import entity_title
from aigm.dice import Dice
from aigm.ruleset import (
    DANGER_WORDS,
    JSON,
    Action,
    AttackRecord,
    CardDie,
    CardPart,
    Choice,
    ClockUnit,
    Foe,
    FoeTurn,
    IntentError,
    Panel,
    Pick,
    Resolution,
    RollCard,
    SheetBox,
    SheetView,
    StateDelta,
    UnknownTargetError,
)

ATTRIBUTES = ("body", "mind", "reflex", "charm")
CODE_ONLY = ("hp", "max_hp", "attack", "danger", *ATTRIBUTES)
"""Sheet entries a model may not create; the rules set them (issue #315)."""
DEFAULT_ATTRIBUTE = 2
ODDS_DICE = {"easier": 1, "normal": 0, "harder": -1}
HIT = 5
"""A die showing this or more is a hit."""


@dataclass(frozen=True)
class Danger:
    hp: tuple[int, int]
    """Lowest and highest starting HP, rolled with seeded dice."""
    attack: int
    """Dice rolled for each attack."""


# Starting numbers for a character's first fight (D-033). Tune them after play-tests.
DANGER = {
    "weak": Danger((1, 3), 1),
    "normal": Danger((2, 5), 2),
    "tough": Danger((5, 9), 3),
}
DEFAULT_DANGER = "normal"
DEFEATED_HP = 1
"""HP a defeated player comes to with."""
NOT_FIGHTERS = ("place", "item")
"""Entity kinds that never get fight numbers when attacked."""


def _starting_hp(body: int) -> int:
    return 6 + body * 2


def _max_hp(char: JSON) -> int:
    """Stored max HP, else the default for the character's body (D-027)."""
    stored = char.get("max_hp")
    if isinstance(stored, int):
        return stored
    return _starting_hp(char.get("body", DEFAULT_ATTRIBUTE))


def _hp(char: JSON) -> int:
    hp = char.get("hp")
    return hp if isinstance(hp, int) else _max_hp(char)


def _condition(char: JSON) -> str:
    hp = _hp(char)
    return "down" if hp == 0 else "wounded" if hp < _max_hp(char) else "unhurt"


def _odds(params: JSON) -> str:
    odds = params.get("odds")
    return odds if isinstance(odds, str) and odds in ODDS_DICE else "normal"


def _whole(value: object, low: int) -> bool:
    return type(value) is int and value >= low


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


class SimpleD6:
    id = "simple_d6"
    name = "Simple d6"
    version = "0.2.0"

    def character_schema(self) -> JSON:
        attr = {"type": "integer", "minimum": 1, "maximum": 5}
        return {
            "type": "object",
            "required": ["name", "hp", "max_hp", *ATTRIBUTES],
            "properties": {
                "name": {"type": "string"},
                "hp": {"type": "integer", "minimum": 0},
                "max_hp": {"type": "integer", "minimum": 1},
                "attack": {"type": "integer", "minimum": 1},
                "danger": {"enum": list(DANGER_WORDS)},
                **{a: attr for a in ATTRIBUTES},
            },
        }

    def sheet_view(self, character: JSON) -> SheetView:
        """The four attributes as boxes on the character sheet (D-157)."""
        return SheetView(
            boxes=tuple(
                SheetBox(a[:3].upper(), a.capitalize(), str(character[a]))
                for a in ATTRIBUTES
                if type(character.get(a)) is int
            )
        )

    def new_character(self, spec: JSON) -> JSON:
        char: JSON = {"name": spec.get("name", "Nameless")}
        for a in ATTRIBUTES:
            char[a] = max(1, min(5, int(spec.get(a, DEFAULT_ATTRIBUTE))))
        char["hp"] = char["max_hp"] = _starting_hp(char["body"])
        return char

    def action_schema(self) -> JSON:
        odds = {"enum": list(ODDS_DICE), "default": "normal"}
        return {
            "oneOf": [
                {
                    "properties": {
                        "kind": {"const": "test"},
                        "params": {
                            "required": ["attribute"],
                            "properties": {
                                "attribute": {"enum": list(ATTRIBUTES)},
                                "odds": odds,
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
                {
                    "description": "Try to get away from a fight.",
                    "properties": {
                        "kind": {"const": "flee"},
                        "params": {"properties": {"odds": odds}},
                    },
                },
                {
                    "description": "Rest to recover HP. Works only when nobody is fighting.",
                    "properties": {"kind": {"const": "rest"}, "params": {"properties": {}}},
                },
            ]
        }

    def _test(
        self, by: str, actor: JSON, attribute: str, odds: str, dice: Dice
    ) -> tuple[bool, int]:
        if attribute not in ATTRIBUTES:
            raise ValueError(f"unknown attribute {attribute!r}")
        pool = max(1, actor.get(attribute, DEFAULT_ATTRIBUTE) + ODDS_DICE[odds])
        rolls = dice.roll(pool, 6, label=f"{attribute} test", by=by)
        hits = sum(1 for r in rolls if r >= HIT)
        return hits > 0, hits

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
        changes.set(foe.id, "danger", word)

    def resolve(self, action: Action, state: JSON, dice: Dice) -> Resolution:
        changes = _Changes(state)
        actor = changes[action.actor]
        actor_name = changes.name(action.actor)
        if action.kind == "test":
            attr = action.params["attribute"]
            odds = _odds(action.params)
            ok, hits = self._test(action.actor, actor, attr, odds, dice)
            hit_label = "hit" if hits == 1 else "hits"
            return Resolution(
                success=ok,
                summary=f"{actor_name} {'passes' if ok else 'fails'} a {attr} test "
                f"({odds} odds, {hits} {hit_label})",
                details={"hits": hits, "odds": odds, "rolled": list(dice.log[-1].results)},
            )
        if action.kind == "attack":
            target_id = action.params["target"]
            if not isinstance(target_id, str):
                raise ValueError("attack target must be an entity ID")
            if target_id not in state["entities"]:
                raise UnknownTargetError(target_id)
            if target_id != action.actor and changes[target_id].get("kind") not in NOT_FIGHTERS:
                # Being attacked is a fight: numbers first, then the blow (D-033).
                danger = next((f.danger for f in action.foes if f.id == target_id), None)
                self._first_fight(changes, Foe(target_id, danger), dice)
            ok, hits = self._test(action.actor, actor, "reflex", "normal", dice)
            if ok:
                changes.set(target_id, "hp", max(0, _hp(changes[target_id]) - hits))
            return Resolution(
                success=ok,
                summary=f"{actor_name} attacks {changes.name(target_id)}: "
                + (f"hit for {hits} damage" if ok else "miss"),
                deltas=changes.deltas,
                details={
                    "hits": hits,
                    "damage": hits if ok else 0,
                    "rolled": list(dice.log[-1].results),
                    "attack": {
                        "name": actor_name,
                        "target": changes.name(target_id),
                        "hit": ok,
                        "damage": hits if ok else 0,
                    },
                },
            )
        if action.kind == "flee":
            odds = _odds(action.params)
            ok, hits = self._test(action.actor, actor, "reflex", odds, dice)
            return Resolution(
                success=ok,
                summary=f"{actor_name} {'gets away' if ok else 'fails to get away'} "
                f"({odds} odds, {hits} {'hit' if hits == 1 else 'hits'})",
                details={
                    "hits": hits,
                    "odds": odds,
                    "fled": ok,
                    "rolled": list(dice.log[-1].results),
                },
            )
        if action.kind == "rest":
            fighting = [f.id for f in action.foes if _hp(changes[f.id]) > 0]
            if fighting:
                names = ", ".join(changes.name(eid) for eid in fighting)
                return Resolution(
                    success=False,
                    summary=f"{actor_name} can't rest while fighting {names}",
                    details={"rested": False},
                )
            changes.set(action.actor, "hp", _max_hp(actor))
            return Resolution(
                success=True,
                summary=f"{actor_name} rests and is back to full health",
                deltas=changes.deltas,
                details={"rested": True},
            )
        raise ValueError(f"unknown action kind {action.kind!r}")

    def choices(self, action: Action, resolution: Resolution, state: JSON) -> list[Choice]:
        return []  # Simple d6 never pauses after a roll.

    def choose(
        self, action: Action, resolution: Resolution, pick: Pick, state: JSON, dice: Dice
    ) -> Resolution:
        raise IntentError(f"Simple d6 offers no choice {pick.choice!r}")

    def resolve_attacks(
        self,
        action: Action,
        resolution: Resolution | None,
        state: JSON,
        dice: Dice,
        phase: str = "after",
    ) -> Resolution:
        if phase == "before":
            return Resolution(True, "")  # simple d6 has no card order: the player acts first
        changes = _Changes(state)
        defender = action.actor
        attacks: list[JSON] = []
        defeated = False
        fled = resolution is not None and resolution.details.get("fled") is True
        for foe in () if fled else action.foes:
            self._first_fight(changes, foe, dice)
            char = changes[foe.id]
            if _hp(char) == 0:
                continue  # down: no attack
            name = changes.name(foe.id)
            rolls = dice.roll(char["attack"], 6, label=f"{name} attack")
            hits = sum(1 for r in rolls if r >= HIT)
            attacks.append({"attacker": foe.id, "name": name, "hit": hits > 0, "damage": hits})
            if hits:
                hp = max(0, _hp(changes[defender]) - hits)
                changes.set(defender, "hp", hp)
                if hp == 0:
                    defeated = True
                    changes.set(defender, "hp", DEFEATED_HP)
                    break  # the player is out of the fight
        fight = [
            {
                "id": eid,
                "name": changes.name(eid),
                "state": "defeated" if eid == defender and defeated else _condition(changes[eid]),
            }
            for eid in (defender, *(foe.id for foe in action.foes))
        ]
        base = resolution or Resolution(success=True, summary="")
        details = {
            **base.details,
            "defender": changes.name(defender),
            "attacks": attacks,
            "fight": fight,
            "defeated": defeated,
        }
        return Resolution(base.success, base.summary, [*base.deltas, *changes.deltas], details)

    def panel(self, actor: str, state: JSON) -> Panel | None:
        return None  # Simple d6 has no fight panel.

    def foe_target(
        self,
        action: Action,
        resolution: Resolution,
        state: JSON,
        dice: Dice,
        phase: str = "after",
    ) -> FoeTurn | None:
        return None  # foes attack the acting character

    def turn_of(self, state: JSON) -> str | None:
        return None  # no turn order: the player chooses who acts

    def press(self, actor: str, button: str, option: str | None, state: JSON) -> Action:
        raise IntentError(f"Simple d6 has no button {button!r}")

    def clock_units(self) -> tuple[ClockUnit, ...]:
        return ()  # no game clock

    def defence_choices(
        self,
        action: Action,
        resolution: Resolution,
        state: JSON,
        dice: Dice,
        phase: str = "after",
    ) -> list[Choice]:
        return []

    def cannot_act(self, action: Action, state: JSON) -> str | None:
        return None

    def upkeep(self, state: JSON, dice: Dice) -> Resolution | None:
        return None  # nothing runs on its own

    def campaign_over(self, state: JSON, pcs: list[str]) -> bool:
        return False  # the player is defeated, not killed (D-033)

    def health(self, character: JSON) -> tuple[int, int] | None:
        hp = character.get("hp")
        if not isinstance(hp, int):
            return None
        return hp, max(hp, _max_hp(character))

    def validate_delta(self, delta: StateDelta, state: JSON) -> bool:
        if delta.op == "create" and delta.path.split(".")[0] in CODE_ONLY:
            return False  # only the rules write fight numbers (issue #315)
        if delta.path == "hp":
            return _whole(delta.value, 0)
        if delta.path in ("max_hp", "attack"):
            return _whole(delta.value, 1)
        if delta.path == "danger":
            return delta.value in DANGER_WORDS
        if delta.path in ATTRIBUTES:
            return _whole(delta.value, 1) and delta.value <= 5
        return True

    def roll_cards(self, resolution: Resolution) -> list[RollCard]:
        """A card for the player's test or attack, then one per foe attack (D-065)."""
        details = resolution.details
        cards: list[RollCard] = []
        hits = details.get("hits")
        rolled = details.get("rolled")  # the pool as it landed, spun on the card (D-155)
        pool = tuple(CardDie(6, r) for r in _list(rolled) if type(r) is int)
        own = resolution.player_attack
        if own is not None:
            cards.append(replace(_attack_card(own), dice=pool))
        elif isinstance(hits, int):
            words = "Success" if resolution.success else "Failure"
            part = CardPart("Dice showing 5 or 6", str(hits))
            odds = str(details.get("odds") or "")
            cards.append(RollCard("Test", words, resolution.success, odds, (), (part,), dice=pool))
        cards += [_attack_card(attack) for attack in resolution.foe_attacks]
        return cards

    def narration_brief(self, resolution: Resolution) -> str:
        lines = [resolution.summary + "."] if resolution.summary else []
        details = resolution.details
        if "fight" not in details:
            return " ".join(lines)
        if details.get("fled"):
            lines.append("No attacks follow.")
        for attack in resolution.foe_attacks:
            outcome = f"hit for {attack.damage} damage" if attack.hit else "miss"
            lines.append(f"{attack.attacker} attacks {attack.target}: {outcome}.")
        states = "; ".join(f"{f['name']} is {f['state']}" for f in details["fight"])
        lines.append(f"Now: {states}.")
        if details.get("defeated"):
            defender = details.get("defender") or "The player"
            lines.append(
                f"{defender} is defeated, not killed: captured, robbed or left for dead, "
                f"as fits the story, and comes to later with {DEFEATED_HP} HP."
            )
        return " ".join(lines)


RULESET = SimpleD6()


def _attack_card(attack: AttackRecord) -> RollCard:
    hit = attack.hit
    part = CardPart("Damage", str(attack.damage))
    title = f"{attack.attacker} → {attack.target}"
    return RollCard(title, "Hit" if hit else "Miss", hit, "Attack", (), (part,) if hit else ())


def _list(value: object) -> list[object]:
    return value if isinstance(value, list) else []
