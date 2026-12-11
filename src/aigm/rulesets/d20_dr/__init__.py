"""d20_dr: roll a d20, add an ability modifier, meet a difficulty rating (D-122).

Characters have five ability modifiers, HP and a luck pool. A test succeeds when d20 plus
the ability is at least the DR the AI as GM picked in words. In a fight only player
characters roll: to attack, and to defend when a foe attacks. Exactly 0 HP rolls on the
pack's 0-HP table; below 0 is death. The pack holds every number that is the book's, and
the book's own words (D-122); no book text is in this repo.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from aigm.dice import Dice
from aigm.ruleset import (
    DANGER_WORDS,
    JSON,
    Action,
    AttackRecord,
    CardPart,
    CardVersus,
    Choice,
    ClockUnit,
    Foe,
    FoeTurn,
    IntentError,
    Panel,
    Pick,
    Resolution,
    RollCard,
    StateDelta,
    UnknownTargetError,
)
from aigm.rulesets.d20_dr import sheet
from aigm.rulesets.d20_dr.pack import ABILITIES, RulesPack, load_rules_pack, roll_of
from aigm.rulesets.d20_dr.sheet import Changes

ARMOR_DIE = {0: 0, 1: 2, 2: 4, 3: 6}
"""The die an armor tier subtracts from each hit."""
CODE_ONLY = (
    *ABILITIES,
    "hp",
    "max_hp",
    "luck",
    "luck_die",
    "armor",
    "damage",
    "morale",
    "dead",
    "out_until",
    "bleeding",
    "injuries",
    "scars",
    "unfed_days",
    "treatment_uses",
    "danger",
    "fled",
    "surrendered",
    "morale_tested",
    "dr_to_hit",
    "dr_to_defend",
    "leader",
)
"""Sheet entries a model may not create; the rules set them (issue #315)."""
NOT_FIGHTERS = ("place", "item")
DEFAULT_HP = 6
REST_KINDS = ("short", "long")


class D20DR:
    id = "d20_dr"
    name = "d20 against a difficulty"
    version = "0.1.0"

    def __init__(self, pack: RulesPack) -> None:
        self.pack = pack
        self._words = {d.text: d.dr for d in pack.difficulty}
        self._normal = next(
            (d.text for d in pack.difficulty if d.dr == pack.normal_dr), pack.difficulty[0].text
        )

    # --- sheets -----------------------------------------------------------------------

    def character_schema(self) -> JSON:
        low, high = self.pack.ability_range
        ability = {"type": "integer", "minimum": low, "maximum": high}
        return {
            "type": "object",
            "required": ["name", "hp", "max_hp", "luck", "luck_die", *ABILITIES],
            "properties": {
                "name": {"type": "string"},
                **dict.fromkeys(ABILITIES, ability),
                "hp": {"type": "integer", "minimum": 0},
                "max_hp": {"type": "integer", "minimum": 1},
                "luck": {"type": "integer", "minimum": 0},
                "luck_die": {"type": "integer", "minimum": 1},
                "armor": {"type": "integer", "minimum": 0, "maximum": 3},
                "damage": {"type": "string"},
                "morale": {"type": ["integer", "null"]},
                "dead": {"type": "boolean"},
                "out_until": {"type": "integer", "minimum": 0},
                "bleeding": {"type": ["object", "null"]},
                "injuries": {"type": "array"},
                "scars": {"type": "array", "items": {"type": "string"}},
                "conditions": {"type": "array", "items": {"type": "string"}},
                "unfed_days": {"type": "integer", "minimum": 0},
                "items": {
                    "type": "object",
                    "additionalProperties": {"type": "integer", "minimum": 1},
                },
            },
        }

    def new_character(self, spec: JSON) -> JSON:
        low, high = self.pack.ability_range
        scores = {}
        for name in ABILITIES:
            value = spec.get(name, 0)
            scores[name] = max(low, min(high, value if type(value) is int else 0))
        hp = spec.get("hp")
        luck_die = spec.get("luck_die")
        return sheet.new_sheet(
            str(spec.get("name") or "Nameless"),
            scores,
            hp if type(hp) is int else DEFAULT_HP + scores["toughness"],
            luck_die if type(luck_die) is int and luck_die > 0 else 2,
        )

    def health(self, character: JSON) -> tuple[int, int] | None:
        current, most = sheet.hp(character), sheet.max_hp(character)
        if current is None:
            return None
        return current, max(current, most or current)

    def clock_units(self) -> tuple[ClockUnit, ...]:
        return (
            ClockUnit("round", sheet.ROUND),
            ClockUnit("minute", sheet.MINUTE),
            ClockUnit("hour", sheet.HOUR),
            ClockUnit("day", sheet.DAY),
        )

    # --- actions ----------------------------------------------------------------------

    def action_schema(self) -> JSON:
        ability = {
            "enum": list(ABILITIES),
            "description": "The ability tested: "
            + "; ".join(f"{a}: {self.pack.abilities[a].text}" for a in ABILITIES),
        }
        difficulty = {
            "enum": list(self._words),
            "default": self._normal,
            "description": "How hard it is, judged from the scene. "
            f"Most things are {self._normal!r}.",
        }
        reason = {"type": "string", "description": "Why it is this hard, in a few plain words."}
        target = {"type": "string", "description": "The ID of the character."}
        return {
            "oneOf": [
                {
                    "description": "A risky or uncertain attempt whose outcome matters.",
                    "properties": {
                        "kind": {"const": "test"},
                        "params": {
                            "required": ["ability"],
                            "properties": {
                                "ability": ability,
                                "difficulty": difficulty,
                                "reason": reason,
                            },
                        },
                    },
                },
                {
                    "description": "Attack someone, in close combat or with a ranged weapon.",
                    "properties": {
                        "kind": {"const": "attack"},
                        "params": {
                            "required": ["target"],
                            "properties": {
                                "target": target,
                                "ranged": {"type": "boolean", "default": False},
                            },
                        },
                    },
                },
                {
                    "description": "Rest: a short breather or a long night's rest. "
                    "Not while anyone is fighting.",
                    "properties": {
                        "kind": {"const": "rest"},
                        "params": {
                            "required": ["length"],
                            "properties": {"length": {"enum": list(REST_KINDS)}},
                        },
                    },
                },
                {
                    "description": "Treat someone's wounds with a carried kit: stops "
                    "bleeding and poison, heals a little.",
                    "properties": {
                        "kind": {"const": "treat"},
                        "params": {"required": ["target"], "properties": {"target": target}},
                    },
                },
                {
                    "description": "Roll how a creature whose attitude is uncertain reacts "
                    "on meeting the party.",
                    "properties": {
                        "kind": {"const": "reaction"},
                        "params": {"required": ["target"], "properties": {"target": target}},
                    },
                },
            ]
        }

    def resolve(self, action: Action, state: JSON, dice: Dice) -> Resolution:
        changes = Changes(state)
        if action.actor not in changes:
            raise UnknownTargetError(action.actor)
        handler = {
            "test": self._test,
            "attack": self._attack,
            "rest": self._rest,
            "treat": self._treat,
            "reaction": self._reaction,
        }.get(action.kind)
        if handler is None:
            raise ValueError(f"unknown action kind {action.kind!r}")
        _bleed_out(changes)
        reason = self._cannot_act(action.actor, changes)
        if action.kind == "rest" and not sheet.is_dead(changes[action.actor]):
            reason = None  # time passes for those out cold, so they can wake
        if reason:
            return Resolution(False, reason, deltas=changes.deltas)
        bled = list(changes.deltas)
        result = handler(action, state, changes, dice)
        if bled and result.deltas[: len(bled)] != bled:
            result = replace(result, deltas=bled + list(result.deltas))
        return result

    def _difficulty(self, params: JSON) -> tuple[str, int]:
        word = params.get("difficulty", self._normal)
        if word not in self._words:
            raise IntentError(f"unknown difficulty {word!r}")
        return word, self._words[word]

    def _dr(self, char: JSON, ability: str, dr: int, clock: int, rows: list[list[str]]) -> int:
        """The DR after the bleeding and carrying rules."""
        bleeding = sheet.bleeding_dr(char, clock)
        if bleeding > dr:
            rows.append(["Bleeding", f"DR {bleeding}"])
            dr = bleeding
        if ability in ("strength", "agility") and self._over_carry(char, clock):
            dr += self.pack.carry.over_dr
            rows.append(["Carrying too much", f"DR +{self.pack.carry.over_dr}"])
        return dr

    def _over_carry(self, char: JSON, clock: int) -> bool:
        held = char.get("items")
        count = sum(v for v in held.values() if type(v) is int) if isinstance(held, dict) else 0
        return count > self.pack.carry.base + sheet.ability(char, "strength", clock)

    def _roll(
        self, changes: Changes, eid: str, ability: str, dr: int, dice: Dice, rows: list[list[str]]
    ) -> tuple[bool, int, int, int]:
        """A test: success, the d20, the modifier and the DR."""
        char = changes[eid]
        modifier = sheet.ability(char, ability, changes.clock)
        dr = self._dr(char, ability, dr, changes.clock, rows)
        name = self.pack.abilities[ability].name
        (d20,) = dice.roll(1, 20, label=f"{changes.name(eid)} {name} test")
        return d20 + modifier >= dr, d20, modifier, dr

    def _test(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        ability = action.params.get("ability")
        if ability not in ABILITIES:
            raise IntentError(f"unknown ability {ability!r}")
        word, dr = self._difficulty(action.params)
        rows: list[list[str]] = [["Difficulty", f"{word} (DR {dr})"]]
        reason = action.params.get("reason")
        if isinstance(reason, str) and reason.strip():
            rows.append(["Why", reason.strip()])
        ok, d20, modifier, dr = self._roll(changes, action.actor, ability, dr, dice, rows)
        name = self.pack.abilities[ability].name
        who = changes.name(action.actor)
        return Resolution(
            success=ok,
            summary=f"{who} {'passes' if ok else 'fails'} a {name} test ({word})",
            details={
                "test": {"ability": name, "d20": d20, "modifier": modifier, "dr": dr},
                "slip": rows,
            },
        )

    def _first_fight(self, changes: Changes, foe: Foe, dice: Dice) -> None:
        """Give a character with no HP its fight numbers from its danger word (D-033)."""
        char = changes[foe.id]
        if sheet.hp(char) is not None:
            return
        word = foe.danger if foe.danger in DANGER_WORDS else "normal"
        danger = self.pack.danger[word]
        hp = max(1, sheet.roll(dice, danger.hp, f"{changes.name(foe.id)} HP"))
        changes.set(foe.id, "hp", hp)
        changes.set(foe.id, "max_hp", hp)
        changes.set(foe.id, "morale", danger.morale)
        changes.set(foe.id, "armor", danger.armor)
        changes.set(foe.id, "damage", str(danger.damage))
        changes.set(foe.id, "danger", word)

    def _armor_roll(self, changes: Changes, eid: str, dice: Dice) -> int:
        tier = changes[eid].get("armor", 0)
        sides = ARMOR_DIE.get(tier if type(tier) is int else 0, 0)
        if not sides:
            return 0
        (soak,) = dice.roll(1, sides, label=f"{changes.name(eid)} armor")
        return soak

    def _damage_roll(self, changes: Changes, eid: str, dice: Dice) -> int:
        spec = changes[eid].get("damage")
        try:
            dmg = roll_of(spec, "damage") if spec else self.pack.unarmed
        except ValueError:
            dmg = self.pack.unarmed
        return max(0, sheet.roll(dice, dmg, f"{changes.name(eid)} damage"))

    def _pcs(self, state: JSON, actor: str) -> list[str]:
        return list(state.get("party") or []) or [actor]

    def _attack(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        target = action.params.get("target")
        if not isinstance(target, str):
            raise IntentError("attack target must be an ID")
        if target not in changes:
            raise UnknownTargetError(target)
        if changes[target].get("kind") in NOT_FIGHTERS or target == action.actor:
            raise IntentError("that can't be attacked")
        danger = next((f.danger for f in action.foes if f.id == target), None)
        self._first_fight(changes, Foe(target, danger), dice)
        ranged = action.params.get("ranged") is True
        ability = "presence" if ranged else "strength"
        rows: list[list[str]] = [["Attack", "ranged" if ranged else "close"]]
        dr = changes[target].get("dr_to_hit")
        dr = dr if type(dr) is int else self.pack.normal_dr
        ok, d20, modifier, dr = self._roll(changes, action.actor, ability, dr, dice, rows)
        damage = soak = 0
        if ok:
            damage = self._damage_roll(changes, action.actor, dice)
            soak = self._armor_roll(changes, target, dice)
            damage = max(0, damage - soak)
            pc = target in self._pcs(state, action.actor)
            sheet.take_damage(changes, target, damage, dice, self.pack, pc=pc)
        who, whom = changes.name(action.actor), changes.name(target)
        return Resolution(
            success=ok,
            summary=f"{who} attacks {whom}: " + (f"hit for {damage}" if ok else "miss"),
            deltas=changes.deltas,
            details={
                "test": {
                    "ability": self.pack.abilities[ability].name,
                    "d20": d20,
                    "modifier": modifier,
                    "dr": dr,
                },
                "soak": soak,
                "slip": rows,
                "notes": changes.notes,
                "attack": {"name": who, "target": whom, "hit": ok, "damage": damage},
            },
        )

    def _rest(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        length = action.params.get("length")
        if length not in REST_KINDS:
            raise IntentError(f"unknown rest {length!r}")
        if state.get("fight"):
            return Resolution(False, f"{changes.name(action.actor)} can't rest mid-fight")
        rest = self.pack.rest
        resters = [
            pc
            for pc in self._pcs(state, action.actor)
            if pc in changes and not sheet.is_dead(changes[pc])
        ]
        lines = []
        if length == "short":
            changes.tick(rest.short_minutes * sheet.MINUTE)
            for pc in resters:
                gained = sheet.heal(changes, pc, sheet.roll(dice, rest.short_heal, "short rest"))
                lines.append(f"{changes.name(pc)} heals {gained}")
        else:
            changes.tick(rest.long_hours * sheet.HOUR)
            for pc in resters:
                lines.append(self._night(changes, pc, dice))
        return Resolution(
            True,
            f"A {length} rest: " + "; ".join(lines),
            deltas=changes.deltas,
            details={"rest": length, "notes": changes.notes},
        )

    def _night(self, changes: Changes, pc: str, dice: Dice) -> str:
        """A long rest for one character: food, sickness, healing and luck."""
        rest = self.pack.rest
        char = changes[pc]
        name = changes.name(pc)
        held = char.get("items") if isinstance(char.get("items"), dict) else {}
        food = next((f for f in rest.food if type(held.get(f)) is int and held[f] > 0), None)
        unfed = char.get("unfed_days", 0)
        unfed = unfed if type(unfed) is int else 0
        sick = [c for c in char.get("conditions") or () if c in rest.sick]
        if food is not None:
            self._use_item(changes, pc, food)
            if unfed:
                changes.set(pc, "unfed_days", 0)
            unfed = 0
        else:
            unfed += 1
            changes.set(pc, "unfed_days", unfed)
        if sick:
            loss = sheet.roll(dice, rest.sick_loss, f"{name} sickness")
            sheet.take_damage(changes, pc, loss, dice, self.pack, pc=True)
            line = f"{name} is {', '.join(sick)} and loses {loss} HP"
        elif food is None:
            line = f"{name} has nothing to eat and heals nothing"
            if unfed > rest.starving_after:
                loss = sheet.roll(dice, rest.starving_loss, f"{name} starving")
                sheet.take_damage(changes, pc, loss, dice, self.pack, pc=True)
                line = f"{name} is starving and loses {loss} HP"
        else:
            gained = sheet.heal(changes, pc, sheet.roll(dice, rest.long_heal, f"{name} rest"))
            line = f"{name} eats and heals {gained}"
        if changes[pc].get("luck") == 0 and not sheet.is_dead(changes[pc]):
            die = changes[pc].get("luck_die")
            if type(die) is int and die > 0:
                (luck,) = dice.roll(1, die, label=f"{name} luck")
                changes.set(pc, "luck", luck)
                line += f", and regains {luck} luck"
        return line

    def _use_item(self, changes: Changes, eid: str, item: str) -> None:
        held = dict(changes[eid].get("items") or {})
        count = held.get(item, 0)
        if type(count) is not int or count <= 0:
            return
        if count == 1:
            del held[item]
            changes[eid]["items"] = held
            changes.deltas.append(StateDelta("remove", eid, f"items.{item}"))
        else:
            changes.set(eid, f"items.{item}", count - 1)
            changes[eid]["items"] = {**held, item: count - 1}

    def _treat(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        target = action.params.get("target")
        if not isinstance(target, str):
            raise IntentError("treat target must be an ID")
        if target not in changes:
            raise UnknownTargetError(target)
        treatment = self.pack.treatment
        actor = changes[action.actor]
        held = actor.get("items") if isinstance(actor.get("items"), dict) else {}
        kit = next((k for k in treatment.items if type(held.get(k)) is int and held[k] > 0), None)
        who, whom = changes.name(action.actor), changes.name(target)
        if kit is None:
            return Resolution(False, f"{who} has nothing to treat wounds with")
        if sheet.is_dead(changes[target]):
            return Resolution(False, f"{whom} is beyond help")
        uses = actor.get("treatment_uses")
        if type(uses) is not int or uses <= 0:
            presence = sheet.ability(actor, "presence", changes.clock)
            uses = max(1, treatment.uses + presence)
        uses -= 1
        if uses:
            changes.set(action.actor, "treatment_uses", uses)
        else:
            changes.set(action.actor, "treatment_uses", 0)
            self._use_item(changes, action.actor, kit)
        if changes[target].get("bleeding"):
            changes.set(target, "bleeding", None)
        cured = [c for c in changes[target].get("conditions") or () if c in treatment.cures]
        if cured:
            left = [c for c in changes[target]["conditions"] if c not in cured]
            changes.set(target, "conditions", left)
        gained = sheet.heal(changes, target, sheet.roll(dice, treatment.heal, "treatment"))
        cures = f", ends {', '.join(cured)}" if cured else ""
        return Resolution(
            True,
            f"{who} treats {whom} with {kit}: heals {gained}{cures}",
            deltas=changes.deltas,
        )

    def _reaction(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        target = action.params.get("target")
        if not isinstance(target, str):
            raise IntentError("reaction target must be an ID")
        if target not in changes:
            raise UnknownTargetError(target)
        rolls = dice.roll(2, 6, label=f"{changes.name(target)} reaction")
        reaction = self.pack.reaction_for(sum(rolls))
        changes.set(target, "reaction", reaction.text)
        return Resolution(
            True,
            f"{changes.name(target)} reacts: {reaction.text}",
            deltas=changes.deltas,
            details={"reaction": {"roll": sum(rolls), "text": reaction.text}},
        )

    # --- fights -----------------------------------------------------------------------

    def resolve_attacks(
        self,
        action: Action,
        resolution: Resolution | None,
        state: JSON,
        dice: Dice,
        phase: str = "after",
    ) -> Resolution:
        changes = Changes(state)
        fight = state.get("fight")
        base = resolution or Resolution(success=True, summary="")
        foes = [f for f in action.foes if f.id in changes]
        for foe in foes:
            self._first_fight(changes, foe, dice)
        started = not fight and bool(foes)
        if started:
            (side,) = dice.roll(1, 6, label="initiative")
            fight = {"first": "foes" if side <= 3 else "pcs", "round": 1, "foes": []}
            changes.deltas.append(StateDelta("set", "@fight", "", fight))
            for foe in foes:  # morale and fleeing last one fight, so a new fight starts afresh
                for flag in ("morale_tested", "fled", "surrendered"):
                    if changes[foe.id].get(flag) is True:
                        changes.set(foe.id, flag, False)
            changes.notes.append(
                "The foes act first." if fight["first"] == "foes" else "The party acts first."
            )
        attacks: list[JSON] = []
        details: JSON = {**base.details}
        if fight and foes:
            # A fight first seen after the action (no "before" call) lets the foes act now.
            foes_act = (phase == "before") == (fight["first"] == "foes") or (
                started and phase == "after"
            )
            if phase == "after":
                self._morale(changes, _roster(fight, foes, changes), dice)
            if foes_act:
                attacks = self._foes_attack(changes, action, state, foes, dice)
        if phase == "after" and fight:
            standing = [f for f in foes if self._standing(changes, f.id)]
            if not standing:
                changes.deltas.append(StateDelta("set", "@fight", "", None))
                changes.notes.append("The fight is over.")
            else:
                changes.tick(1)
                round_ = fight.get("round", 1) + 1
                roster = [f.id for f in _roster(fight, foes, changes)]
                changes.deltas.append(
                    StateDelta("set", "@fight", "", {**fight, "round": round_, "foes": roster})
                )
        if attacks or foes:
            details["defender"] = changes.name(action.actor)
            details["attacks"] = [*details.get("attacks", []), *attacks]
        notes = [*base.details.get("notes", []), *changes.notes]
        if notes:
            details["notes"] = notes
        return Resolution(base.success, base.summary, [*base.deltas, *changes.deltas], details)

    def _standing(self, changes: Changes, eid: str) -> bool:
        char = changes[eid]
        return (
            sheet.can_fight(char, changes.clock)
            and char.get("fled") is not True
            and char.get("surrendered") is not True
        )

    def _morale(self, changes: Changes, foes: list[Foe], dice: Dice) -> None:
        """Foes test morale when half their group is down, their leader falls, or a lone foe
        is down to a third of its HP. A foe tests once a fight. ``foes`` is everyone who has
        fought the party in this fight, so earlier casualties still count."""
        down = [f for f in foes if not sheet.can_fight(changes[f.id], changes.clock)]
        standing = [f for f in foes if self._standing(changes, f.id)]
        leader_down = any(changes[f.id].get("leader") is True for f in down)
        group = len(foes) > 1 and (len(down) * 2 >= len(foes) or leader_down)
        for foe in standing:
            char = changes[foe.id]
            morale = char.get("morale")
            if type(morale) is not int or char.get("morale_tested") is True:
                continue
            current, most = sheet.hp(char) or 0, sheet.max_hp(char) or 1
            lone = len(standing) == 1 and current * 3 <= most
            if not (group or lone):
                continue
            changes.set(foe.id, "morale_tested", True)
            total = sum(dice.roll(2, 6, label=f"{changes.name(foe.id)} morale"))
            if total <= morale:
                continue
            (way,) = dice.roll(1, 6, label=f"{changes.name(foe.id)} breaks")
            fled = way <= self.pack.flee_up_to
            changes.set(foe.id, "fled" if fled else "surrendered", True)
            word = "flees" if fled else "surrenders"
            changes.notes.append(f"{changes.name(foe.id)} loses heart and {word}.")

    def _foes_attack(
        self, changes: Changes, action: Action, state: JSON, foes: list[Foe], dice: Dice
    ) -> list[JSON]:
        """Each standing foe attacks the actor once; the actor rolls to defend."""
        defender = action.actor
        rows: list[JSON] = []
        for foe in foes:
            if not self._standing(changes, foe.id) or not sheet.awake(
                changes[defender], changes.clock
            ):
                continue
            slip: list[list[str]] = []
            dr = changes[foe.id].get("dr_to_defend")
            dr = dr if type(dr) is int else self.pack.normal_dr
            ok, d20, modifier, dr = self._roll(changes, defender, "agility", dr, dice, slip)
            damage = soak = 0
            if not ok:
                damage = self._damage_roll(changes, foe.id, dice)
                soak = self._armor_roll(changes, defender, dice)
                damage = max(0, damage - soak)
                sheet.take_damage(changes, defender, damage, dice, self.pack, pc=True)
            rows.append(
                {
                    "attacker": foe.id,
                    "name": changes.name(foe.id),
                    "hit": not ok,
                    "damage": damage,
                    "defence": {"d20": d20, "modifier": modifier, "dr": dr},
                    "soak": soak,
                }
            )
        return rows

    def choices(self, action: Action, resolution: Resolution, state: JSON) -> list[Choice]:
        return []

    def choose(
        self, action: Action, resolution: Resolution, pick: Pick, state: JSON, dice: Dice
    ) -> Resolution:
        raise IntentError(f"no choice {pick.choice!r} is offered")

    def defence_choices(
        self,
        action: Action,
        resolution: Resolution,
        state: JSON,
        dice: Dice,
        phase: str = "after",
    ) -> list[Choice]:
        return []

    def foe_target(
        self,
        action: Action,
        resolution: Resolution,
        state: JSON,
        dice: Dice,
        phase: str = "after",
    ) -> FoeTurn | None:
        return None  # foes attack the acting character

    def panel(self, actor: str, state: JSON) -> Panel | None:
        return None

    def turn_of(self, state: JSON) -> str | None:
        return None

    def press(self, actor: str, button: str, option: str | None, state: JSON) -> Action:
        raise IntentError(f"no button {button!r}")

    def cannot_act(self, action: Action, state: JSON) -> str | None:
        return self._cannot_act(action.actor, Changes(state))

    @staticmethod
    def _cannot_act(eid: str, changes: Changes) -> str | None:
        if eid not in changes or not isinstance(changes[eid], dict):
            return None
        char = changes[eid]
        name = char.get("name") or eid
        if sheet.is_dead(char):
            return f"{name} is dead."
        if sheet.is_out(char, changes.clock):
            return f"{name} is out cold."
        return None

    def upkeep(self, state: JSON, dice: Dice) -> Resolution | None:
        """Those bleeding out die when their time runs out."""
        changes = Changes(state)
        _bleed_out(changes)
        if not changes.deltas:
            return None
        return Resolution(True, " ".join(changes.notes), changes.deltas, {"notes": changes.notes})

    def campaign_over(self, state: JSON, pcs: list[str]) -> bool:
        entities = state["entities"]
        return bool(pcs) and all(sheet.is_dead(entities.get(pc) or {}) for pc in pcs)

    def validate_delta(self, delta: StateDelta, state: JSON) -> bool:
        head = delta.path.split(".")[0]
        if delta.op == "create" and head in CODE_ONLY:
            return False
        if delta.op == "create" and not delta.path and isinstance(delta.value, dict):
            if any(key in CODE_ONLY for key in delta.value):
                return False  # a new entity can't bring its own fight numbers
        value = delta.value
        low, high = self.pack.ability_range
        if delta.path in ABILITIES:
            return type(value) is int and low <= value <= high
        if delta.path in ("hp", "luck", "unfed_days", "out_until", "treatment_uses"):
            return type(value) is int and value >= 0
        if delta.path in ("max_hp", "luck_die"):
            return type(value) is int and value >= 1
        if delta.path in ("dr_to_hit", "dr_to_defend"):
            return type(value) is int and 2 <= value <= 20
        if delta.path == "armor":
            return type(value) is int and value in ARMOR_DIE
        if delta.path in ("dead", "fled", "surrendered", "morale_tested", "leader"):
            return type(value) is bool
        return True

    # --- the player's view and the narrator's facts -----------------------------------

    def narration_brief(self, resolution: Resolution) -> str:
        lines = [resolution.summary + "."] if resolution.summary else []
        details = resolution.details
        for attack in resolution.foe_attacks:
            outcome = f"hits for {attack.damage}" if attack.hit else "is fended off"
            lines.append(f"{attack.attacker} attacks {attack.target} and {outcome}.")
        lines += [n for n in details.get("notes", []) if isinstance(n, str)]
        return " ".join(lines)

    def roll_cards(self, resolution: Resolution) -> list[RollCard]:
        details = resolution.details
        cards: list[RollCard] = []
        test = details.get("test")
        own = resolution.player_attack
        if isinstance(test, dict):
            title = f"{own.attacker} → {own.target}" if own else f"{test.get('ability')} test"
            outcome = (
                ("Hit" if own.hit else "Miss")
                if own
                else ("Success" if resolution.success else "Failure")
            )
            card = _test_card(title, outcome, resolution.success, test)
            if own and own.hit:
                card = RollCard(
                    card.title,
                    card.outcome,
                    card.good,
                    card.subtitle,
                    (),
                    (*card.parts, CardPart("Damage", str(own.damage))),
                    card.versus,
                )
            cards.append(card)
        rows = details.get("attacks") or []
        for attack, row in zip(resolution.foe_attacks, rows, strict=False):
            defence = row.get("defence") if isinstance(row, dict) else None
            if isinstance(defence, dict):
                cards.append(_defence_card(attack, defence))
            else:
                cards.append(RollCard(f"{attack.attacker} → {attack.target}", "Attack"))
        return cards


def _test_card(title: str, outcome: str, good: bool, test: JSON) -> RollCard:
    d20, modifier, dr = test.get("d20"), test.get("modifier"), test.get("dr")
    if not all(type(v) is int for v in (d20, modifier, dr)):
        return RollCard(title, outcome, good)
    total = d20 + modifier
    part = CardPart(
        "Roll", str(total), (("d20", str(d20)), (str(test.get("ability", "")), f"{modifier:+d}"))
    )
    versus = CardVersus(str(total), f"DR {dr}", f"by {abs(total - dr)}", good)
    return RollCard(title, outcome, good, "Test", (), (part,), versus)


def _defence_card(attack: AttackRecord, defence: JSON) -> RollCard:
    card = _test_card(
        f"{attack.attacker} → {attack.target}",
        "Hit" if attack.hit else "Defended",
        not attack.hit,
        {**defence, "ability": "Defence"},
    )
    if not attack.hit:
        return card
    return RollCard(
        card.title,
        card.outcome,
        card.good,
        "Defence",
        (),
        (*card.parts, CardPart("Damage", str(attack.damage))),
        card.versus,
    )


def with_rules_pack(folder: Path) -> D20DR:
    """The ruleset with the rules pack in ``folder`` (see :mod:`aigm.registry`)."""
    return D20DR(load_rules_pack(folder))


def _roster(fight: JSON, foes: list[Foe], changes: Changes) -> list[Foe]:
    """Everyone who has fought the party this fight: the fight's list, then this turn's."""
    seen = [eid for eid in fight.get("foes") or () if isinstance(eid, str) and eid in changes]
    return [*(Foe(eid) for eid in seen), *(f for f in foes if f.id not in seen)]


def _bleed_out(changes: Changes) -> None:
    """Those whose bleeding time has run out die, before anything else happens."""
    for eid in changes.ids():
        char = changes[eid]
        bleeding = char.get("bleeding") if isinstance(char, dict) else None
        if (
            isinstance(bleeding, dict)
            and type(bleeding.get("dies_at")) is int
            and changes.clock >= bleeding["dies_at"]
            and not sheet.is_dead(char)
        ):
            changes.set(eid, "dead", True)
            changes.set(eid, "bleeding", None)
            changes.notes.append(f"{changes.name(eid)} bleeds to death.")
