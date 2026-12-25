"""Sea fights on a hex board (D-123, D-124, issue #484).

Each player message is the party ship's whole turn, one ``ship_turn`` action: the captain's
``moves`` (``ahead``, ``port``, ``starboard``) and the crew's ``orders``. Ramming a ship
alongside is the turn's only order; boarding one ends the sea fight and lashes the two
ships together (``boarded`` in each ship block): the crews fight on as people, and the ship
takes no turn until a ``cast_off`` turn, outside any fight, frees it.

With the pack's wind rules on, the fight keeps the wind's hex side (``wind``, the side it
blows from) and the weather from the changing-winds table; each ship's point of sail, taken
at the start of its turn, sets its speed. The first turn that
names an enemy ship starts the fight; the enemy ships move and fire by code in the same
resolution. The fight keeps the board and each ship's hex and facing; the ships' numbers
stay in their ``ship`` blocks.

The pack's ``[sea]`` table is read by :mod:`aigm.rulesets.d20_dr.sea`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from itertools import product
from typing import TYPE_CHECKING

from aigm.core import hexes
from aigm.core.hexes import Hex, HexBoard
from aigm.dice import Dice
from aigm.ruleset import JSON, IntentError
from aigm.rulesets.d20_dr import fight, guns, sheet, ships, voyage, waters, yard
from aigm.rulesets.d20_dr.rolls import Roll, roll_of
from aigm.rulesets.d20_dr.sea import Sea
from aigm.rulesets.d20_dr.sheet import Changes
from aigm.rulesets.d20_dr.ships import ShipType
from aigm.rulesets.d20_dr.waters import Lie

if TYPE_CHECKING:
    from aigm.rulesets.d20_dr.pack import RulesPack

MOVES = ("ahead", "port", "starboard")
FIRE = ("broadsides", "small_arms")
GUNS = {"broadsides": "Broadside", "small_arms": "Small arms"}
ORDERS = (
    *FIRE,
    "full_sail",
    "come_about",
    "repair",
    "drop_anchor",
    "weigh_anchor",
    "ram",
    "board",
    "something_else",
    "turn_wind",
    "cast_off",
)
ORDER_ABILITY = {
    "broadsides": ("skill", "presence"),
    "small_arms": ("skill", "presence"),
    "full_sail": ("agility", "agility"),
    "come_about": ("agility", "strength"),
    "repair": ("skill", "presence"),
}
"""Each tested order: the ship's number and the PC ability added to it."""
BEAM = (45.0, 135.0)
"""Broadsides fire within 45 degrees of straight off either side."""
LEAST_ORDERS = 2


def _harm(damage: int) -> str:
    return f" · {damage} damage" if damage else " · no damage"


# --- the board -------------------------------------------------------------------------


def make_board(sea: Sea, environment: str | None, dice: Dice) -> HexBoard:
    """Open water with the environment's blocked hexes away from the starting rows."""
    blocked = dict(sea.environments).get(environment or "open", 0)
    grid = [["."] * sea.width for _ in range(sea.height)]
    middle = sea.height // 2
    free = [
        (x, y)
        for y in range(sea.height)
        for x in range(2, sea.width - 2)
        if abs(y - middle) > 1  # the ships' lanes stay clear
    ]
    for _ in range(min(blocked, len(free))):
        (pick,) = dice.roll(1, len(free), label="sea board")
        x, y = free.pop(pick - 1)
        grid[y][x] = "#"
    return hexes.parse_hex_board(["".join(r) for r in grid])


def _place(sea: Sea, party: str, foes: list[str]) -> dict[str, JSON]:
    """The party's ship on the left facing south-east, the foes to the right facing back."""
    middle = sea.height // 2
    left = max(1, (sea.width - sea.start) // 2)
    right = min(sea.width - 2, left + sea.start)
    out = {party: {"at": hexes.hex_name((left, middle)), "facing": 2}}
    for i, sid in enumerate(foes):
        row = middle + (i + 1) // 2 * (1 if i % 2 else -1) * 2
        out[sid] = {"at": hexes.hex_name((right, max(0, min(sea.height - 1, row)))), "facing": 4}
    return out


def hex_of(spot: JSON) -> Hex:
    found = hexes.parse_hex(str(spot.get("at", "")))
    return found if found is not None else (0, 0)


def in_arc(at: Hex, facing: int, target: Hex) -> bool:
    """Whether ``target`` is off either side of a ship at ``at`` facing ``facing``."""
    off = (hexes.bearing(at, target) - facing * 60) % 360
    low, high = BEAM
    return low <= off <= high or 360 - high <= off <= 360 - low


# --- the fight ---------------------------------------------------------------------------


@dataclass
class Sail:
    """A sea fight being resolved: the fight dict, the ships' blocks and the changes."""

    pack: RulesPack
    sea: Sea
    changes: Changes
    fight: JSON
    dice: Dice
    told: list[tuple[str, str]] = field(default_factory=list)
    """The round's result for the player: a row for each volley and each thing that befell a
    ship, in order (D-295)."""

    @property
    def types(self) -> Mapping[str, ships.ShipType]:
        return self.pack.ships

    def block(self, sid: str) -> JSON:
        found = ships.block(self.changes[sid], self.types)
        if found is None:
            raise IntentError(f"{sid} is not a ship")
        return found

    def set_block(self, sid: str, **values: object) -> None:
        held = dict(self.changes[sid].get("ship") or {})
        self.changes.set(sid, "ship", {**held, **values})

    def spot(self, sid: str) -> JSON:
        return self.fight["ships"][sid]

    def afloat(self, sid: str) -> bool:
        spot = self.fight["ships"].get(sid) or {}
        if spot.get("sunk") or spot.get("gone"):
            return False
        held = self.changes[sid].get("ship") if sid in self.changes else None
        return not (isinstance(held, dict) and held.get("sunk") is True)

    def derelict(self, sid: str) -> bool:
        return self.block(sid)["hp"] <= 0

    def range(self) -> int:
        weather = self.fight.get("weather") or {}
        return int(weather["range"]) if weather.get("effect") == "fog" else self.sea.range

    def skill(self, sid: str) -> int:
        """The crew's skill now: stores, hull and crew count can lower it."""
        return voyage.skill_now(self.sea, self.block(sid), self.changes.clock)[0]

    def traits(self, sid: str) -> frozenset[str]:
        return self.types[self.block(sid)["type"]].traits

    def point(self, sid: str) -> str | None:
        """The ship's point of sail, or ``None`` when the wind doesn't move it."""
        if not self.sea.wind or "wind" not in self.fight:
            return None
        kind = self.types[self.block(sid)["type"]]
        if kind.wind == "none" or {"winds_of_hell", "monster"} & kind.traits:
            return None
        off = (int(self.fight["wind"]) - int(self.spot(sid).get("facing", 0))) % 6
        return "in irons" if off == 0 else "close to the wind" if off in (1, 5) else "with the wind"

    def speed_now(self, sid: str) -> tuple[int, int]:
        """The hexes and turns a ship has at the start of its turn, wind and weather counted."""
        block = self.block(sid)
        kind, point = self.types[block["type"]], self.point(sid)
        clock = self.changes.clock
        speed = block["speed"] + yard.fouled(self.sea.repair, block, clock)
        speed = max(0, speed + yard.boon(block, "speed", clock))
        if point is None:
            return speed, 2
        weather = self.fight.get("weather") or {}
        if weather.get("effect") == "becalmed" or point == "in irons":
            speed = 0
        else:
            speed = max(0, speed + int(weather.get("speed") or 0))
            if point == "close to the wind" and kind.wind != "close" and speed:
                speed = max(1, speed // 2)
        speed = max(speed, min(kind.oars, block["speed"]))
        return speed, (2 if speed else 1)

    def board(self) -> HexBoard:
        return HexBoard.from_json(self.fight["board"])

    def taken(self, but: str) -> set[Hex]:
        return {
            hex_of(s) for sid, s in self.fight["ships"].items() if sid != but and self.afloat(sid)
        }

    # --- tests and damage ---

    def numbers(
        self, sid: str, order: str, by: str | None, target: str | None = None
    ) -> tuple[int, int]:
        """What the ship adds to its d20 for ``order``, and the DR."""
        number, ability = ORDER_ABILITY[order]
        block = self.block(sid)
        bonus = self.skill(sid) if number == "skill" else block[number]
        if by is not None and by in self.changes:
            bonus += sheet.ability(self.changes[by], ability, self.changes.clock)
        dr = self.sea.dr + sum(s.dr_for(order) for s in self.sea.aboard(block))
        if order in FIRE:  # songs: steadier gunners, and a ship that is hard to hit
            dr += yard.boon(block, "attack_dr", self.changes.clock)
            dr += int((self.fight.get("guarded") or {}).get(target, 0)) if target else 0
        return bonus, dr

    def tell(self, sid: str, what: str, how: str, target: str | None = None) -> None:
        """A row of the round's result: ours by what it is, an enemy's by its name too."""
        name = self.changes.name(sid)
        if sid != self.fight["party_ship"]:
            what = f"{name}'s {what[0].lower()}{what[1:]}"
        elif target is not None and len(self.fight["foes"]) > 1:
            what += f" on {self.changes.name(target)}"
        self.told.append((what, how))

    def test(
        self, sid: str, order: str, by: str | None, rows: list[str], target: str | None = None
    ) -> int | None:
        """The ship's d20 test for ``order``; the natural roll, or ``None`` when it failed."""
        block = self.block(sid)
        crew = self.sea.aboard(block)
        bonus, dr = self.numbers(sid, order, by, target)
        label = f"{self.changes.name(sid)} {order.replace('_', ' ')}"
        for again in (False, True):
            (d20,) = self.dice.roll(1, 20, label=label + (" reroll" if again else ""))
            total = d20 + bonus
            ok = d20 == 20 or (d20 != 1 and total >= dr)
            rows.append(f"{order.replace('_', ' ')}: d20 {d20} + {bonus} = {total} vs DR {dr}")
            used = self.fight.setdefault("rerolls", {}).get(sid, 0)
            if ok or again or used >= sum(s.rerolls for s in crew):
                break
            self.fight["rerolls"][sid] = used + 1
            rows.append("A specialist has it done again.")
        luck = block.get("luck", 0)
        if not ok and d20 != 1 and luck and total >= dr - fight.LUCK_DR:
            self.set_block(sid, luck=luck - 1)
            rows.append("The ship's luck carries it (one luck spent).")
            ok = True
        return d20 if ok else (1 if d20 == 1 else None)

    def fire(self, sid: str, order: str, target: str, by: str | None) -> None:
        notes = self.changes.notes
        name, aim = self.changes.name(sid), self.changes.name(target)
        block = self.block(sid)
        rows: list[str] = []
        d20 = self.test(sid, order, by, rows, target)
        notes.extend(rows)
        if d20 == 1:
            self.set_block(sid, misfired=sorted({*block["misfired"], order}))
            notes.append(f"{name}'s {order.replace('_', ' ')} misfire and must be repaired.")
            self.tell(sid, GUNS[order], "misfire", target)
            return
        if d20 is None:
            notes.append(f"{name}'s {order.replace('_', ' ')} miss {aim}.")
            self.tell(sid, GUNS[order], "miss", target)
            return
        damage = sheet.roll(self.dice, roll_of(block[order], order), f"{name} {order}")
        full, manned = self.cannons(sid)
        whole = damage
        if order == guns.BROADSIDES and full:
            damage = guns.weaken(damage, self.types[block["type"]], self.sea.upgrades, block)
        if damage < whole:
            notes.append(f"{name} fires {manned} of {full} cannons, which does less damage.")
        target_block = self.block(target)
        if d20 == 20:
            damage *= 2
            self.set_block(target, armor=max(0, target_block["armor"] - 1))
            notes.append(f"A crit: double damage, and {aim}'s hull drops a tier.")
        sides = fight.ARMOR_DIE[target_block["armor"]]
        if sides:
            (soak,) = self.dice.roll(1, sides, label=f"{aim} hull")
            damage = max(0, damage - soak)
        self.tell(sid, GUNS[order], ("crit" if d20 == 20 else "hit") + _harm(damage), target)
        self.hurt(target, damage, f"{name}'s {order.replace('_', ' ')}")
        if d20 == 20:
            self.falter(target, "a crit")

    def cannons(self, sid: str) -> tuple[int, int]:
        """A ship's full set of cannons, and how many of them can be fired now."""
        block = self.block(sid)
        ship = (self.types[block["type"]], self.sea.upgrades, block)
        return guns.most(*ship), guns.fired(*ship)

    def silent(self, sid: str, order: str) -> bool:
        """Whether a broadside has cannons to count and none that can be fired."""
        full, manned = self.cannons(sid)
        return order == guns.BROADSIDES and full > 0 and not manned

    def attacks(self, sid: str, order: str) -> int:
        block = self.block(sid)
        count = self.types[block["type"]].attacks_now(order, block["hp"], block["max_hp"])
        return count + yard.extra_attacks(self.sea.upgrades, block, order)

    def ram(self, sid: str, target: str) -> None:
        """Both ships roll their ram die, plus a point for each hex each moved last."""
        for one, other in ((sid, target), (target, sid)):
            block = self.block(one)
            name = self.changes.name(one)
            if "ram" not in block:
                self.changes.notes.append(f"{name} has no ram and deals no ram damage.")
                continue
            moved = int(self.spot(one).get("moved", 0))
            damage = sheet.roll(self.dice, roll_of(block["ram"], "ram"), f"{name} ram") + moved
            sides = fight.ARMOR_DIE[self.block(other)["armor"]]
            if sides:
                (soak,) = self.dice.roll(1, sides, label=f"{self.changes.name(other)} hull")
                damage = max(0, damage - soak)
            self.tell(one, "Ram", _harm(damage).removeprefix(" · "), other)
            self.hurt(other, damage, f"{name}'s ram")

    def hurt(self, sid: str, damage: int, source: str) -> None:
        if not self.afloat(sid):
            return  # what has sunk can't sink again
        notes, name = self.changes.notes, self.changes.name(sid)
        block = self.block(sid)
        if damage <= 0:
            notes.append(f"{source} do no harm to {name}.")
            return
        if block["hp"] > 0:
            left = max(0, block["hp"] - damage)
            if left == 0 and "undead_fortitude" in self.traits(sid):
                (d20,) = self.dice.roll(1, 20, label=f"{name} undead fortitude")
                if d20 == 20 or (d20 != 1 and d20 + self.skill(sid) >= self.sea.dr):
                    left = 1
                    notes.append(f"{name}'s dead timbers hold: it stays at 1 HP.")
            self.set_block(sid, hp=left)
            notes.append(f"{source} deal {damage} to {name} ({left} HP left).")
            if left == 0 and "monster" in self.traits(sid):
                self.spot(sid)["sunk"] = True
                self.set_block(sid, sunk=True)
                notes.append(f"{name} is slain and sinks beneath the waves.")
                self.told.append((name, "slain"))
            elif left == 0:
                notes.append(f"{name} is a derelict: no speed and no crew actions.")
                self.told.append((name, "a derelict"))
            elif left * 3 < block["max_hp"] <= block["hp"] * 3:
                self.falter(sid, "a hull below a third")
            return
        self.sinking(sid)

    def able(self, sid: str) -> bool:
        """An enemy ship that can still fight: afloat, no derelict, its colours flying."""
        return self.afloat(sid) and not self.derelict(sid) and not self.block(sid).get("broken")

    def nerve(self, sid: str) -> int:
        """What specialists and songs add to a crew's morale tests."""
        block = self.block(sid)
        bonus = sum(s.morale for s in self.sea.aboard(block))
        return bonus + yard.boon(block, "morale", self.changes.clock)

    def falter(self, sid: str, why: str) -> None:
        """An enemy crew tests its morale, once a fight for each reason (D-247); one that
        fails strikes its colours and takes no further turn."""
        tried = self.fight.setdefault("tried", {}).setdefault(sid, [])
        fearless = {"monster", "never_yields"} & self.traits(sid)
        if sid not in self.fight["foes"] or not self.able(sid) or fearless or why in tried:
            return
        tried.append(why)
        name, bonus = self.changes.name(sid), self.skill(sid) + self.nerve(sid)
        total = sum(self.dice.roll(2, 6, label=f"{name} morale")) + bonus
        ok = total >= self.sea.morale
        if not ok:
            self.set_block(sid, broken=True)
            self.told.append((name, "surrenders"))
        self.changes.notes.append(
            f"{name}'s crew tests its morale after {why}: {total} with {bonus:+d}, "
            f"{self.sea.morale} needed. "
            + ("They fight on." if ok else "They strike their colours and surrender the ship.")
        )

    def sinking(self, sid: str) -> None:
        if not self.sea.sinking:
            return
        (rolled,) = self.dice.roll(1, 8, label=f"{self.changes.name(sid)} sinking")
        row = next((r for r in self.sea.sinking if rolled <= r.up_to), self.sea.sinking[-1])
        name, notes = self.changes.name(sid), self.changes.notes
        notes.append(f"{name} takes more damage as a derelict: {row.text or row.effect}")
        aboard = self.aboard(sid)
        if row.effect == "sinks":
            rounds = sheet.roll(self.dice, row.rounds or Roll(0, 1, 0), f"{name} sinks in")
            self.sink(sid, rounds)
        elif row.effect == "blast":
            for pc in aboard:
                strike = self._agility(pc, row.dr)
                if not strike and row.damage is not None:
                    hurt = sheet.roll(self.dice, row.damage, f"{self.changes.name(pc)} blast")
                    self.pc_damage(pc, hurt, row.damage)
        elif row.effect == "big_blast":
            self.sink(sid, 0)
            for pc in aboard:
                if row.damage is not None:
                    hurt = sheet.roll(self.dice, row.damage, f"{self.changes.name(pc)} blast")
                    self.pc_damage(pc, hurt, row.damage)
        elif row.effect == "magazine":
            self.sink(sid, 0)
            for pc in aboard:
                self.changes.set(pc, "hp", 0)
                sheet.kill(self.changes, pc)
                notes.append(f"{self.changes.name(pc)} dies in the blast.")

    def _agility(self, pc: str, dr: int) -> bool:
        (d20,) = self.dice.roll(1, 20, label=f"{self.changes.name(pc)} agility")
        total = d20 + sheet.ability(self.changes[pc], "agility", self.changes.clock)
        return d20 == 20 or (d20 != 1 and total >= dr)

    def pc_damage(self, pc: str, amount: int, spec: Roll | None = None) -> None:
        sheet.take_damage(self.changes, pc, amount, self.dice, self.pack, pc=True, spec=spec)

    def aboard(self, sid: str) -> list[str]:
        return list(self.fight.get("aboard", {}).get(sid, ()))

    def sink(self, sid: str, rounds: int) -> None:
        name = self.changes.name(sid)
        if rounds <= 0:
            self.spot(sid)["sunk"] = True
            self.set_block(sid, hp=0, sunk=True)
            self.changes.notes.append(f"{name} sinks.")
            self.told.append((name, "sinks"))
        else:
            due = self.fight["round"] + rounds
            spot = self.spot(sid)
            spot["sinks_at"] = min(due, spot.get("sinks_at", due))
            self.changes.notes.append(f"{name} will sink in {rounds} round(s).")
            self.told.append((name, "is going down"))

    # --- moving ---

    def penned_in(self, sid: str) -> bool:
        """Whether no move takes the ship to another hex, as in a corner of the shore. It may
        then turn where it lies."""
        spot, board, taken = self.spot(sid), self.board(), self.taken(sid)
        at, facing = hex_of(spot), int(spot.get("facing", 0))
        speed, turns = self.speed_now(sid)
        moves = plans(min(speed, 1), turns)
        return all(walk(board, taken, at, facing, plan) is None for plan in moves)

    def move(
        self, sid: str, moves: list[str], extra_hexes: int, extra_turns: int, ramming: bool = False
    ) -> int:
        """Move a ship; returns the hexes it moved. Raises ``IntentError`` for a bad path."""
        spot = self.spot(sid)
        spot["moved"] = moved = self._move(sid, moves, extra_hexes, extra_turns, ramming)
        return moved

    def _move(
        self, sid: str, moves: list[str], extra_hexes: int, extra_turns: int, ramming: bool
    ) -> int:
        block, spot = self.block(sid), self.spot(sid)
        anchored = bool(spot.get("anchored"))
        if anchored or block["hp"] <= 0:
            if moves:
                why = "anchored" if anchored else "a derelict"
                raise IntentError(f"{self.changes.name(sid)} is {why} and can't move")
            return 0
        speed, turns_left = self.speed_now(sid)
        speed = speed + extra_hexes if speed else 0
        turns_left += extra_turns
        aheads = moves.count("ahead")
        if aheads < 1 and not ramming and speed and not self.penned_in(sid):
            raise IntentError("a ship must move at least one hex")
        if aheads > speed:
            self.changes.notes.append(f"{self.changes.name(sid)} makes only {speed} hex(es).")
        moves = _cut(moves, speed)
        board, taken = self.board(), self.taken(sid)
        at, facing, turned_here, moved = hex_of(spot), int(spot.get("facing", 0)), False, 0
        for step in moves:
            if step == "ahead":
                nxt = hexes.neighbour(at, facing)
                if not board.inside(nxt):
                    spot["gone"] = True
                    self.changes.notes.append(f"{self.changes.name(sid)} sails off and away.")
                    self.told.append((self.changes.name(sid), "gets clear"))
                    return moved + 1
                if not board.is_open(nxt) or nxt in taken:
                    by = f" by {tag}" if (tag := board.tag(nxt)) else ""
                    raise IntentError(f"{hexes.hex_name(nxt)} is blocked{by}")
                at, moved, turned_here = nxt, moved + 1, False
                continue
            if turned_here:
                raise IntentError("a ship turns only once in each hex")
            if turns_left <= 0:
                raise IntentError("no turns left this move")
            facing = hexes.turn(facing, 1 if step == "starboard" else -1)
            turns_left, turned_here = turns_left - 1, True
        spot["at"], spot["facing"] = hexes.hex_name(at), facing
        return moved


def _cut(moves: list[str], speed: int) -> list[str]:
    """The moves up to the ship's speed in hexes ahead."""
    out, aheads = [], 0
    for step in moves:
        if step == "ahead":
            if aheads >= speed:
                break
            aheads += 1
        out.append(step)
    return out


def plans(speed: int, most_turns: int = 2) -> list[list[str]]:
    """Every legal move for an enemy ship of this speed: up to ``most_turns`` turns, one per hex."""
    found: list[list[str]] = []
    for aheads in range(1 if speed else 0, speed + 1):
        for turns in product((None, "port", "starboard"), repeat=aheads + 1):
            steps: list[str] = []
            for i, t in enumerate(turns):
                if t:
                    steps.append(t)
                if i < aheads:
                    steps.append("ahead")
            if sum(1 for s in steps if s != "ahead") <= most_turns:
                found.append(steps)
    return found


def score(sail: Sail, sid: str, at: Hex, facing: int, foe: Hex) -> tuple[int, int]:
    block = sail.block(sid)
    distance = hexes.distance(at, foe)
    if "monster" in sail.traits(sid):
        return (0, distance)  # a beast closes in to ram
    ready = "broadsides" in block and "broadsides" not in block["misfired"]
    ready = ready and not sail.silent(sid, "broadsides")
    aimed = ready and distance <= sail.range() and in_arc(at, facing, foe)
    return (0 if aimed else 1, abs(distance - 2))


def enemy_turn(sail: Sail, sid: str, party: str) -> None:
    """An enemy ship's turn by code: the move that best brings its guns to bear, then fire."""
    if sail.fight.get("boarded") or not sail.afloat(sid) or not sail.afloat(party):
        return
    if not sail.able(sid):
        return
    spot, block = sail.spot(sid), sail.block(sid)
    foe = hex_of(sail.spot(party))
    board, taken = sail.board(), sail.taken(sid)
    best: tuple[tuple[int, int], list[str]] | None = None
    if not spot.get("anchored"):
        for plan in plans(*sail.speed_now(sid)):
            end = walk(board, taken, hex_of(spot), int(spot.get("facing", 0)), plan)
            if end is None:
                continue
            rated = score(sail, sid, *end, foe)
            if best is None or rated < best[0]:
                best = (rated, plan)
    if best is not None:
        sail.move(sid, best[1], 0, 0)
    elif not spot.get("anchored"):
        sail.move(sid, ["starboard"], 0, 0)  # penned in: it wears round where it lies
    else:
        spot["moved"] = 0
    if not sail.afloat(sid):
        return
    at, facing = hex_of(spot), int(spot.get("facing", 0))
    if "monster" in sail.traits(sid):
        if hexes.distance(at, foe) <= 1 and "ram" in block:
            sail.ram(sid, party)
        return
    in_range = hexes.distance(at, foe) <= sail.range()
    guns = [order for order in FIRE if order in block]
    if guns and set(guns) <= set(block["misfired"]):
        _repair(sail, sid, None)  # else neither ship could ever end the fight
        return
    for order in FIRE:
        if not sail.afloat(party):
            break
        if order not in block or order in block["misfired"] or not in_range:
            continue
        if sail.silent(sid, order):
            continue
        if order == "broadsides" and not in_arc(at, facing, foe):
            continue
        for _ in range(sail.attacks(sid, order)):
            if sail.afloat(party) and order not in sail.block(sid)["misfired"]:
                sail.fire(sid, order, party, None)
        block = sail.block(sid)


def walk(
    board: HexBoard, taken: set[Hex], at: Hex, facing: int, plan: list[str]
) -> tuple[Hex, int] | None:
    for step in plan:
        if step == "ahead":
            at = hexes.neighbour(at, facing)
            if not board.is_open(at) or at in taken:
                return None
        else:
            facing = hexes.turn(facing, 1 if step == "starboard" else -1)
    return at, facing


# --- a party turn ------------------------------------------------------------------------


def start(
    sea: Sea,
    party: str,
    foes: list[str],
    aboard: list[str],
    env: str | None,
    dice: Dice,
    chart: JSON | None = None,
    lie: Lie | None = None,
) -> JSON:
    """A new fight: on the ``chart`` round the ship and as the ships ``lie`` there (D-252), or
    without a chart in the ``env`` the GM named."""
    if chart is None:
        board, spots = make_board(sea, env, dice), _place(sea, party, foes)
    else:
        board = waters.cut_board(sea, chart, dice)
        board, spots = waters.place(sea, board, party, foes, lie or Lie(), dice)
    fight_now = {
        "sea": True,
        "round": 1,
        "board": board.to_json(),
        "ships": spots,
        "party_ship": party,
        "foes": list(foes),
        "aboard": {party: list(aboard)},
    }
    if sea.wind:
        (side,) = dice.roll(1, 6, label="wind")
        fight_now["wind"], fight_now["weather"] = side - 1, {"effect": "fair"}
    return fight_now


def _new_wind(sail: Sail) -> None:
    """Reroll the wind's side; in a storm, the same side again batters every ship."""
    before = sail.fight.get("wind")
    if int(sail.fight.get("wind_held_until", 0)) > sail.changes.clock:
        sail.changes.notes.append("The sung wind holds.")
        return
    (side,) = sail.dice.roll(1, 6, label="wind")
    sail.fight["wind"] = side - 1
    sail.changes.notes.append(f"The wind now blows from the {hexes.FACINGS[side - 1]}.")
    weather = sail.fight.get("weather") or {}
    if weather.get("effect") != "storm" or side - 1 != before or not weather.get("damage"):
        return
    for sid in sail.fight["ships"]:
        if sail.afloat(sid):
            roll = roll_of(weather["damage"], "storm")
            hurt = sheet.roll(sail.dice, roll, f"{sail.changes.name(sid)} storm")
            sail.hurt(sid, hurt, "The storm's waves")


def change_winds(sail: Sail) -> None:
    """Roll on the changing-winds table (when the story calls for it)."""
    total = sum(sail.dice.roll(2, 6, label="changing winds"))
    row = next((r for r in sail.sea.winds if total <= r.up_to), sail.sea.winds[-1])
    sail.changes.notes.append(f"Changing winds ({total}): {row.text or row.effect}")
    if row.effect == "shift":
        _new_wind(sail)
        return
    damage = str(row.damage) if row.damage is not None else None
    sail.fight["weather"] = {
        "effect": row.effect,
        "range": row.range,
        "speed": row.speed,
        "damage": damage,
    }
    if row.effect == "storm":
        _new_wind(sail)


def storm(sail: Sail) -> None:
    """In a storm the wind turns each round."""
    _new_wind(sail)


def initiative(sail: Sail, party: str) -> bool:
    """Whether the party's ship acts before every enemy ship this round."""
    mine = sail.dice.roll(1, 6, label="initiative")[0] + sail.block(party)["agility"]
    theirs = [
        sail.dice.roll(1, 6, label="initiative")[0] + sail.block(sid)["agility"]
        for sid in sail.fight["foes"]
        if sail.afloat(sid)
    ]
    return not theirs or mine >= max(theirs)


def check_turn(params: JSON, pcs: list[str], extra: int = 0) -> tuple[list[str], list[JSON]]:
    """The turn's moves and orders, checked before any die is rolled."""
    moves = params.get("moves") or []
    orders = params.get("orders") or []
    if not isinstance(moves, list) or not isinstance(orders, list):
        raise IntentError("moves and orders are lists")
    if any(m not in MOVES for m in moves):
        raise IntentError(f"moves are {', '.join(MOVES)}")
    names = []
    for o in orders:
        name = o.get("order") if isinstance(o, dict) else None
        if name not in ORDERS:
            raise IntentError(f"orders are {', '.join(ORDERS)}")
        names.append(name)
    again = len([n for n in names if n not in FIRE]) - len({n for n in names if n not in FIRE})
    if again > extra:
        raise IntentError("each order once a turn")
    if "ram" in names and len(set(names)) > 1:
        raise IntentError("a ship that rams takes no other crew action")
    most = max(LEAST_ORDERS, len(pcs) - 1) + extra
    if len(set(names)) + again > most:
        raise IntentError(f"at most {most} orders this turn")
    return moves, orders


def party_turn(sail: Sail, actor: str, params: JSON, pcs: list[str]) -> None:
    party = sail.fight["party_ship"]
    extra = extra_orders(sail.sea, sail.block(party))
    moves, orders = check_turn(params, pcs, extra)
    names = [o["order"] for o in orders]
    rest = [n for n in names if n not in FIRE]
    repeats = len(rest) - len(set(rest))
    budget = max(LEAST_ORDERS, len(pcs) - 1) + extra  # crew actions this round, in all
    # What the specialists' extra actions have left, after the other orders, to fire again.
    spare = [max(0, min(extra - repeats, budget - len(set(names)) - repeats))]
    if names and sail.derelict(party):
        raise IntentError("a derelict takes no crew actions")
    if sail.block(party).get("broken"):
        if names:
            sail.changes.notes.append("The crew has broken: it takes no orders.")
        orders, names = [], []
    elif sail.fight.get("terrified") and not _steady(sail, party):
        orders, names = [], []
    used: set[str] = set()

    def by(order: JSON) -> str | None:
        who = order.get("by")
        if who is None and actor not in used:
            who = actor  # one PC alone adds their ability to the first roll
        if who is not None and (who not in pcs or who in used):
            raise IntentError(f"{who} can't give that order")
        if who is not None:
            used.add(who)
        return who

    extra_hexes = extra_turns = 0
    spot = sail.spot(party)
    for order in orders:
        name = order["order"]
        if name in ("drop_anchor", "weigh_anchor"):
            spot["anchored"] = name == "drop_anchor"
            sail.changes.notes.append("Anchor dropped." if spot["anchored"] else "Anchor weighed.")
        elif name in ("full_sail", "come_about"):
            rows: list[str] = []
            ok = sail.test(party, name, by(order), rows) not in (None, 1)
            sail.changes.notes.extend(rows)
            if ok and name == "full_sail":
                extra_hexes += 1
            elif ok:
                extra_turns += 1
    sail.move(party, moves, extra_hexes, extra_turns, ramming=bool({"ram", "board"} & set(names)))
    if not sail.afloat(party):
        return  # sailed off the board: the rest of the orders go with her
    fired: set[str] = set()
    for order in orders:
        name = order["order"]
        if name in FIRE and name not in fired:
            fired.add(name)
            volley = [o for o in orders if o["order"] == name]
            _party_volley(sail, party, name, volley, [by(o) for o in volley], spare)
        elif name == "repair":
            _repair(sail, party, by(order))
        elif name == "something_else":
            _something_else(sail, order, by(order))
        elif name == "turn_wind":
            by(order)
            _turn_wind(sail, party, order)
        elif name == "ram":
            by(order)
            target = _alongside(sail, party, order.get("target"), "ram")
            if target is not None:
                sail.ram(party, target)
        elif name == "board":
            by(order)
            target = _alongside(sail, party, order.get("target"), "board")
            if target is not None:
                sail.falter(target, "being boarded")
                sail.fight["boarded"] = target
                sail.told.append(("Boarded", sail.changes.name(target)))
                lies = beside(sail.spot(party), sail.spot(target))
                lash(sail.changes, sail.types, party, target, lies)
                return


def lash(
    changes: Changes, types: Mapping[str, ShipType], party: str, target: str, lies: JSON
) -> None:
    """Lash the party's ship to the one it boards, until they cast off."""
    theirs = ships.block(changes[target], types) or {}
    changes.set(party, "ship", {**changes[party]["ship"], "boarded": target, "lies": lies})
    changes.set(target, "ship", {**changes[target]["ship"], "boarded": party})
    changes.notes.append(
        f"The crew boards {changes.name(target)}: "
        + (
            "its crew has surrendered, so there is no fight on deck."
            if theirs.get("broken")
            else "the fight goes on hand to hand, person against person. "
            f"{theirs['crew']} of her crew are aboard."
        )
    )


def beside(ours: JSON, theirs: JSON) -> JSON:
    """How a ship alongside lies: off the starboard side or port, and whether the bows point
    opposite ways. The map of the fight on deck is laid out by it (D-261)."""
    facing = int(ours.get("facing", 0))
    off = (hexes.bearing(hex_of(ours), hex_of(theirs)) - facing * 60) % 360
    turned = (int(theirs.get("facing", 0)) - facing) % 6
    return {"starboard": off < 180, "against": turned in (2, 3, 4)}


def _steady(sail: Sail, party: str) -> bool:
    """A morale test against a terrifying foe: 2d6 + crew skill, under 4 fails."""
    total = sum(sail.dice.roll(2, 6, label="morale")) + sail.skill(party) + sail.nerve(party)
    if total < sail.sea.morale:
        sail.changes.notes.append(f"Morale {total}: the crew is frozen with terror.")
        sail.told.append(("Your crew", "frozen with terror"))
        return False
    sail.fight.pop("terrified")
    sail.changes.notes.append(f"Morale {total}: the crew masters its fear.")
    return True


def _something_else(sail: Sail, order: JSON, by: str | None) -> None:
    what = order.get("what")
    if not isinstance(what, str) or not what.strip():
        raise IntentError("say what the crew does for 'something_else'")
    who = sail.changes.name(by) if by else "The crew"
    sail.changes.notes.append(f"{who}: {what.strip()} (the GM decides how it goes).")


def extra_orders(sea: Sea, block: JSON) -> int:
    """Crew actions a round beyond the usual, from the ship's specialists."""
    return sum(s.orders for s in sea.aboard(block))


def _turn_wind(sail: Sail, party: str, order: JSON) -> None:
    """A specialist turns the wind: its side, and how hard it blows (speed)."""
    allowed = sum(s.winds for s in sail.sea.aboard(sail.block(party)))
    used = sail.fight.setdefault("winds_turned", {}).get(party, 0)
    if "wind" not in sail.fight:
        raise IntentError("this sea fight is played without the wind rules")
    if used >= allowed:
        raise IntentError("no one aboard can turn the wind now")
    side, speed = order.get("side"), order.get("speed", 0)
    if side not in hexes.FACINGS or type(speed) is not int or not -1 <= speed <= 1:
        raise IntentError(f"side is one of {', '.join(hexes.FACINGS)}; speed is -1, 0 or 1")
    sail.fight["winds_turned"][party] = used + 1
    sail.fight["wind"] = hexes.FACINGS.index(side)
    sail.fight["weather"] = (
        {"effect": "speed", "range": 0, "speed": speed, "damage": None}
        if speed
        else {"effect": "fair"}
    )
    sail.changes.notes.append(f"The wind turns to blow from the {side}.")


def call_wind(sail: Sail, party: str, side: object) -> None:
    """A prayer turns the wind to ``side``, or with none asked for to right behind the ship."""
    if side not in hexes.FACINGS:
        side = hexes.FACINGS[(int(sail.spot(party).get("facing", 0)) + 3) % 6]
    sail.fight["wind"] = hexes.FACINGS.index(str(side))
    sail.changes.notes.append(f"The wind turns to blow from the {side}.")


def _alongside(sail: Sail, party: str, target: object, order: str) -> str | None:
    """The enemy ship touching the party's ship that ``order`` is aimed at. One that has
    struck its colours is boarded, not rammed."""
    foes = [f for f in sail.fight["foes"] if sail.afloat(f)]
    if order == "ram":
        foes = [f for f in foes if not sail.block(f).get("broken")]
    at = hex_of(sail.spot(party))
    touching = [f for f in foes if hexes.distance(at, hex_of(sail.spot(f))) <= 1]
    if target is None and len(touching) == 1:
        target = touching[0]
    if target in sail.fight["foes"] and target not in foes:
        sail.changes.notes.append(f"No {order}: the target is gone or has struck its colours.")
        return None
    if target not in touching:
        raise IntentError(f"to {order}, end the move touching an enemy ship and name it")
    assert isinstance(target, str)
    if order == "board" and "monster" in sail.traits(target):
        raise IntentError(f"{sail.changes.name(target)} is a beast, not a ship to board")
    return target


def _party_volley(
    sail: Sail,
    party: str,
    order: str,
    entries: list[JSON],
    bys: list[str | None],
    spare: list[int] | None = None,
) -> None:
    """Every attack the guns make this turn: each PC firing adds to one roll (D-124). An
    extra crew action from a specialist (``spare``) fires the guns again."""
    once = sail.attacks(party, order)
    again = max(0, -(-len(entries) // once) - 1)
    left = spare[0] if spare else 0
    if again > left:
        raise IntentError(f"the {order.replace('_', ' ')} make {once} attack(s) this turn")
    if spare and again:
        spare[0] -= again
    count = once * (1 + again)
    first = entries[0].get("target")
    for i in range(count):
        target = entries[i].get("target", first) if i < len(entries) else first
        if order in sail.block(party)["misfired"] and i:
            break  # a misfire silences the rest of the guns
        _party_fire(sail, party, order, target, bys[i] if i < len(bys) else None)


def _party_fire(sail: Sail, party: str, order: str, target: object, by: str | None) -> None:
    foes = [f for f in sail.fight["foes"] if sail.afloat(f) and not sail.block(f).get("broken")]
    if target is None and len(foes) == 1:
        target = foes[0]
    if (target is None and not foes) or (target in sail.fight["foes"] and target not in foes):
        name = order.replace("_", " ")
        sail.changes.notes.append(
            f"The {name} hold fire: the target is gone or has struck its colours."
        )
        return
    if target not in foes:
        raise IntentError("name an enemy ship in the fight to fire at")
    assert isinstance(target, str)
    block = sail.block(party)
    if order not in block:
        raise IntentError(f"{sail.changes.name(party)} has no {order.replace('_', ' ')}")
    if order in block["misfired"]:
        raise IntentError(f"the {order.replace('_', ' ')} misfired and need repair first")
    if sail.silent(party, order):
        raise IntentError(f"{sail.changes.name(party)} has no cannons the crew can fire")
    at, aim = hex_of(sail.spot(party)), hex_of(sail.spot(target))
    if hexes.distance(at, aim) > sail.range():
        raise IntentError(f"{sail.changes.name(target)} is out of range")
    if order == "broadsides" and not in_arc(at, int(sail.spot(party).get("facing", 0)), aim):
        raise IntentError(f"{sail.changes.name(target)} is not off either side")
    sail.fire(party, order, target, by)


def _repair(sail: Sail, party: str, by: str | None) -> None:
    rows: list[str] = []
    ok = sail.test(party, "repair", by, rows) not in (None, 1)
    sail.changes.notes.extend(rows)
    if not ok:
        sail.changes.notes.append("The repairs come to nothing.")
        sail.tell(party, "Repair", "failed")
        return
    block = sail.block(party)
    if block["misfired"]:
        sail.set_block(party, misfired=[])
        sail.changes.notes.append("The misfired guns are fixed.")
        sail.tell(party, "Repair", "guns fixed")
        return
    cap = block["max_hp"] // 2
    healed = sail.dice.roll(1, 6, label="repair")[0]
    hp_now = max(block["hp"], min(cap, block["hp"] + healed))
    sail.set_block(party, hp=hp_now)
    sail.changes.notes.append(f"Repairs bring the hull to {hp_now} HP (at most {cap} at sea).")
    sail.tell(party, "Repair", f"hull at {hp_now}")


def side_of(off: float) -> str:
    """Where a bearing relative to the bow points: ahead, astern, or a side."""
    if off <= BEAM[0] or off >= 360 - BEAM[0]:
        return "ahead"
    if BEAM[1] <= off <= 360 - BEAM[1]:
        return "astern"
    return "to starboard" if off < 180 else "to port"


def snapshot(sail: Sail) -> str:
    """Where every ship is, for the narrator and the next turn's moves."""
    party = sail.fight["party_ship"]
    home = hex_of(sail.spot(party))
    facing = int(sail.spot(party).get("facing", 0))
    lines = []
    head = "Ships: "
    if sail.point(party) is not None or "wind" in sail.fight:
        weather = (sail.fight.get("weather") or {}).get("effect", "fair")
        head = f"Wind from the {hexes.FACINGS[int(sail.fight['wind'])]}"
        head += f" ({weather}). Ships: " if weather != "fair" else ". Ships: "
    for sid, spot in sail.fight["ships"].items():
        if not sail.afloat(sid):
            continue
        block, at = sail.block(sid), hex_of(spot)
        state = " (anchored)" if spot.get("anchored") else ""
        state += " (derelict)" if block["hp"] <= 0 else ""
        state += " (surrendered)" if sid != party and block.get("broken") else ""
        line = (
            f"{sail.changes.name(sid)}: {hexes.hex_name(at)} facing "
            f"{hexes.FACINGS[int(spot.get('facing', 0)) % 6]}, {block['hp']}/{block['max_hp']} HP"
            f"{state}"
        )
        point = sail.point(sid)
        if point is not None:
            line += f", {point} (speed {sail.speed_now(sid)[0]})"
        if sid != party:
            off = (hexes.bearing(home, at) - facing * 60) % 360
            aimed = " (in the broadside arc)" if in_arc(home, facing, at) else ""
            line += f", {hexes.distance(home, at)} hexes {side_of(off)}{aimed}"
        lines.append(line)
    return head + "; ".join(lines) + "."


def end_round(sail: Sail) -> bool:
    """Sink what is due, then whether the fight goes on."""
    round_ = sail.fight["round"]
    for sid, spot in sail.fight["ships"].items():
        if not spot.get("sunk") and spot.get("sinks_at") is not None and spot["sinks_at"] <= round_:
            sail.sink(sid, 0)
    if over(sail):
        return False
    sail.fight["round"] = round_ + 1
    return True


def over(sail: Sail) -> bool:
    """Whether the fight has ended (boarded, the party ship gone, no enemy able to fight);
    when it has, what is due to sink sinks now."""
    party = sail.fight["party_ship"]
    able = [f for f in sail.fight["foes"] if sail.able(f)]
    if not (sail.fight.get("boarded") or not sail.afloat(party) or not able):
        return False
    for sid, spot in sail.fight["ships"].items():
        if not spot.get("sunk") and spot.get("sinks_at") is not None:
            sail.sink(sid, 0)  # the fight is over, but the water still comes in
    return True
