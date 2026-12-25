"""Character numbers for d20_dr (D-122): abilities, HP, the 0-HP roll, rests and treatment.

Everything here works on a :class:`Changes`, the working copies of the characters a
resolution changes and the deltas it makes, so each rule stays a small pure step.
"""

from __future__ import annotations

from collections.abc import Iterable

from aigm.core.acts import Watch
from aigm.core.names import entity_title
from aigm.dice import Dice
from aigm.ruleset import JSON, StateDelta
from aigm.rulesets.d20_dr import effects, features
from aigm.rulesets.d20_dr.pack import ABILITIES, BrokenRow, RulesPack
from aigm.rulesets.d20_dr.rolls import Roll, roll, roll_of

ROUND = 1
MINUTE = 10
HOUR = 600
WATCH = 4 * HOUR
WALK_MILES = 2
"""Miles an hour on foot, over rough ground."""
DAY = 14_400
"""Clock units in rounds of six seconds."""


class Changes:
    """Working copies of the entities a resolution changes, and the deltas it makes."""

    def __init__(self, state: JSON) -> None:
        self._entities: dict[str, JSON] = state["entities"]
        self.clock: int = int(state.get("clock", 0))
        self._copies: dict[str, JSON] = {}
        self.present: tuple[str, ...] = tuple((state.get("scene") or {}).get("present") or ())
        self.party: tuple[str, ...] = tuple(state.get("party") or ())
        self.deltas: list[StateDelta] = []
        self.notes: list[str] = []
        """Facts for the narrator, in order, such as the 0-HP roll's result."""
        self.acted: set[str] = set()
        """Who has had their turn this round already: a condition timed in rounds given
        to them lasts one round more, so it still costs them a turn."""
        self.cards: list[JSON] = []
        """Rolls made on the way, such as a test as a fight starts, for the dice panel."""
        self.struck_back: dict[str, str] = {}
        """Foes hurt by the one they attacked, and by whom."""
        self.foes: list[str] = []
        """The foes still up in the fight going on, for magic that reaches them all."""
        self.blows: list[tuple[str, str, bool]] = []
        """Allies' attacks at the end of a round and free attacks in defence: who struck, at
        whom, and whether it was a shot."""
        self.tries: list[tuple[str, str, bool]] = []
        """Attacks by foes with more than one: the foe, the attack and whether it did anything."""
        self.watch: Watch | None = None
        """What happens on the fight's board, act by act (D-254)."""

    def __contains__(self, entity_id: str) -> bool:
        return self.taken(entity_id)

    def __getitem__(self, entity_id: str) -> JSON:
        if entity_id not in self._copies:
            self._copies[entity_id] = dict(self._entities[entity_id])
        return self._copies[entity_id]

    def create(self, entity_id: str, value: JSON) -> None:
        """A new entity, kept as a working copy so later changes in the turn see it."""
        self.deltas.append(StateDelta("create", entity_id, "", value))
        self._copies[entity_id] = dict(value)

    def taken(self, entity_id: str) -> bool:
        """The ID is in use, or was made this turn."""
        return entity_id in self._entities or entity_id in self._copies

    def ids(self) -> list[str]:
        made = {e: v for e, v in self._copies.items() if e not in self._entities}
        return [e for e, v in {**self._entities, **made}.items() if isinstance(v, dict)]

    def name(self, entity_id: str) -> str:
        return entity_title(self[entity_id]) or entity_id

    def set(self, entity_id: str, path: str, value: object) -> None:
        self[entity_id][path] = value
        self.deltas.append(StateDelta("set", entity_id, path, value))

    def tick(self, rounds: int) -> None:
        if rounds > 0:
            self.clock += rounds
            self.deltas.append(StateDelta("add", "@clock", "", rounds))


def ability(char: JSON, name: str, clock: int) -> int:
    """The ability's modifier now: the sheet's number plus injuries still healing."""
    base = char.get(name, 0)
    base = base if type(base) is int else 0
    for injury in char.get("injuries") or ():
        if (
            isinstance(injury, dict)
            and injury.get("ability") == name
            and type(injury.get("until")) is int
            and clock < injury["until"]
        ):
            amount = injury.get("amount", 0)
            base += amount if type(amount) is int else 0
    return base


def hp(char: JSON) -> int | None:
    value = char.get("hp")
    return value if type(value) is int else None


def max_hp(char: JSON) -> int | None:
    value = char.get("max_hp")
    return value if type(value) is int else None


def is_dead(char: JSON) -> bool:
    return char.get("dead") is True


def is_out(char: JSON, clock: int) -> bool:
    until = char.get("out_until")
    return type(until) is int and clock < until


def awake(char: JSON, clock: int) -> bool:
    """Alive and not knocked out: a character at 0 HP who is bleeding can still act."""
    return not is_dead(char) and not is_out(char, clock)


def can_fight(char: JSON, clock: int) -> bool:
    current = hp(char)
    return not is_dead(char) and not is_out(char, clock) and (current is None or current > 0)


def bleeding_dr(char: JSON, clock: int) -> int:
    """The DR every test has while bleeding out at 0 HP, or 0."""
    bleeding = char.get("bleeding")
    if not isinstance(bleeding, dict) or type(bleeding.get("dies_at")) is not int:
        return 0
    last_hour = bleeding["dies_at"] - clock <= HOUR
    value = bleeding.get("last_dr" if last_hour else "dr", 0)
    return value if type(value) is int else 0


def is_night(clock: int) -> bool:
    """A day starts at dawn, and its second half is dark (D-335)."""
    return clock % DAY >= DAY // 2


def dies_at(char: JSON) -> int | None:
    """When someone bleeding out dies, if no one stops it."""
    bleeding = char.get("bleeding") if isinstance(char, dict) and not is_dead(char) else None
    due = bleeding.get("dies_at") if isinstance(bleeding, dict) else None
    return due if type(due) is int else None


def bleed_out(changes: Changes, who: Iterable[str] | None = None) -> None:
    """Those whose bleeding time has run out die, before anything else happens."""
    for eid in changes.ids() if who is None else who:
        due = dies_at(changes[eid])
        if due is not None and changes.clock >= due:
            kill(changes, eid)
            changes.set(eid, "bleeding", None)
            changes.notes.append(f"{changes.name(eid)} bleeds to death.")


MENDED = "_mended"
"""On anyone hurt but a hero: the day of the wound, then of the last dawn they healed at (D-343)."""


def take_damage(
    changes: Changes,
    eid: str,
    amount: int,
    dice: Dice,
    pack: RulesPack,
    *,
    pc: bool,
    spec: Roll | None = None,
) -> None:
    """Lose HP. Exactly 0 rolls on the 0-HP table for a player character; below 0 is dead.
    A foe at 0 is simply down. ``spec`` is the damage dice, for a feature that rolls them
    again when they kill."""
    char = changes[eid]
    current = hp(char)
    if amount <= 0 or current is None or is_dead(char):
        return
    break_fragile(pack, changes, eid)  # any hurt ends them, whatever its source
    spare = char.get("temp_hp", 0)
    if type(spare) is int and spare > 0:  # magic HP go first
        used = min(spare, amount)
        changes.set(eid, "temp_hp", spare - used)
        amount -= used
        if not amount:
            changes.notes.append(f"{changes.name(eid)}'s extra HP take the hit.")
            return
        changes.notes.append(f"{changes.name(eid)}'s extra HP take {used} of the hit.")
    left = current - amount
    name = changes.name(eid)
    if not pc and left <= 0 and current > 0:
        changes.set(eid, "hp", 0)
        if _rises(changes, eid, dice):  # rising foes roll whenever they are brought down
            return
    if left < 0 or (left == 0 and current == 0):
        if pc and spec is not None and spec.count and _reforms(changes, eid, spec, dice, pack):
            return
        changes.set(eid, "hp", 0)
        kill(changes, eid)
        changes.notes.append(f"{name} is dead.")
        return
    if not pc and (char.get(MENDED) is None or current == max_hp(char)):
        changes.set(eid, MENDED, changes.clock // DAY)
    changes.set(eid, "hp", left)
    if left == 0 and pc:
        broken(changes, eid, dice, pack)
    elif left == 0:
        changes.notes.append(f"{name} is down.")


def _reforms(changes: Changes, eid: str, spec: Roll, dice: Dice, pack: RulesPack) -> bool:
    """A feature with ``reform``: the killing damage dice again; low enough, back at 1 HP."""
    feature = features.reform(pack.features, changes[eid])
    if feature is None:
        return False
    name = changes.name(eid)
    again = roll(dice, spec, f"{name} reforms?")
    said = f"{name}'s {feature.name}: rolls {again} ({feature.reform} or less)"
    if again > feature.reform:
        changes.notes.append(f"{said}, does not reform.")
        return False
    changes.set(eid, "hp", 1)
    if changes[eid].get("bleeding"):
        changes.set(eid, "bleeding", None)
    changes.notes.append(f"{said}, comes back with 1 HP.")
    return True


def break_fragile(pack: RulesPack, changes: Changes, eid: str) -> None:
    """Conditions that end when the character attacks or is hurt end now."""
    for name in effects.active(changes[eid], changes.clock):
        condition = pack.gear.conditions.get(name)
        if condition is not None and condition.fragile:
            lift_condition(changes, eid, condition.name)
            changes.notes.append(f"{changes.name(eid)} is no longer {condition.name}.")


def lift_condition(changes: Changes, eid: str, condition: str) -> None:
    char = changes[eid]
    if condition in (char.get("conditions") or ()):
        changes.set(eid, "conditions", [c for c in char["conditions"] if c != condition])
    timed = char.get("effects")
    if isinstance(timed, dict) and condition in timed:
        changes.set(eid, "effects", {k: v for k, v in timed.items() if k != condition})


def kill(changes: Changes, eid: str) -> None:
    """The character is dead; ``died_at`` keeps when, for what may bring them back.
    A return still waiting from an earlier death (revived another way) is void."""
    changes.set(eid, "dead", True)
    changes.set(eid, "died_at", changes.clock)
    if changes[eid].get("returns_at") is not None:
        changes.set(eid, "returns_at", None)


HURTS: JSON = {
    "bleeding": None,
    "broken_weapons": None,
    "captive": None,
    "conditions": None,
    "died_at": None,
    "effects": None,
    "fled": False,
    "injuries": None,
    "morale_tested": False,
    "out_until": 0,
    "reloading": None,
    "returns_at": None,
    "surrendered": False,
    "temp_hp": None,
}
"""What a fight leaves on someone, with what it is again once a curse puts them back on
their feet (D-336)."""


def _rises(changes: Changes, eid: str, dice: Dice) -> bool:
    """A foe whose sheet says it may rise again rolls for it when brought down."""
    rise = changes[eid].get("rise")
    if not isinstance(rise, dict):
        return False
    chance, sides = rise.get("chance"), rise.get("sides", 6)
    if type(chance) is not int or type(sides) is not int or sides < 1:
        return False
    name = changes.name(eid)
    (rolled,) = dice.roll(1, sides, label=f"{name} rises?")
    if rolled > chance:
        return False
    try:
        spec = roll_of(rise.get("hp", 1), "rise.hp")
    except ValueError:
        spec = Roll(0, 1, 1)
    changes.set(eid, "hp", max(1, roll(dice, spec, f"{name} rises")))
    text = rise.get("text")
    changes.notes.append(f"{name} rises again" + (f": {text}" if text else "."))
    return True


def broken(changes: Changes, eid: str, dice: Dice, pack: RulesPack) -> None:
    """Roll on the 0-HP table and apply the row."""
    name = changes.name(eid)
    (number,) = dice.roll(1, len(pack.broken), label=f"{name} at 0 HP")
    row = pack.broken[number]
    changes.notes.append(f"{name} is at 0 HP and rolls {number}: {row.text}")
    _apply_broken(changes, eid, row, dice, pack)


def _apply_broken(changes: Changes, eid: str, row: BrokenRow, dice: Dice, pack: RulesPack) -> None:
    name = changes.name(eid)
    clock = changes.clock
    if row.effect == "dead":
        kill(changes, eid)
        return
    if row.effect == "bleeding":
        assert row.hours is not None
        hours = roll(dice, row.hours, f"{name} bleeding hours")
        bleeding = {"dies_at": clock + hours * HOUR, "dr": row.dr, "last_dr": row.last_dr}
        changes.set(eid, "bleeding", bleeding)
        changes.notes.append(f"{name} dies in {hours} hours unless treated.")
        return
    if row.effect == "injury":
        assert row.days is not None
        days = roll(dice, row.days, f"{name} injury days")
        injuries = list(changes[eid].get("injuries") or [])
        injuries.append({"ability": row.ability, "amount": row.amount, "until": clock + days * DAY})
        changes.set(eid, "injuries", injuries)
        if row.out_hours:
            changes.set(eid, "out_until", clock + row.out_hours * HOUR)
        ability_name = pack.abilities[row.ability].name
        changes.notes.append(f"{name}'s {ability_name} is {row.amount:+d} for {days} days.")
        return
    if row.effect == "limb":
        weights = [w for w, _ in row.lasting]
        (pick,) = dice.roll(1, sum(weights), label=f"{name} lasting harm")
        text = next(t for w, t in _running(row.lasting) if pick <= w)
        scars = [*(changes[eid].get("scars") or []), text]
        changes.set(eid, "scars", scars)
        changes.notes.append(f"{name} suffers {text}.")
    assert row.out_rounds is not None and row.hp is not None
    rounds = roll(dice, row.out_rounds, f"{name} rounds out")
    changes.set(eid, "out_until", clock + rounds)
    new_hp = max(1, roll(dice, row.hp, f"{name} HP on waking"))
    changes.set(eid, "hp", min(new_hp, max_hp(changes[eid]) or new_hp))
    if row.luck is not None:
        changes.set(eid, "luck", max(0, roll(dice, row.luck, f"{name} luck on waking")))
    changes.notes.append(f"{name} is out for {rounds} rounds, then wakes with {new_hp} HP.")


def _running(rows: tuple[tuple[int, str], ...]) -> list[tuple[int, str]]:
    total = 0
    out = []
    for weight, text in rows:
        total += weight
        out.append((total, text))
    return out


def heal(changes: Changes, eid: str, amount: int) -> int:
    """Heal up to max HP; returns HP gained."""
    char = changes[eid]
    current, most = hp(char), max_hp(char)
    if current is None or most is None or amount <= 0 or is_dead(char):
        return 0
    gained = min(amount, most - current)
    if gained:
        changes.set(eid, "hp", current + gained)
    return gained


def new_sheet(name: str, scores: dict[str, int], hp_value: int, luck_die: int) -> JSON:
    sheet: JSON = {"name": name, **{a: scores.get(a, 0) for a in ABILITIES}}
    sheet["hp"] = sheet["max_hp"] = max(1, hp_value)
    sheet["luck_die"] = luck_die
    sheet["luck"] = 0
    return sheet


def carried_key(char: JSON, names: tuple[str, ...]) -> str | None:
    """The carried item, as the sheet spells it, that is one of ``names`` (matched without
    case, as the pipeline matches items), or ``None``."""
    held = char.get("items")
    if not isinstance(held, dict):
        return None
    wanted = [n.lower() for n in names]
    for want in wanted:
        for key, count in held.items():
            if isinstance(key, str) and key.lower() == want and type(count) is int and count > 0:
                return key
    return None


def use_item(changes: Changes, eid: str, item: str, times: int = 1) -> None:
    """One of a carried item is used up, or ``times`` of it."""
    count = carries(changes[eid], item)
    if count > 0:
        set_item(changes, eid, item, max(0, count - times))


def set_item(changes: Changes, eid: str, item: str, count: int) -> None:
    """How many of ``item`` they carry from now on."""
    item = carried_key(changes[eid], (item,)) or item
    held = dict(changes[eid].get("items") or {})
    if count:
        held[item] = count
    else:
        held.pop(item, None)
    changes[eid]["items"] = held
    if "." in item:  # a name with a point in it is no path, so the whole map is set
        changes.deltas.append(StateDelta("set", eid, "items", held))
    elif item in held:
        changes.deltas.append(StateDelta("set", eid, f"items.{item}", held[item]))
    else:
        changes.deltas.append(StateDelta("remove", eid, f"items.{item}"))


def carries(char: JSON, item: str) -> int:
    """How many of ``item`` the character carries, matched without case."""
    key = carried_key(char, (item,))
    return char["items"][key] if key is not None else 0


INSPIRED = "inspired"
"""What a leader's words are worth to them: a number for one roll of this fight (D-366)."""


def inspired(char: JSON) -> int:
    value = char.get(INSPIRED)
    return value if type(value) is int else 0
