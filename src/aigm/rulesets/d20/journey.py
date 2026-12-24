"""Journeys by the shift (issue #373, D-097; encounters #460): distance, travel shifts a
day, forced marches, pathfinding, mishaps, and mounts and vehicles.

The pack's ``[journey]`` table holds the numbers and ``[mounts]`` the animals and vehicles;
code knows only the effects. The GM names a destination and its distance once (with a
reason); code keeps the journey on each traveller (``journey``) and moves it a shift at a
time. Each traveller's ``travelled`` counts their shifts of travel that day. With
``encounter`` (die sides), code rolls that die each shift of travel and each night camped
in the wild; at ``encounter_on`` (default 1) or lower the brief says the party meets
something (D-119, D-206).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from aigm.core.delta import SCENE_TARGET
from aigm.core.names import entity_title
from aigm.ruleset import (
    JSON,
    STAYS,
    TRAVELLERS,
    Action,
    IntentError,
    Resolution,
    StateDelta,
    StoryOnly,
)
from aigm.rulesets.d20 import treasure

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm.rulesets.d20 import D20, _Changes

JOURNEY = "journey"
"""``{"to": name, "km": total, "done": km so far, "lost": bool}`` on each traveller, with
``"place"``: the place's ID when the journey heads for a known place (#560)."""
TRAVELLED = "travelled"
"""``{"day": day number, "shifts": shifts travelled that day}``."""
WHO = ("all", "random", "pathfinder")
PROGRESS = ("half", "none")


@dataclass(frozen=True)
class Terrain:
    percent: int = 100
    """The share of a shift's distance covered."""
    path: bool = False
    """A road or clear path: nobody gets lost, so no pathfinding roll."""
    bane: bool = False
    """So hard to cross that pathfinding gets a bane."""


@dataclass(frozen=True)
class Mishap:
    text: str
    progress: str | None = None
    """``half`` or ``none``: the shift's distance."""
    lost: bool = False
    """No progress, and the pathfinder rolls to find the way; a failure loses the next shift."""
    who: str = "all"
    roll: str | None = None
    """A skill each one hit rolls; only failures suffer the rest, and the progress rule
    holds the party up only if someone fails."""
    help: bool = False
    """Those who succeed help the others: failures roll again with a boon."""
    repeat: bool = False
    """Failures take a condition and roll again until free; with every condition, gone."""
    damage: tuple[int, int] | None = None
    """Dice of damage; armor never helps."""
    reduce: dict[str, int] = field(default_factory=dict)
    """Items that take damage off, such as boots."""
    condition: str | None = None
    """A condition, or ``any`` for the first one they lack."""
    unless: str | None = None
    """An item that spares its carrier, such as a cloak."""
    swap: tuple[tuple[str, ...], str] | None = None
    """Carried items (any one of the first) that become the second, such as torn clothes."""
    drop: bool = False
    """One random carried item is dropped or broken."""


@dataclass(frozen=True)
class Journey:
    skill: str
    km: int
    mounted_km: int
    shifts: int
    most: int
    forced: str
    terrain: dict[str, Terrain]
    mishaps: tuple[Mishap, ...]
    map: str | None = None
    spyglass: str | None = None
    encounter: int | None = None
    """Die sides, rolled each shift of travel and each wild camp."""
    encounter_on: int = 1
    """An encounter when the die shows this or lower (D-206)."""


@dataclass(frozen=True)
class Mount:
    riders: int = 0
    carry: int = 0
    pullers: int = 0
    """Animals it needs pulling it (a cart or wagon); 0 for an animal or a boat."""
    trained: bool = False
    """Trained for combat: it can be ridden in a fight (issue #413)."""
    movement: int = 0
    """Its movement in meters, used by its rider in a fight; 0 for the rider's own."""
    hp: int = 0
    """Its HP when foes strike it; 0 for a mount foes can't strike."""


def read(raw: object, skills: dict[str, str], conditions: dict[str, str]) -> Journey | None:
    """The optional ``[journey]`` table."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError("journey must be a table")

    def whole(key: str, low: int = 1) -> int:
        value = raw.get(key)
        if type(value) is not int or value < low:
            raise ValueError(f"journey.{key} must be a whole number of at least {low}")
        return value

    skill = raw.get("skill")
    if skill not in skills:
        raise ValueError("journey.skill must come from the skill list")
    forced = raw.get("forced")
    if forced not in conditions:
        raise ValueError("journey.forced must be a condition")
    shifts, most = whole("shifts"), whole("most")
    if most < shifts:
        raise ValueError("journey.most can't be less than journey.shifts")
    terrain = {}
    for name, row in (raw.get("terrain") or {}).items():
        if not isinstance(row, dict) or set(row) - {"percent", "path", "bane"}:
            raise ValueError(f"journey.terrain.{name} takes percent, path and bane")
        percent = row.get("percent", 100)
        if type(percent) is not int or not 1 <= percent <= 100:
            raise ValueError(f"journey.terrain.{name}.percent must be from 1 to 100")
        terrain[name] = Terrain(percent, row.get("path") is True, row.get("bane") is True)
    if not terrain:
        raise ValueError("journey.terrain needs at least one kind")
    encounter = raw.get("encounter")
    if encounter is not None and (type(encounter) is not int or encounter < 2):
        raise ValueError("journey.encounter must be die sides of at least 2")
    encounter_on = raw.get("encounter_on", 1)
    if type(encounter_on) is not int or not 1 <= encounter_on < (encounter or 2):
        raise ValueError("journey.encounter_on must be from 1 to one less than the die sides")
    rows = raw.get("mishaps")
    if not isinstance(rows, list) or not rows:
        raise ValueError("journey.mishaps needs a list of rows")
    mishaps = tuple(
        _mishap(f"journey.mishaps {n}", r, skills, conditions) for n, r in enumerate(rows, 1)
    )
    return Journey(
        skill=skill,
        km=whole("km"),
        mounted_km=whole("mounted_km"),
        shifts=shifts,
        most=most,
        forced=forced,
        terrain=terrain,
        mishaps=mishaps,
        map=raw.get("map"),
        spyglass=raw.get("spyglass"),
        encounter=encounter,
        encounter_on=encounter_on,
    )


def _mishap(where: str, row: object, skills: dict[str, str], conditions: dict[str, str]) -> Mishap:
    keys = set(Mishap.__dataclass_fields__)
    if not isinstance(row, dict) or set(row) - keys or not isinstance(row.get("text"), str):
        raise ValueError(f"{where}: a row needs text and only these keys: {sorted(keys)}")
    if row.get("progress") not in (None, *PROGRESS):
        raise ValueError(f"{where}: progress must be half or none")
    if row.get("who", "all") not in WHO:
        raise ValueError(f"{where}: who must be one of {', '.join(WHO)}")
    if row.get("roll") is not None and row["roll"] not in skills:
        raise ValueError(f"{where}: roll must be a skill")
    if row.get("condition") not in (None, "any", *conditions):
        raise ValueError(f"{where}: condition must be a condition or any")
    damage = row.get("damage")
    if damage is not None and not (
        isinstance(damage, list)
        and len(damage) == 2
        and all(type(n) is int and n > 0 for n in damage)
    ):
        raise ValueError(f"{where}: damage needs [dice, sides]")
    reduce = row.get("reduce") or {}
    if not isinstance(reduce, dict) or any(type(n) is not int or n < 1 for n in reduce.values()):
        raise ValueError(f"{where}: reduce maps items to whole numbers")
    swap = row.get("swap")
    if swap is not None:
        if not (isinstance(swap, dict) and isinstance(swap.get("to"), str) and swap.get("from")):
            raise ValueError(f"{where}: swap needs from (a list) and to")
        swap = (tuple(swap["from"]), swap["to"])
    if (row.get("help") or row.get("repeat")) and not row.get("roll"):
        raise ValueError(f"{where}: help and repeat need a roll")
    return Mishap(
        text=row["text"].strip(),
        progress=row.get("progress"),
        lost=row.get("lost") is True,
        who=row.get("who", "all"),
        roll=row.get("roll"),
        help=row.get("help") is True,
        repeat=row.get("repeat") is True,
        damage=None if damage is None else (damage[0], damage[1]),
        reduce=dict(reduce),
        condition=row.get("condition"),
        unless=row.get("unless"),
        swap=swap,
        drop=row.get("drop") is True,
    )


def read_mounts(raw: object) -> dict[str, Mount]:
    """The optional ``[mounts]`` table: items that carry riders and load."""
    out = {}
    for name, row in (raw or {}).items():
        keys = {"riders", "carry", "pullers", "trained", "movement", "hp"}
        if not isinstance(row, dict) or set(row) - keys:
            raise ValueError(f"mounts.{name} takes {', '.join(sorted(keys))}")
        if not isinstance(row.get("trained", False), bool) or any(
            type(v) is not int or v < 0 for k, v in row.items() if k != "trained"
        ):
            raise ValueError(f"mounts.{name}: numbers must be whole and not negative")
        out[name] = Mount(**row)
    return out


def _held(char: JSON) -> dict[str, int]:
    items = char.get("items")
    return (
        {k.lower(): n for k, n in items.items() if type(n) is int and n > 0}
        if isinstance(items, dict)
        else {}
    )


def has(char: JSON, item: str | None) -> bool:
    return item is not None and item.lower() in _held(char)


def mount_carry(mounts: dict[str, Mount], char: JSON) -> int:
    """Extra inventory rows from the character's animals and pulled vehicles."""
    held = _held(char)
    animals = sum(held.get(k.lower(), 0) for k, m in mounts.items() if not m.pullers)
    rows = 0
    for name, mount in mounts.items():
        count = held.get(name.lower(), 0)
        if mount.pullers:
            count = min(count, animals // mount.pullers)
        rows += count * mount.carry
    return rows


def _seats(rules: D20, chars: list[JSON]) -> int:
    """Riders the travellers' animals carry (vehicles don't make the party mounted)."""
    return sum(
        m.riders * _held(c).get(k.lower(), 0)
        for c in chars
        for k, m in rules.pack.mounts.items()
        if not m.pullers
    )


def action_specs(rules: D20) -> list[JSON]:
    rule = rules.pack.journey
    if rule is None:
        return []
    return [
        {
            "description": "Travel on for one shift outside a fight (the party goes together). "
            "Start a journey by naming where to and how far it is in km, judged from the map "
            "or the story, with a reason; later shifts of the same journey need only the "
            "terrain. A long journey to a far part of the world can instead be a cut in the "
            "story with pass_time. Code rolls for random encounters on the way.",
            "properties": {
                "kind": {"const": "travel"},
                "params": {
                    "properties": {
                        "to": {"type": "string", "description": "Where they are headed."},
                        "km": {"type": "integer", "description": "The whole distance."},
                        "reason": {"type": "string", "description": "Why it is that far."},
                        "terrain": {"enum": list(rule.terrain)},
                        "mounted": {"type": "boolean", "description": "Riding."},
                        "forced": {
                            "type": "boolean",
                            "description": "The player asks to push on past the day's normal "
                            "travel (a forced march).",
                        },
                        "pathfinder": {
                            "type": "string",
                            "description": "Which traveller leads the way.",
                        },
                        "long_stop": {
                            "type": "boolean",
                            "description": "A long stop on the road this shift.",
                        },
                        "called": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "IDs of companions who stay here as they were told "
                            "(stays) and whom the player now tells to come along.",
                        },
                        "staying": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "IDs of companions the player now tells to wait "
                            "here or go home instead of making this journey.",
                        },
                    },
                    "required": ["terrain"],
                },
            },
        }
    ]


def _place(state: JSON, to: str) -> str | None:
    """The known place a journey heads for: its ID, or a place named so (any case)."""
    places = {e: c for e, c in state["entities"].items() if c.get("kind") == "place"}
    if to in places:
        return to
    wanted = to.casefold()
    for eid, char in places.items():
        if any(str(char.get(k) or "").casefold() == wanted for k in ("name", "label")):
            return eid
    return None


def _short_walk(
    changes: _Changes, state: JSON, place: str | None, party: list[str], name: str
) -> Resolution | None:
    """A walk to another place inside the party's own site is no journey (#842): code moves
    the party there with no shift of travel, game time or encounter roll."""
    here = (state.get("scene") or {}).get("location")
    site = _site(state, here)
    if place is None or place == here or site is None or _site(state, place) != site:
        return None
    _arrive(changes, state, place, party)
    there, town = changes.name(place), changes.name(site)
    return Resolution(
        True,
        f"{name} walks to {there}, inside {town}: no journey",
        changes.deltas,
        {"km": 0, "slip": [], TRAVELLERS: party},
    )


def _keep_orders(changes: _Changes, state: JSON, party: list[str], staying: object) -> None:
    """Whoever sets out is no longer told to stay, and those told so now wait here (D-282)."""
    for eid in party:
        if changes[eid].get(STAYS) is not None:
            changes.set(eid, STAYS, None)
    here = (state.get("scene") or {}).get("location")
    for eid in state["scene"].get("present", []) if here else []:
        told = isinstance(staying, list) and eid in staying and eid not in party
        if told and changes[eid].get("companion") is True:
            changes.set(eid, STAYS, here)


def _arrive(changes: _Changes, state: JSON, place: str, party: list[str]) -> None:
    """Code moves the travellers to ``place`` and leaves everyone else behind (#560)."""
    changes.deltas.append(StateDelta("set", SCENE_TARGET, "location", place))
    for eid in state["scene"].get("present", []):
        if eid not in party and eid not in (state.get("party") or []):
            changes.deltas.append(StateDelta("remove", SCENE_TARGET, "present", eid))


def travellers(state: JSON, actor: str, called: object = None, staying: object = None) -> list[str]:
    """Who makes the journey (D-282): not a companion told to stay, unless ``called`` along,
    nor one told just now, in ``staying``."""
    chars, here = state["entities"], state.get("scene", {}).get("present", [])
    party = [*(state.get("party") or [actor])]
    along = called if isinstance(called, list) else []
    behind = staying if isinstance(staying, list) else []
    party += [
        e
        for e in here
        if chars[e].get("companion") is True
        and e not in behind
        and (e in along or not chars[e].get(STAYS))
    ]
    return [
        e
        for e in dict.fromkeys([actor, *party])
        if e == actor or (e in here and not chars[e].get("dead"))
    ]


def travel(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    from aigm.rulesets.d20 import DAY, SHIFT, _Changes, roll_under

    rule = rules.pack.journey
    if rule is None:
        raise IntentError("this rules pack has no journey rules")
    rules._outside_fight(action, state)
    params, actor = action.params, action.actor
    changes = _Changes(state)
    party = travellers(state, actor, params.get("called"), params.get("staying"))
    names = {e: changes.name(e) for e in party}
    for eid in party:
        if changes[eid].get("hp", 1) <= 0:
            raise IntentError(f"{names[eid]} can't travel at 0 HP")
    terrain = rule.terrain.get(params.get("terrain"))
    if terrain is None:
        raise IntentError(f"name the terrain: {', '.join(rule.terrain)}")
    trip = changes[actor].get(JOURNEY)
    if params.get("km") is not None or params.get("to") is not None:
        km = _mapped_km(action.route) or params.get("km")  # the map's distance first (D-217)
        if type(km) is not int or km < 1 or not str(params.get("to") or "").strip():
            raise StoryOnly("a new journey needs where to and its distance in km")
        to = str(params["to"]).strip()
        place = _place(state, to)
        walk = None if trip else _short_walk(changes, state, place, party, names[actor])
        if walk is not None:  # under way, the scene's place is where the journey began
            for eid in party:  # a load too heavy still holds them (Codex on PR 894)
                if (stuck := rules._laden(eid, state, dice)) is not None:
                    return stuck
            _keep_orders(changes, state, party, params.get("staying"))
            return walk
        trip = {"to": changes.name(place) if place else to, "km": km, "done": 0, "lost": False}
        if place:
            trip["place"] = place  # where code moves the party on arrival (#560)
        start = f"{names[actor]} sets out for {trip['to']}, {km} km away ({_why(params)})"
    elif not trip:
        raise StoryOnly("name where the journey goes and how far it is")
    else:
        start = f"The journey to {trip['to']} goes on"
    day = changes.clock // DAY
    counts = {}
    for eid in party:
        count = changes[eid].get(TRAVELLED) or {}
        counts[eid] = count.get("shifts", 0) if count.get("day") == day else 0
    top = max(counts.values())
    forced = top >= rule.shifts
    if top >= rule.most:
        raise IntentError(f"nobody can travel more than {rule.most} shifts in one day")
    if forced and not params.get("forced"):
        raise IntentError(
            f"the party has travelled {top} shifts today: a forced march needs the player's say"
        )
    if forced:
        worn = [names[e] for e in party if rule.forced in (changes[e].get("conditions") or [])]
        if worn:
            raise IntentError(f"{', '.join(worn)} is too {rule.forced} for a forced march")
    mounted = params.get("mounted") is True
    if mounted and _seats(rules, [changes[e] for e in party]) < len(party):
        raise IntentError("there aren't enough mounts to carry everyone")
    for eid in party:
        if (stuck := rules._laden(eid, state, dice)) is not None:
            return stuck
    _keep_orders(changes, state, party, params.get("staying"))
    lines = [start]
    slip: list[list[str]] = []
    for eid in party:  # nobody marches with a weapon drawn
        char = changes[eid]
        if rules._weapon(char):
            changes.set(eid, "at_hand", [*(char.get("at_hand") or []), char["weapon"]])
            changes.set(eid, "weapon", None)
        changes.set(eid, TRAVELLED, {"day": day, "shifts": counts[eid] + 1})
        if forced:
            changes.set(eid, "conditions", [*(char.get("conditions") or []), rule.forced])
    if forced:
        lines.append(f"A forced march: everyone becomes {rule.forced}")
    km = rule.mounted_km if mounted else rule.km
    km = km * terrain.percent // 100
    if params.get("long_stop"):
        km //= 2
        lines.append("A long stop halves the distance")
    guide = params.get("pathfinder")
    if guide not in party:  # a ferryman or a local who points the way stays behind (#874)
        guide = actor
    gname, gchar = names[guide], changes[guide]
    mapped = bool(state.get("has_map"))
    mishap, guided, shown = None, None, 0
    if trip.get("lost"):
        km = 0
        roll = guided = _guide_roll(
            rules, gchar, gname, rule, terrain, dice, slip, roll_under, mapped, changes.found
        )
        shown = len(slip)
        trip = {**trip, "lost": not roll.success}
        lines.append(f"Still lost: {gname} {'finds' if roll.success else 'does not find'} the way")
    elif not terrain.path:
        roll = guided = _guide_roll(
            rules, gchar, gname, rule, terrain, dice, slip, roll_under, mapped, changes.found
        )
        shown = len(slip)
        if roll.natural == 1:
            km *= 2
            lines.append(f"{gname} finds a shortcut: twice the distance")
        elif not roll.success:
            (n,) = dice.roll(1, len(rule.mishaps), label="journey mishap")
            mishap = rule.mishaps[n - 1]
            lines.append(f"{gname} fails to find the way. Mishap: {mishap.text}")
            km, trip = _mishap_effects(
                rules, changes, party, guide, mishap, km, trip, dice, lines, slip, mapped
            )
    trip = {**trip, "done": trip["done"] + km}
    details: JSON = {"slip": slip, "km": km, TRAVELLERS: party}
    if guided is not None:  # the dice panel's card for the pathfinding roll
        details.update(
            skill=rule.skill,
            test_label=f"{rule.skill} to find the way",
            roll=guided.kept,
            target=guided.target,
            dice=list(guided.dice),
            boons=[r for kind, r in slip[:shown] if kind == "Boon"],
            banes=list(guided.banes),
            natural=guided.natural,
        )
    if trip["done"] >= trip["km"]:
        lines.append(f"They reach {trip['to']}")
        details["arrived"] = trip["to"]
        if (place := trip.get("place")) and place != state["scene"].get("location"):
            _arrive(changes, state, place, party)
        trip = None
    else:
        lines.append(f"{km} km covered, {trip['km'] - trip['done']} km to go")
    for eid in party:
        changes.set(eid, JOURNEY, trip)
    details.update(rules._elapse(state, changes, SHIFT, dice, actor))
    if met := encounter(rules, dice, slip, "on the way"):
        lines.append(met)
        details["encounter"] = True
    success = guided.success if guided is not None else True  # the card shows the roll
    return Resolution(
        success, ". ".join(line.rstrip(".") for line in lines), changes.deltas, details
    )


KM_PER = {"km": 1.0, "miles": 1.609344}
"""Map units a journey's length can be read in."""


def _mapped_km(route: JSON | None) -> int | None:
    """The overland length of the way the setting's map gives, in whole km, or ``None``."""
    land = (route or {}).get("land")
    factor = KM_PER.get(str((route or {}).get("unit", "")).lower())
    if not isinstance(land, dict) or factor is None:
        return None
    return max(1, round(land["length"] * factor))


def encounter(rules: D20, dice: Dice, slip: list[list[str]], when: str) -> str | None:
    """Roll the pack's encounter die (D-119, D-206); at ``encounter_on`` or lower, the brief
    line that says the party meets something. The setting's table, if any, says what."""
    rule = rules.pack.journey
    if rule is None or rule.encounter is None:
        return None
    (n,) = dice.roll(1, rule.encounter, label="random encounter")
    slip.append(["Encounter die", f"{n} on d{rule.encounter}"])
    if n > rule.encounter_on:
        return None
    return (
        f"A random encounter {when}: the GM brings in someone or something the party meets, "
        "chosen to fit the place from the setting and the bestiary (a traveller, a beast, "
        "a monster or a strange sight; not always a fight)"
    )


def _why(params: JSON) -> str:
    reason = str(params.get("reason") or "").strip()
    if not reason:
        raise IntentError("say why the journey is that far")
    return reason


def _guide_roll(rules, char, name, rule, terrain, dice, slip, roll_under, mapped=False, found=None):  # noqa: ANN001, ANN202, E501
    """The pathfinder's roll. ``mapped``: the setting's map counts as the party's (D-129)."""
    boons, banes = [], []
    if rule.map and not mapped and not has(char, rule.map):
        banes.append(f"no {rule.map}")
    if rule.spyglass and has(char, rule.spyglass):
        boons.append(rule.spyglass)
    boons += treasure.item_boons(char, rule.skill, found or {})  # D-137
    if terrain.bane:
        banes.append("hard terrain")
    attribute, chance = rules._target(char, rule.skill, name)
    banes += rules._condition_banes(char, attribute, rule.skill)
    roll = roll_under(chance, boons, banes, dice, f"{name} {rule.skill} to find the way")
    slip += [["Boon", b] for b in boons] + [["Bane", b] for b in banes]
    slip.append([name, f"{rule.skill} {roll.kept} against {chance}"])
    return roll


def _mishap_effects(  # noqa: PLR0912, PLR0913
    rules: D20,
    changes: _Changes,
    party: list[str],
    guide: str,
    row: Mishap,
    km: int,
    trip: JSON,
    dice: Dice,
    lines: list[str],
    slip: list[list[str]],
    mapped: bool = False,
) -> tuple[int, JSON]:
    from aigm.rulesets.d20 import roll_under

    rule = rules.pack.journey
    assert rule is not None
    if row.lost:
        km = 0
        roll = _guide_roll(
            rules,
            changes[guide],
            changes.name(guide),
            rule,
            Terrain(),
            dice,
            slip,
            roll_under,
            mapped,
            changes.found,
        )
        if not roll.success:
            trip = {**trip, "lost": True}
            lines.append(f"{changes.name(guide)} can't find the way again yet")
    if row.who == "random":
        (n,) = dice.roll(1, len(party), label="who the mishap strikes")
        hit = [party[n - 1]]
    elif row.who == "pathfinder":
        hit = [guide]
    else:
        hit = list(party)
    hit = [e for e in hit if not has(changes[e], row.unless)]
    if row.roll:
        hit = _rolls(rules, changes, hit, row, dice, lines, slip)
    if row.roll is None or hit:  # with a roll, only a failure holds the party up
        km = km // 2 if row.progress == "half" else 0 if row.progress == "none" else km
    harm: list[JSON] = []
    for eid in hit:
        char, name = changes[eid], changes.name(eid)
        if row.damage:
            damage = sum(dice.roll(*row.damage, label=f"{name} mishap damage"))
            damage = max(0, damage - sum(n for k, n in row.reduce.items() if has(char, k)))
            rules._hurt(changes, eid, damage, True, True, harm)
            lines.append(f"{name} takes {damage} damage")
        if row.condition:
            _condition(rules, changes, eid, row.condition, lines)
        if row.swap:
            items = dict(char.get("items") or {})
            old = next((k for k in items if k.lower() in {f.lower() for f in row.swap[0]}), None)
            if old is not None:
                items[old] -= 1
                items[row.swap[1]] = items.get(row.swap[1], 0) + 1
                changes.set(eid, "items", {k: n for k, n in items.items() if n > 0})
                lines.append(f"{name}'s {old} becomes {row.swap[1]}")
        if row.drop:
            items = dict(char.get("items") or {})
            names = sorted(k for k, n in items.items() if n > 0)
            if names:
                (n,) = dice.roll(1, len(names), label=f"{name} item lost")
                items[names[n - 1]] -= 1
                changes.set(eid, "items", {k: c for k, c in items.items() if c > 0})
                lines.append(f"{name} loses one {names[n - 1]}")
    return km, trip


def _condition(rules: D20, changes: _Changes, eid: str, which: str, lines: list[str]) -> bool:
    """Add a condition (``any``: the first one they lack). False when they have them all."""
    has_now = list(changes[eid].get("conditions") or [])
    new = (
        next((c for c in rules.pack.conditions if c not in has_now), None)
        if which == "any"
        else which
    )
    if new is None or new in has_now:
        return new is not None
    changes.set(eid, "conditions", [*has_now, new])
    lines.append(f"{changes.name(eid)} becomes {new}")
    return True


def _rolls(
    rules: D20,
    changes: _Changes,
    hit: list[str],
    row: Mishap,
    dice: Dice,
    lines: list[str],
    slip: list[list[str]],
) -> list[str]:
    """Each one hit rolls the row's skill; those who fail are returned. With ``help``, once
    someone gets through the others roll again with a boon; with ``repeat``, a failure takes
    a condition and rolls again until free, and one who already has every condition is gone
    (nothing more is returned then)."""
    from aigm.rulesets.d20 import roll_under

    skill = row.roll
    assert skill is not None

    def roll(eid: str, helped: bool) -> bool:
        name = changes.name(eid)
        attribute, chance = rules._target(changes[eid], skill, name)
        banes = rules._condition_banes(changes[eid], attribute, skill)
        boons = ["help"] if helped else []
        boons += treasure.item_boons(changes[eid], skill, changes.found)  # D-137
        result = roll_under(chance, boons, banes, dice, f"{name} {skill} against the mishap")
        slip.append([name, f"{skill} {result.kept} against {chance}"])
        return result.success

    failed = [e for e in hit if not roll(e, False)]
    freed = len(failed) < len(hit)
    if row.help and freed and failed:
        lines.append("Those who got through help the others")
        failed = [e for e in failed if not roll(e, True)]
    if not row.repeat:
        return failed
    for eid in failed:
        while True:
            if not _condition(rules, changes, eid, "any", lines):
                changes.set(eid, "dead", True)
                lines.append(f"{changes.name(eid)} is lost for good")
                break
            if roll(eid, freed):
                break
    return []


def _site(state: JSON, place: object) -> str | None:
    """The location-scale place ``place`` is or lies inside, if it sits on the map."""
    seen: set[str] = set()
    ents = state["entities"]
    while isinstance(place, str) and place not in seen and place in ents:
        seen.add(place)
        row = ents[place]
        if row.get("kind") != "place":
            return None
        if row.get("scale") == "location":
            return place if "position" in row else None
        place = row.get("inside")
    return None


def far_off(rules: D20, before: JSON, state: JSON, to: str) -> str | None:
    """Why the party can't simply arrive at ``to`` (#822): it is another site on the map,
    and no game time passed this turn, so neither a journey nor a cut in the story with
    passing time brought them. Only with the pack's journey rules."""
    if rules.pack.journey is None or state.get("clock", 0) != before.get("clock", 0):
        return None
    here = _site(state, (state.get("scene") or {}).get("location"))
    there = _site(state, to)
    if here is None or there is None or here == there:
        return None
    name = entity_title(state["entities"][there]) or there
    return f"{name} is another site on the map: getting there is a journey (travel)"
