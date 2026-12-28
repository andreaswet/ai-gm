"""Sea fights on a hex board (D-123, D-124, issue #484).

Each player message is the party ship's whole turn, one ``ship_turn`` action: the captain's
``moves`` (``ahead``, ``port``, ``starboard``) and the crew's ``orders``. Ramming a ship
alongside is the turn's only order; boarding one ends the sea fight and lashes the two
ships together (``boarded`` in each ship block): the crews fight on as people, and the ship
takes no turn until a ``cast_off`` turn, outside any fight, frees it.

With the pack's wind rules on, the fight keeps the wind's hex side (``wind``, the side it
blows from) and the weather: the climate's, kept as ``sky`` with the changing-winds row it
amounts to (D-418), or rolled on that table where the setting has no climate. Each ship's
point of sail, taken at the start of its turn, sets its speed. The first turn that
names an enemy ship starts the fight; the enemy ships move and fire by code in the same
resolution. The fight keeps the board and each ship's hex and facing; the ships' numbers
stay in their ``ship`` blocks.

The pack's ``[sea]`` table is read by :mod:`aigm_d20_dr.sea`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from itertools import product
from typing import TYPE_CHECKING

from aigm.core.weather import made
from aigm.dice import Dice
from aigm.ruleset import JSON, IntentError
from aigm_d20_dr import fight, hexes, sheet, ships, voyage, yard
from aigm_d20_dr.hexes import Hex, HexBoard
from aigm_d20_dr.rolls import Roll, roll_of
from aigm_d20_dr.sea import Sea, Winds
from aigm_d20_dr.sheet import Changes

if TYPE_CHECKING:
    from aigm_d20_dr.pack import RulesPack

MOVES = ("ahead", "port", "starboard")
FIRE = ("broadsides", "small_arms")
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
HARM_ROLL = ("sails", "sails", "sails", "leak", "leak", "fire")
"""What a critical hit with broadsides also does, by a d6 (D-425)."""
BURNS = {"fire": (4, "The fire"), "leak": (2, "The leak")}
"""What eats at the hull as each round ends, first to last: the die, and its name."""
MENDS = ("fire", "leak", "guns", "sails", "hull")
"""What the repair order can mend, in the order it does when the player doesn't say."""
PATCHED = "sails are patched up, but stay torn until the ship gets new canvas in port"
UNHARMED = {
    "sails": "has no torn sails",
    "leak": "isn't taking on water",
    "fire": "isn't on fire",
    "guns": "has no misfired guns",
}
BECALMED, CALM, HEAVY = 0.06, 0.11, 0.3
"""The climate's wind, from 0 to 1, below which ships are becalmed or slowed, and from which
they sail faster: 1.2, 2.2 and 6 metres a second as an airport ashore measures it."""
VEERS = 40
"""Degrees the climate's wind may stray from the fight's hex side before the side changes."""


COMMANDS_WEATHER = "commands_weather_until"
"""On a character: until when their ritual lets them command the weather."""
SKIES = {"fair": "fair", "rain": "rain", "fog": "mist", "storm": "storm"}
"""What a ritual can make of the weather, besides the wind: the climate's word for each."""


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


def _off_the_wind(fight_now: JSON) -> None:
    """Turn a ship that would start in irons one side away, still towards the other ships."""
    for sid, spot in fight_now["ships"].items():
        if spot["facing"] == fight_now["wind"]:
            spot["facing"] = 1 if sid == fight_now["party_ship"] else 5


def _hex(spot: JSON) -> Hex:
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
    hands: Mapping[str, str] = field(default_factory=dict)
    """By ship, the player character whose player throws its dice: only the party's ship."""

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
        speed = yard.under_canvas(block, speed)
        if point is None:
            return speed, 2
        weather = self.fight.get("weather") or {}
        if becalmed(weather) or point == "in irons":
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
            _hex(s) for sid, s in self.fight["ships"].items() if sid != but and self.afloat(sid)
        }

    # --- tests and damage ---

    def test(
        self, sid: str, order: str, by: str | None, rows: list[str], target: str | None = None
    ) -> int | None:
        """The ship's d20 test for ``order``; the natural roll, or ``None`` when it failed."""
        number, ability = ORDER_ABILITY[order]
        block = self.block(sid)
        bonus = self.skill(sid) if number == "skill" else block[number]
        if by is not None and by in self.changes:
            bonus += sheet.ability(self.changes[by], ability, self.changes.clock)
        crew = self.sea.aboard(block)
        dr = self.sea.dr + sum(s.dr_for(order) for s in crew)
        if order in FIRE:  # songs: steadier gunners, and a ship that is hard to hit
            dr += yard.boon(block, "attack_dr", self.changes.clock)
            dr += int((self.fight.get("guarded") or {}).get(target, 0)) if target else 0
        label = f"{self.changes.name(sid)} {order.replace('_', ' ')}"
        for again in (False, True):
            (d20,) = self.dice.roll(
                1, 20, label=label + (" reroll" if again else ""), by=by or self.hands.get(sid)
            )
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
            return
        if d20 is None:
            notes.append(f"{name}'s {order.replace('_', ' ')} miss {aim}.")
            return
        damage = sheet.roll(
            self.dice, roll_of(block[order], order), f"{name} {order}", by=by or self.hands.get(sid)
        )
        target_block = self.block(target)
        if d20 == 20:
            damage *= 2
            self.set_block(target, armor=max(0, target_block["armor"] - 1))
            notes.append(f"A crit: double damage, and {aim}'s hull drops a tier.")
        sides = fight.ARMOR_DIE[target_block["armor"]]
        if sides:
            (soak,) = self.dice.roll(1, sides, label=f"{aim} hull", by=self.hands.get(target))
            damage = max(0, damage - soak)
        self.hurt(target, damage, f"{name}'s {order.replace('_', ' ')}")
        if d20 == 20 and order == "broadsides":
            self.break_something(target, by or self.hands.get(sid))

    def break_something(self, sid: str, by: str | None) -> None:
        """What a critical hit does besides the hull (D-425). The same harm never stacks, but
        torn sails that are hit again are destroyed."""
        block = self.block(sid)
        kind = self.types[block["type"]]
        if not self.afloat(sid) or block["hp"] <= 0 or not any(map(kind.can_have, HARM_ROLL)):
            return
        name = self.changes.name(sid)
        (rolled,) = self.dice.roll(1, 6, label=f"{name} critical damage", by=by)
        harm = HARM_ROLL[rolled - 1]
        words = f"Critical damage ({rolled})"
        torn = {"sails", "torn_until_port"} & set(block["harm"])
        if harm == "sails" and torn:
            harm = "destroyed"
        same = harm in block["harm"] or (harm == "sails" and "destroyed" in block["harm"])
        if same or not kind.can_have(harm):
            self.changes.notes.append(f"{words}: nothing more breaks on {name}.")
            return
        kept = [h for h in block["harm"] if harm != "destroyed" or h not in torn]
        self.set_block(sid, harm=[*kept, harm])
        told = {
            "sails": "has torn sails, 1 less speed until they are mended",
            "destroyed": "has destroyed sails, at most 1 speed until they are patched up, "
            "and whole again only with new canvas in port",
            "leak": "is taking on water, the leak costs hull points each round until it is stopped",
            "fire": "is on fire, the fire costs hull points each round until it is out",
        }
        self.changes.notes.append(f"{words}: {name} {told[harm]}.")

    def burn(self, sid: str) -> None:
        """Fire and flooding eat at the hull, past its protection, until nothing is left."""
        for harm, (sides, what) in BURNS.items():
            block = self.block(sid)
            if self.afloat(sid) and harm in block["harm"] and block["hp"] > 0:
                (lost,) = self.dice.roll(1, sides, label=f"{self.changes.name(sid)} {harm}")
                self.hurt(sid, lost, what, one=True)

    def mend(self, sid: str, harm: str) -> None:
        """End one harm. Destroyed sails get no better than torn at sea."""
        left = [h for h in self.block(sid)["harm"] if h != harm]
        self.set_block(sid, harm=[*left, "torn_until_port"] if harm == "destroyed" else left)
        done = {
            "sails": "sails are mended",
            "destroyed": PATCHED,
            "leak": "leak is stopped",
            "fire": "fire is out",
        }
        self.changes.notes.append(f"{self.changes.name(sid)}'s {done[harm]}.")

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
            damage = (
                sheet.roll(
                    self.dice, roll_of(block["ram"], "ram"), f"{name} ram", by=self.hands.get(one)
                )
                + moved
            )
            sides = fight.ARMOR_DIE[self.block(other)["armor"]]
            if sides:
                (soak,) = self.dice.roll(
                    1, sides, label=f"{self.changes.name(other)} hull", by=self.hands.get(other)
                )
                damage = max(0, damage - soak)
            self.hurt(other, damage, f"{name}'s ram", one=True)

    def hurt(self, sid: str, damage: int, source: str, one: bool = False) -> None:
        """Take the damage off the hull; ``one`` says the source is a single thing."""
        if not self.afloat(sid):
            return  # what has sunk can't sink again
        notes, name = self.changes.notes, self.changes.name(sid)
        block = self.block(sid)
        if damage <= 0:
            notes.append(f"{source} {'does' if one else 'do'} no harm to {name}.")
            return
        if block["hp"] > 0:
            left = max(0, block["hp"] - damage)
            if left == 0 and "undead_fortitude" in self.traits(sid):
                (d20,) = self.dice.roll(
                    1, 20, label=f"{name} undead fortitude", by=self.hands.get(sid)
                )
                if d20 == 20 or (d20 != 1 and d20 + self.skill(sid) >= self.sea.dr):
                    left = 1
                    notes.append(f"{name}'s dead timbers hold: it stays at 1 HP.")
            # A wreck burns and floods no further (D-425), also when it's mended later.
            harm = [h for h in block["harm"] if left or h not in BURNS]
            self.set_block(sid, hp=left, harm=harm)
            notes.append(
                f"{source} {'deals' if one else 'deal'} {damage} to {name} ({left} HP left)."
            )
            if left == 0 and "monster" in self.traits(sid):
                self.spot(sid)["sunk"] = True
                self.set_block(sid, sunk=True)
                notes.append(f"{name} is slain and sinks beneath the waves.")
            elif left == 0:
                notes.append(f"{name} is a derelict: no speed and no crew actions.")
            return
        self.sinking(sid)

    def sinking(self, sid: str) -> None:
        if not self.sea.sinking:
            return
        (rolled,) = self.dice.roll(
            1, 8, label=f"{self.changes.name(sid)} sinking", by=self.hands.get(sid)
        )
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
        (d20,) = self.dice.roll(1, 20, label=f"{self.changes.name(pc)} agility", by=pc)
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
        else:
            due = self.fight["round"] + rounds
            spot = self.spot(sid)
            spot["sinks_at"] = min(due, spot.get("sinks_at", due))
            self.changes.notes.append(f"{name} will sink in {rounds} round(s).")

    # --- moving ---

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
        if aheads < 1 and not ramming and speed:
            raise IntentError("a ship must move at least one hex")
        if aheads > speed:
            self.changes.notes.append(f"{self.changes.name(sid)} makes only {speed} hex(es).")
        moves = _cut(moves, speed)
        board, taken = self.board(), self.taken(sid)
        at, facing, turned_here, moved = _hex(spot), int(spot.get("facing", 0)), False, 0
        for step in moves:
            if step == "ahead":
                nxt = hexes.neighbour(at, facing)
                if not board.inside(nxt):
                    spot["gone"] = True
                    self.changes.notes.append(f"{self.changes.name(sid)} sails off and away.")
                    return moved + 1
                if not board.is_open(nxt) or nxt in taken:
                    raise IntentError(f"{hexes.hex_name(nxt)} is blocked")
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


def _score(sail: Sail, sid: str, at: Hex, facing: int, foe: Hex) -> tuple[int, int]:
    block = sail.block(sid)
    distance = hexes.distance(at, foe)
    if "monster" in sail.traits(sid):
        return (0, distance)  # a beast closes in to ram
    guns = "broadsides" in block and "broadsides" not in block["misfired"]
    aimed = guns and distance <= sail.range() and in_arc(at, facing, foe)
    return (0 if aimed else 1, abs(distance - 2))


def enemy_turn(sail: Sail, sid: str, party: str) -> None:
    """An enemy ship's turn by code: the move that best brings its guns to bear, then fire."""
    if sail.fight.get("boarded") or not sail.afloat(sid) or not sail.afloat(party):
        return
    if sail.derelict(sid):
        return
    spot, block = sail.spot(sid), sail.block(sid)
    foe = _hex(sail.spot(party))
    board, taken = sail.board(), sail.taken(sid)
    best: tuple[tuple[int, int], list[str]] | None = None
    if not spot.get("anchored"):
        for plan in plans(*sail.speed_now(sid)):
            end = _walk(board, taken, _hex(spot), int(spot.get("facing", 0)), plan)
            if end is None:
                continue
            score = _score(sail, sid, *end, foe)
            if best is None or score < best[0]:
                best = (score, plan)
    if best is not None:
        sail.move(sid, best[1], 0, 0)
    else:
        spot["moved"] = 0
    if not sail.afloat(sid):
        return
    at, facing = _hex(spot), int(spot.get("facing", 0))
    if "monster" in sail.traits(sid):
        if hexes.distance(at, foe) <= 1 and "ram" in block:
            sail.ram(sid, party)
        return
    urgent = next((h for h in BURNS if h in block["harm"]), None)
    if urgent:  # one of the crew's two actions: what is left fires one kind of gun
        rows: list[str] = []
        mended = sail.test(sid, "repair", None, rows) not in (None, 1)
        sail.changes.notes.extend(rows)
        if mended:
            sail.mend(sid, urgent)
        else:
            sail.changes.notes.append(f"{sail.changes.name(sid)}'s crew can't stop the {urgent}.")
    in_range = hexes.distance(at, foe) <= sail.range()
    for order in FIRE:
        if not sail.afloat(party):
            break
        if order not in block or order in block["misfired"] or not in_range:
            continue
        if order == "broadsides" and not in_arc(at, facing, foe):
            continue
        for _ in range(sail.attacks(sid, order)):
            if sail.afloat(party) and order not in sail.block(sid)["misfired"]:
                sail.fire(sid, order, party, None)
        block = sail.block(sid)
        if urgent:
            break


def _walk(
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
    sky: JSON | None = None,
) -> JSON:
    """A new fight; ``sky`` is the climate's weather, if the setting has one here."""
    fight_now = {
        "sea": True,
        "round": 1,
        "board": make_board(sea, env, dice).to_json(),
        "ships": _place(sea, party, foes),
        "party_ship": party,
        "foes": list(foes),
        "aboard": {party: list(aboard)},
    }
    if sea.wind and sky:
        fight_now["wind"], fight_now["weather"] = _nearest(sky), _amounts_to(sea, sky)
        fight_now["climate"] = True
    elif sea.wind:
        (side,) = dice.roll(1, 6, label="wind")
        fight_now["wind"], fight_now["weather"] = side - 1, {"effect": "fair"}
    if sea.wind:
        _off_the_wind(fight_now)
    return fight_now


def _nearest(sky: JSON) -> int:
    return round(sky["wind_from"] / 60) % 6


def _amounts_to(sea: Sea, sky: JSON) -> JSON:
    """The climate's weather as a row of the changing-winds table; fair if none fits."""
    wind = float(sky["wind"])
    if sky["kind"] in ("storm", "mist"):
        fits = ("storm" if sky["kind"] == "storm" else "fog", 0)
    elif wind < BECALMED:
        fits = ("becalmed", 0)
    else:
        speed = -1 if wind < CALM else 1 if wind >= HEAVY else 0
        fits = ("speed" if speed else "fair", speed)
    for row in sea.winds:
        if (row.effect, (row.speed > 0) - (row.speed < 0)) == fits:
            return _held(row) | {"sky": sky}
    return {"effect": "fair", "sky": sky}


def _held(row: Winds) -> JSON:
    damage = str(row.damage) if row.damage is not None else None
    return {"effect": row.effect, "range": row.range, "speed": row.speed, "damage": damage}


def follow(sail: Sail, sky: JSON | None) -> None:
    """Bring the fight's weather up to the climate's, unless a song or a specialist has
    changed it. Only as a round ends, so that orders meet the weather the player saw."""
    held = sail.fight.get("weather") or {}
    if not sky or "sky" not in held or held.get("shifted"):
        return
    before = wind_note(sail.fight)
    weather = sail.fight["weather"] = _amounts_to(sail.sea, sky)
    side = int(sail.fight["wind"])
    off = abs((sky["wind_from"] - side * 60 + 180) % 360 - 180)
    sung = int(sail.fight.get("wind_held_until", 0)) > sail.changes.clock
    if weather["effect"] != "storm" and off > VEERS and not sung:
        sail.fight["wind"] = _nearest(sky)
    if (now := wind_note(sail.fight)) != before:
        sail.changes.notes.append(f"The weather changes. {now}.")


def _looks(weather: JSON) -> str:
    sky = weather.get("sky") or (asdict(made(weather["kind"], 0, 0)) if "kind" in weather else None)
    if sky:
        return "broken cloud" if sky["kind"] == "norther" else str(sky["text"]).split(",")[0]
    return weather["effect"] if weather.get("effect") in ("fog", "storm") else "fair"


def becalmed(weather: JSON) -> bool:
    """Whether no wind blows: the table's row, or a fog that a caster called in a calm."""
    return weather.get("effect") == "becalmed" or weather.get("becalmed") is True


def sky_kind(weather: JSON) -> str:
    """The kind of weather to draw for the fight's weather."""
    kind = (weather.get("sky") or weather).get("kind")
    return kind or SKIES.get(str(weather.get("effect")), "fair")


def wind_note(fight_now: JSON) -> str:
    """The fight's wind and weather in words, the same for the player and the narrator."""
    weather = fight_now.get("weather") or {}
    speed = int(weather.get("speed") or 0)
    looks = _looks(weather)
    side = hexes.FACINGS[int(fight_now["wind"]) % 6]
    if becalmed(weather):
        return f"Hardly any wind ({looks})"
    how = "Strong wind" if speed > 0 else "Light wind" if speed < 0 else "Wind"
    return f"{how} from the {side} ({looks})"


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
        if "sky" in (weather := sail.fight.get("weather") or {}):
            sail.fight["weather"] = {**weather, "shifted": True}  # the climate's no longer
        return
    sail.fight["weather"] = _held(row)
    if row.effect == "storm":
        _new_wind(sail)


def storm(sail: Sail) -> None:
    """In a storm the wind turns each round."""
    _new_wind(sail)


def initiative(sail: Sail, party: str) -> bool:
    """Whether the party's ship acts before every enemy ship this round."""
    mine = (
        sail.dice.roll(1, 6, label="initiative", by=sail.hands.get(party))[0]
        + sail.block(party)["agility"]
    )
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
        if name == "repair" and o.get("mend") not in (None, *MENDS):
            raise IntentError(f"repair mends one of {', '.join(MENDS)}")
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


def check_mend(orders: list[JSON], block: JSON, name: str) -> None:
    """Refuse a repair the ship doesn't need, before any die is rolled. The enemy's turn can
    only add damage, so a pick that is right now still is when the crew gets to it."""
    for order in orders:
        what = order.get("mend") if order["order"] == "repair" else None
        why = _needless(block, what)
        if why:
            raise IntentError(f"{name} {why}")


def _harm(block: JSON, what: str | None) -> str | None:
    """The harm this pick would mend on the ship, or None: sails may be torn or destroyed."""
    held = ("destroyed", "sails") if what == "sails" else (what,)
    return next((h for h in held if h in block["harm"]), None)


def _needless(block: JSON, what: str | None) -> str | None:
    """Why the ship has no use for this repair, or None when it has."""
    if what == "hull":
        half = block["hp"] >= block["max_hp"] // 2
        return "can't have its hull mended past half at sea" if half else None
    if what == "sails" and "torn_until_port" in block["harm"]:
        return "needs new canvas in port before its sails can be mended further"
    if what is None or _harm(block, what) or (what == "guns" and block["misfired"]):
        return None
    return UNHARMED[what]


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

    # Whoever commands the weather is kept for that before the other orders take their crew.
    commands: dict[int, str] = {}
    for i, order in enumerate(orders):
        if order["order"] == "turn_wind":
            named = {o.get("by") for o in orders} | used
            masters = [pc for pc in pcs if pc not in named and _commands_weather(sail, pc)]
            who = order.get("by") or (masters[0] if masters else None)
            if who in pcs and _commands_weather(sail, who):
                commands[i] = str(by({"by": who}))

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
    for i, order in enumerate(orders):
        name = order["order"]
        if name in FIRE and name not in fired:
            fired.add(name)
            volley = [o for o in orders if o["order"] == name]
            _party_volley(sail, party, name, volley, [by(o) for o in volley], spare)
        elif name == "repair":
            _repair(sail, party, by(order), order.get("mend"))
        elif name == "something_else":
            _something_else(sail, order, by(order))
        elif name == "turn_wind":
            if i in commands:
                _command_weather(sail, commands[i], order)
            else:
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
                sail.fight["boarded"] = target
                sail.set_block(party, boarded=target)  # lashed together until they cast off
                sail.set_block(target, boarded=party)
                sail.changes.notes.append(
                    f"The crew boards {sail.changes.name(target)}: the fight goes on hand to "
                    "hand, person against person."
                )
                return


def _steady(sail: Sail, party: str) -> bool:
    """A morale test against a terrifying foe: 2d6 + crew skill, under 4 fails."""
    bonus = sum(s.morale for s in sail.sea.aboard(sail.block(party)))
    bonus += yard.boon(sail.block(party), "morale", sail.changes.clock)
    total = (
        sum(sail.dice.roll(2, 6, label="morale", by=sail.hands.get(party)))
        + sail.skill(party)
        + bonus
    )
    if total < sail.sea.morale:
        sail.changes.notes.append(f"Morale {total}: the crew is frozen with terror.")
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


def _commands_weather(sail: Sail, pc: str) -> bool:
    return int(sail.changes[pc].get(COMMANDS_WEATHER) or 0) > sail.changes.clock


def _command_weather(sail: Sail, pc: str, order: JSON) -> None:
    """A ritual's caster sets the wind and the sky; what the order leaves out stays, except
    that a storm brings wind to a dead calm."""
    if "wind" not in sail.fight:
        raise IntentError("this sea fight is played without the wind rules")
    held = sail.fight.get("weather") or {}
    side = order.get("side") or hexes.FACINGS[int(sail.fight["wind"])]
    speed, sky = order.get("speed", int(held.get("speed") or 0)), order.get("sky")
    if side not in hexes.FACINGS or type(speed) is not int or not -1 <= speed <= 1:
        raise IntentError(f"side is one of {', '.join(hexes.FACINGS)}; speed is -1, 0 or 1")
    if sky is not None and sky not in SKIES:
        raise IntentError(f"sky is one of {', '.join(SKIES)}")
    kind = SKIES[sky] if sky else sky_kind(held)
    effect = {"mist": "fog", "storm": "storm"}.get(kind)
    weather: JSON = {"effect": "speed" if speed else "fair", "range": 0, "damage": None}
    still = becalmed(held) and "speed" not in order  # until the wind is told to blow
    if still:
        weather["effect"] = "becalmed"
    if effect is not None:
        row = next((r for r in sail.sea.winds if r.effect == effect), None)
        if row is None:
            raise IntentError(f"this game has no rules for {effect} at sea")
        weather = _held(row)
        if still and effect == "fog":
            weather["becalmed"] = True
    sail.fight["wind"] = hexes.FACINGS.index(side)
    sail.fight["weather"] = {**weather, "speed": speed, "kind": kind}
    sail.fight.pop("wind_held_until", None)  # a sung wind gives way
    name = sail.changes.name(pc)
    sail.changes.notes.append(f"{name} commands the weather. {wind_note(sail.fight)}.")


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


def _alongside(sail: Sail, party: str, target: object, order: str) -> str | None:
    """The enemy ship touching the party's ship that ``order`` is aimed at."""
    foes = [f for f in sail.fight["foes"] if sail.afloat(f)]
    at = _hex(sail.spot(party))
    touching = [f for f in foes if hexes.distance(at, _hex(sail.spot(f))) <= 1]
    if target is None and len(touching) == 1:
        target = touching[0]
    if target in sail.fight["foes"] and target not in foes:
        sail.changes.notes.append(f"No {order}: the target is gone.")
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
    foes = [f for f in sail.fight["foes"] if sail.afloat(f)]
    if target is None and len(foes) == 1:
        target = foes[0]
    if (target is None and not foes) or (target in sail.fight["foes"] and target not in foes):
        sail.changes.notes.append(f"The {order.replace('_', ' ')} hold fire: the target is gone.")
        return
    if target not in foes:
        raise IntentError("name an enemy ship in the fight to fire at")
    assert isinstance(target, str)
    block = sail.block(party)
    if order not in block:
        raise IntentError(f"{sail.changes.name(party)} has no {order.replace('_', ' ')}")
    if order in block["misfired"]:
        raise IntentError(f"the {order.replace('_', ' ')} misfired and need repair first")
    at, aim = _hex(sail.spot(party)), _hex(sail.spot(target))
    if hexes.distance(at, aim) > sail.range():
        raise IntentError(f"{sail.changes.name(target)} is out of range")
    if order == "broadsides" and not in_arc(at, int(sail.spot(party).get("facing", 0)), aim):
        raise IntentError(f"{sail.changes.name(target)} is not off either side")
    sail.fire(party, order, target, by)


def _repair(sail: Sail, party: str, by: str | None, what: str | None = None) -> None:
    """Mend one thing (D-425): what the player picked, or else the most pressing."""
    block = sail.block(party)
    broken = [m for m in MENDS if _harm(block, m) or (m == "guns" and block["misfired"])]
    why = _needless(block, what)
    if why:  # another repair this turn has seen to it
        sail.changes.notes.append(f"{sail.changes.name(party)} {why}: nothing to mend there.")
        return
    what = what or (broken[0] if broken else "hull")
    rows: list[str] = []
    ok = sail.test(party, "repair", by, rows) not in (None, 1)
    sail.changes.notes.extend(rows)
    if not ok:
        sail.changes.notes.append("The repairs come to nothing.")
        return
    harm = _harm(block, what)
    if harm:
        sail.mend(party, harm)
        return
    if what == "guns":
        sail.set_block(party, misfired=[])
        sail.changes.notes.append("The misfired guns are fixed.")
        return
    cap = block["max_hp"] // 2
    healed = sail.dice.roll(1, 6, label="repair", by=by or sail.hands.get(party))[0]
    hp_now = max(block["hp"], min(cap, block["hp"] + healed))
    sail.set_block(party, hp=hp_now)
    sail.changes.notes.append(f"Repairs bring the hull to {hp_now} HP (at most {cap} at sea).")


def _side(off: float) -> str:
    """Where a bearing relative to the bow points: ahead, astern, or a side."""
    if off <= BEAM[0] or off >= 360 - BEAM[0]:
        return "ahead"
    if BEAM[1] <= off <= 360 - BEAM[1]:
        return "astern"
    return "to starboard" if off < 180 else "to port"


def snapshot(sail: Sail) -> str:
    """Where every ship is, for the narrator and the next turn's moves."""
    party = sail.fight["party_ship"]
    home = _hex(sail.spot(party))
    facing = int(sail.spot(party).get("facing", 0))
    lines = []
    head = "Ships: "
    if "wind" in sail.fight:
        head = f"{wind_note(sail.fight)}. Ships: "
    for sid, spot in sail.fight["ships"].items():
        if not sail.afloat(sid):
            continue
        block, at = sail.block(sid), _hex(spot)
        state = " (anchored)" if spot.get("anchored") else ""
        state += " (derelict)" if block["hp"] <= 0 else ""
        state += "".join(f" ({ships.HARMS[h]})" for h in block["harm"])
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
            line += f", {hexes.distance(home, at)} hexes {_side(off)}{aimed}"
        lines.append(line)
    return head + "; ".join(lines) + "."


def end_round(sail: Sail) -> bool:
    """Fire and water take their share, what is due sinks, then whether the fight goes on."""
    round_ = sail.fight["round"]
    if not sail.fight.get("boarded"):
        for sid in sail.fight["ships"]:
            sail.burn(sid)
    for sid, spot in sail.fight["ships"].items():
        if not spot.get("sunk") and spot.get("sinks_at") is not None and spot["sinks_at"] <= round_:
            sail.sink(sid, 0)
    if over(sail):
        return False
    sail.fight["round"] = round_ + 1
    return True


def over(sail: Sail) -> bool:
    """Whether the fight has ended (boarded, the party ship gone, no enemy able to fight);
    when it has, what is due to sink sinks now, and the crews deal with the other damage: on
    ships lashed together, once the fight on deck is over (D-425)."""
    party = sail.fight["party_ship"]
    able = [f for f in sail.fight["foes"] if sail.afloat(f) and not sail.derelict(f)]
    if not (sail.fight.get("boarded") or not sail.afloat(party) or not able):
        return False
    for sid, spot in sail.fight["ships"].items():
        if not spot.get("sunk") and spot.get("sinks_at") is not None:
            sail.sink(sid, 0)  # the fight is over, but the water still comes in
    lashed = (party, sail.fight["boarded"]) if sail.fight.get("boarded") else ()
    dealt_with(sail.changes, [sid for sid in sail.fight["ships"] if sid not in lashed])
    return True


def dealt_with(changes: Changes, ids: list[str]) -> None:
    """The battle is over for these ships: no fire or leak is left, and torn sails are mended.
    Sails that were destroyed stay torn until the ship gets new canvas in port."""
    for sid in ids:
        held = changes[sid].get("ship") if sid in changes else None
        if isinstance(held, dict) and held.get("harm"):
            spent = {"destroyed", "torn_until_port"} & set(held["harm"])
            if "destroyed" in held["harm"] and not held.get("sunk"):
                changes.notes.append(f"{changes.name(sid)}'s {PATCHED}.")
            changes.set(sid, "ship", {**held, "harm": ["torn_until_port"] if spent else []})
