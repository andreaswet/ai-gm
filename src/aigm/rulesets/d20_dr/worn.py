"""What a d20_dr character wears, holds and carries, for the Inventory page (D-250).

Three places on the body: a hat on the head, clothes or armor on the chest, a weapon in
hand. Moving a thing rolls no dice. In a fight only a weapon or a hat can change, and that
is the character's action; armor, gifts and things left behind wait until it is over.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from aigm import goods
from aigm.core.names import entity_title
from aigm.ruleset import (
    ITEM_WEAR,
    JSON,
    Action,
    Bar,
    Button,
    Foe,
    GearFact,
    GearItem,
    GearPage,
    GearPlace,
    IntentError,
    Resolution,
)
from aigm.rulesets.d20_dr import fight, panel, sheet
from aigm.rulesets.d20_dr.gear import Armor, Hat, Weapon
from aigm.rulesets.d20_dr.rolls import Roll

if TYPE_CHECKING:
    from aigm.rulesets.d20_dr import D20DR
    from aigm.rulesets.d20_dr.pack import RulesPack
    from aigm.rulesets.d20_dr.sheet import Changes

FIELDS = {"head": "hat", "chest": "armor_item", "hand": "weapon"}
"""The sheet's field for each place on the body."""
GROUPS = ("Weapons", "Clothing", "Relics", "Gear")
_SAID = re.compile(
    r"\btier \d|\bDR [+-]\d|-d?\d+ damage|\breload \d|\d' reach|\btwo-handed", re.IGNORECASE
)
"""A sentence of the rules that only says a number the page shows beside it."""

Known = Weapon | Armor | Hat


def _find(pack: RulesPack, name: str) -> tuple[str, Known] | None:
    """Where a thing is worn or held, and its rules, if it is worn or held at all."""
    for place, table in (
        ("hand", pack.gear.weapons),
        ("chest", pack.gear.armor),
        ("head", pack.gear.hats),
    ):
        found = next((g for n, g in table.items() if n.lower() == name.lower()), None)
        if found is not None:
            return place, found
    return None


LOADED = 99
"""How ready a loaded gun is, above any number of reload actions."""


def _notes(char: JSON, item: str) -> list[int]:
    """What is kept about the things of one name in the pack, a number for each that isn't as
    new: the tier damaged armor has left, so that changing clothes repairs nothing, and the
    reload actions done on a gun, or ``LOADED``."""
    kept = char.get(ITEM_WEAR) or {}
    return next((list(n) for k, n in kept.items() if k.lower() == item.lower()), [])


def _best(char: JSON, item: str) -> int | None:
    """The armor's note when one is put on: ``None`` for a whole one, else the least damaged."""
    notes = _notes(char, item)
    return max(notes) if notes and len(notes) >= sheet.carries(char, item) else None


# --- what the page shows ----------------------------------------------------------------


def _average(roll: Roll) -> float:
    return roll.count * (roll.sides + 1) / 2 + roll.bonus


def _damage(roll: Roll, now: Roll | None, label: str = "Damage") -> GearFact:
    if now is None:
        return GearFact(label, str(roll))
    mine, other = _average(roll), _average(now)
    return GearFact(label, str(roll), (mine > other) - (mine < other), str(now))


def _weapon(rules: D20DR, char: JSON, gear: Weapon, held: bool) -> GearItem:
    pack = rules.pack
    now = None if held else fight.weapon_in_hand(pack, char)
    facts = [_damage(gear.damage, None if held else now.damage if now else pack.unarmed)]
    if gear.close is not None:
        facts.append(GearFact("Up close", str(gear.close)))
    if gear.range:
        facts.append(GearFact("Range", f"{gear.range} feet"))
    if gear.throw is not None and gear.throw.range:
        facts.append(GearFact("Thrown", f"{gear.throw.range} feet"))
    if gear.reach:
        facts.append(GearFact("Reach", "Long"))
    if gear.gun:
        actions = "1 action" if gear.reload == 1 else f"{gear.reload} actions"
        facts.append(GearFact("Reload", actions))
        facts.append(
            GearFact(pack.gear.shot.capitalize(), str(sheet.carries(char, pack.gear.shot)))
        )
    state = ""
    if held and gear.gun and gear.name not in (char.get("loaded") or ()):
        state = "Not loaded"
    kind = "Gun" if gear.gun else "Ranged weapon" if gear.ranged else "Weapon"
    return GearItem(
        gear.name,
        kind=f"{kind}, two hands" if gear.two_handed else kind,
        stat=str(gear.damage),
        state=state,
        facts=(*facts, *_price(gear.price)),
        text=_rest(gear.text),
    )


def _harder(label: str, dr: int, now: int | None) -> GearFact | None:
    if not dr and not now:
        return None
    value = f"{dr} harder" if dr else "Free"
    if now is None:
        return GearFact(label, value)
    return GearFact(label, value, (dr < now) - (dr > now), f"{now} harder" if now else "free")


def _armor(rules: D20DR, char: JSON, gear: Armor, worn: bool) -> GearItem:
    now = None if worn else fight.worn_armor(rules.pack, char)
    other, best = fight.tier(char), _best(char, gear.name)
    tier = other if worn else gear.tier if best is None else best
    damaged = int(tier < gear.tier) if worn else len(_notes(char, gear.name))
    all_of_it = worn or damaged >= sheet.carries(char, gear.name)
    die = fight.ARMOR_DIE

    def shown(level: int) -> str:
        return f"d{die[level]} off each hit" if die[level] else "None"

    protects = GearFact("Protection", shown(tier))
    if not worn:
        protects = GearFact(
            "Protection", shown(tier), (tier > other) - (tier < other), shown(other).lower()
        )
    agility = (gear.agility_dr, now.agility_dr if now else 0)
    defence = tuple(
        a.agility_dr if a.defence_dr is None else a.defence_dr for a in (gear, now) if a
    )
    rows = (
        _harder("Agility tests", agility[0], None if worn else agility[1]),
        _harder("Defending", defence[0], None if worn else (*defence, 0)[1]),
    )
    return GearItem(
        gear.name,
        kind="Armor" if gear.tier else "Clothes",
        stat=f"−d{die[tier]}" if die[tier] else "",
        state="" if not damaged else "Damaged" if all_of_it else f"{damaged} damaged",
        facts=(protects, *(r for r in rows if r), *_price(gear.price)),
        text=_rest(gear.text),
    )


def _hat(rules: D20DR, char: JSON, gear: Hat, worn: bool) -> GearItem:
    now = None if worn else fight.worn_hat(rules.pack, char)
    facts = []
    if gear.soak or (now and now.soak):
        other = now.soak if now else 0
        value = f"{gear.soak} off each hit" if gear.soak else "None"
        than = f"{other} off each hit" if other else "none"
        better = 0 if worn else (gear.soak > other) - (gear.soak < other)
        facts.append(GearFact("Protection", value, better, "" if worn else than))
    broken = worn and char.get("hat_broken") is True
    return GearItem(
        gear.name,
        kind="Hat",
        stat=f"−{gear.soak}" if gear.soak else "",
        state="Broken" if broken else "",
        facts=(*facts, *_price(gear.price)),
        text=_rest(gear.text),
    )


def _price(price: int) -> tuple[GearFact, ...]:
    return (GearFact("Price", f"{price} silver"),) if price else ()


def _rest(text: str) -> str:
    """The rules' words without the sentences that only say a number shown beside them."""
    return " ".join(s for s in re.split(r"(?<=\.)\s+", text) if s and not _SAID.search(s))


def _thing(rules: D20DR, char: JSON, name: str, worn: bool = False) -> GearItem:
    """A thing without its count, group and moves."""
    pack = rules.pack
    found = _find(pack, name)
    if found is not None:
        gear = found[1]
        if isinstance(gear, Weapon):
            return _weapon(rules, char, gear, worn)
        return (_armor if isinstance(gear, Armor) else _hat)(rules, char, gear, worn)
    relics = pack.magic.relics if pack.magic is not None else {}
    relic = next((r for n, r in relics.items() if n.lower() == name.lower()), None)
    if relic is not None:
        return GearItem(name, kind="Relic", text=relic.text)
    return GearItem(name, text=pack.creation.told(name))


def _group(rules: D20DR, item: GearItem) -> str:
    found = _find(rules.pack, item.name)
    if found is not None:
        return GROUPS[0] if found[0] == "hand" else GROUPS[1]
    return GROUPS[2] if item.kind == "Relic" else GROUPS[3]


def page(rules: D20DR, actor: str, state: JSON) -> GearPage:
    char = state["entities"][actor]
    clock = int(state.get("clock", 0))
    body = []
    for place, empty in (
        ("head", "No hat"),
        ("chest", "No armor"),
        ("hand", f"Bare hands {rules.pack.unarmed}"),
    ):
        name = char.get(FIELDS[place])
        item = _thing(rules, char, name, worn=True) if isinstance(name, str) and name else None
        if item is not None:
            item = _with(item, moves=(_off(rules, actor, place, item, state),))
        body.append(GearPlace(place, item, empty))
    held = char.get("items")
    pack = []
    for name, count in held.items() if isinstance(held, dict) else ():
        if type(count) is int and count > 0:
            item = _thing(rules, char, name)
            moves = _moves(rules, actor, item, state)
            pack.append(_with(item, count=count, group=_group(rules, item), moves=moves))
    pack.sort(key=lambda i: (GROUPS.index(i.group), i.name.lower()))
    count, ease = fight.load(rules.pack, char, clock)
    most = ease * rules.pack.carry.most_times
    dr = rules.pack.carry.over_dr
    over = f"Strength, Agility and defence tests are {dr} harder"
    note = over if count > ease else f"{ease} with ease"
    return GearPage(tuple(body), tuple(pack), Bar("Carrying", count, most), ease, note)


def _with(item: GearItem, **changes: object) -> GearItem:
    return GearItem(**{**item.__dict__, **changes})


def _barred(rules: D20DR, actor: str, state: JSON, *, quick: bool = False) -> str:
    """Why nothing can be moved now, if so. A ``quick`` move is one for a fight too."""
    if (reason := rules.cannot_act(Action("gear", actor, {}), state)) is not None:
        return reason
    fighting = state.get("fight")
    return "Not during a fight" if fighting and not (quick and panel.person_fight(state)) else ""


def _off(rules: D20DR, actor: str, place: str, item: GearItem, state: JSON) -> Button:
    label = "Put away" if place == "hand" else "Take off"
    barred = _barred(rules, actor, state, quick=place != "chest")
    if place == "head" and item.state:
        return Button("gear:toss:head", "Throw away", not barred, barred)
    return Button(f"gear:stow:{place}", label, not barred, barred)


def _moves(rules: D20DR, actor: str, item: GearItem, state: JSON) -> tuple[Button, ...]:
    chars, moves = state["entities"], []
    never = _barred(rules, actor, state)
    found = _find(rules.pack, item.name)
    if found is not None:
        barred = _barred(rules, actor, state, quick=found[0] != "chest")
        label = "Take in hand" if found[0] == "hand" else "Put on"
        moves.append(Button(f"gear:wear:{item.name}", label, not barred, barred))
    others = [e for e in panel.party_here(state, actor) if e != actor and e in chars]
    if others:
        clock = int(state.get("clock", 0))
        awake = [e for e in others if sheet.awake(chars[e], clock)]
        able, full = [], []
        for eid in awake:
            room = _room(rules, chars[eid], item.name, clock) > 0
            (able if room else full).append((eid, entity_title(chars[eid]) or eid))
        why = f"{' and '.join(n for _, n in full)} can carry no more" if full and able else ""
        barred = never or ("" if able else "No one here can carry more")
        give = Button(f"gear:give:{item.name}", "Give", not barred, barred or why, tuple(able))
        moves.append(give)
    somewhere = (state.get("scene") or {}).get("location") in chars
    barred = never or ("" if somewhere else "Nowhere to drop it")
    moves.append(Button(f"gear:drop:{item.name}", "Drop", not barred, barred))
    return tuple(moves)


def _room(rules: D20DR, char: JSON, name: str, clock: int) -> int:
    """How many more of a thing the character can carry, up to the rules' limit."""
    gear = rules.pack.gear
    if name.lower() in {n.lower() for n in (*gear.hats, *gear.armor, gear.shot)}:
        return 99
    count, ease = fight.load(rules.pack, char, clock)
    return ease * rules.pack.carry.most_times - count


# --- what a button does -----------------------------------------------------------------


def press(rules: D20DR, actor: str, button: str, option: str | None, state: JSON) -> Action:
    shown = page(rules, actor, state)
    things = (*(p.item for p in shown.body if p.item), *shown.pack)
    pressed = next((m for t in things for m in t.moves if m.id == button), None)
    if pressed is None:
        raise IntentError("That is no longer there")
    if not pressed.enabled:
        raise IntentError(pressed.reason)
    if pressed.options and option not in dict(pressed.options):
        raise IntentError("They are no longer there to take it")
    _, move, what = button.split(":", 2)
    params: JSON = {"move": move, "item": what}
    if option is not None and pressed.options:
        params["to"] = option
    return Action("gear", actor, params, tuple(Foe(f) for f in panel.foes_up(rules, state)))


def _add(changes: Changes, eid: str, item: str, count: int = 1) -> None:
    held = dict(changes[eid].get("items") or {})
    key = sheet.carried_key(changes[eid], (item,)) or item
    held[key] = held.get(key, 0) + count
    changes.set(eid, "items", held)


def _bare(rules: D20DR, changes: Changes, eid: str, place: str) -> str:
    """Empty a place on the body into the pack. Returns what happened to what was there."""
    char = changes[eid]
    name = char.get(FIELDS[place])
    if not isinstance(name, str) or not name:
        return ""
    if place == "head" and char.get("hat_broken") is True:
        changes.set(eid, "hat_broken", False)
        changes.set(eid, "hat", None)
        return f"{name} thrown away"
    changes.set(eid, FIELDS[place], None)
    _add(changes, eid, name)
    if place == "chest":
        armor, left = rules.pack.gear.armor.get(name), fight.tier(char)
        if armor is not None and left < armor.tier:
            _keep(changes, eid, name, [*_notes(char, name), left])
        changes.set(eid, "armor", 0)
    if place == "hand":
        _lay_by(changes, eid, name)
    return f"{name} put away"


def _keep(changes: Changes, eid: str, item: str, notes: list[int]) -> None:
    """Keep the notes about the carried things of one name."""
    old = changes[eid].get(ITEM_WEAR) or {}
    kept = {k: n for k, n in old.items() if k.lower() != item.lower()}
    if notes:
        kept[sheet.carried_key(changes[eid], (item,)) or item] = notes
    if kept != old:
        changes.set(eid, ITEM_WEAR, kept)


def readied(char: JSON, gun: str) -> tuple[int, dict[str, JSON | list[str]]]:
    """How ready a gun in hand is, as its note once it is out of hand, and what its owner's
    sheet says without it."""
    loaded, steps = list(char.get("loaded") or ()), dict(char.get("reloading") or {})
    ready = LOADED if gun in loaded else steps.get(gun, 0)
    left = {
        "loaded": [g for g in loaded if g != gun],
        "reloading": {g: n for g, n in steps.items() if g != gun},
    }
    return ready, left if ready else {}


def spares(char: JSON, gun: str) -> tuple[int, int]:
    """How many more guns like the one in hand are in the pack: loaded ones, and the rest."""
    loaded = _notes(char, gun).count(LOADED)
    return loaded, max(0, sheet.carries(char, gun) - loaded)


def shot_left(pack: RulesPack, char: JSON) -> int:
    """The shot a character has to load with: what they carry, less what their loaded guns
    will use when fired."""
    packed = char.get(ITEM_WEAR) or {}
    guns = [n for n in packed if (gun := pack.gear.weapons.get(n)) is not None and gun.gun]
    ready = len(char.get("loaded") or ()) + sum(_notes(char, n).count(LOADED) for n in guns)
    return max(0, sheet.carries(char, pack.gear.shot) - ready)


def load_spare(changes: Changes, eid: str, gun: str, needed: int) -> int:
    """One step of reloading a gun like the one in hand, the one nearest to ready. Returns the
    steps done on it."""
    notes = _notes(changes[eid], gun)
    begun = [n for n in notes if n != LOADED]
    done = max(begun, default=0) + 1
    if begun:
        notes.remove(max(begun))
    _keep(changes, eid, gun, [*notes, LOADED if done >= needed else done])
    return done


def _lay_by(changes: Changes, eid: str, gun: str) -> None:
    """A gun is in the pack, and how ready it is goes from its owner to the gun."""
    char = changes[eid]
    ready, left = readied(char, gun)
    if ready:
        for field, value in left.items():
            changes.set(eid, field, value)
        _keep(changes, eid, gun, [*_notes(char, gun), ready])


def wear(rules: D20DR, changes: Changes, eid: str, asked: str) -> Resolution:
    """Put on or take in hand a carried thing; what was there goes back to the pack."""
    who = changes.name(eid)
    key = sheet.carried_key(changes[eid], (asked,))
    found = _find(rules.pack, key or "")
    if key is None or found is None:
        return Resolution(False, f"{who} carries nothing called {asked!r} to wear or wield")
    place, gear = found
    notes = _notes(changes[eid], key)
    note = _best(changes[eid], key) if place == "chest" else max(notes, default=None)
    sheet.use_item(changes, eid, key)
    if note is not None:
        notes.remove(note)
        _keep(changes, eid, key, notes)
    before = _bare(rules, changes, eid, place)
    changes.set(eid, FIELDS[place], gear.name)
    if isinstance(gear, Armor):
        changes.set(eid, "armor", gear.tier if note is None else note)
    elif note == LOADED:
        changes.set(eid, "loaded", [*(changes[eid].get("loaded") or ()), gear.name])
    elif note is not None:
        changes.set(eid, "reloading", {gear.name: note})
    now = f"{gear.name} in hand" if place == "hand" else f"{gear.name} on"
    said = {"done": ". ".join(p for p in (now, before) if p) + "."}
    verb = "takes the {} in hand" if place == "hand" else "puts on the {}"
    return Resolution(True, f"{who} {verb.format(gear.name)}", deltas=changes.deltas, details=said)


def move(rules: D20DR, action: Action, state: JSON, changes: Changes) -> Resolution:
    """Do what a ``gear:`` button says. ``count`` is how many to give or leave."""
    eid, params = action.actor, action.params
    who, what = changes.name(eid), str(params.get("item", ""))
    kind = params.get("move")
    if kind == "wear":
        return wear(rules, changes, eid, what)
    if kind in ("stow", "toss"):
        done = _bare(rules, changes, eid, what)
        return Resolution(bool(done), f"{who}: {done}", changes.deltas, {"done": f"{done}."})
    count = params.get("count", 1)
    held = sheet.carries(changes[eid], what)
    if type(count) is not int or not 1 <= count <= held:
        return Resolution(False, f"{who} carries {held} of {what}")
    said = what if count == 1 else f"{count} {what}"
    to = params["to"] if kind == "give" else state["scene"]["location"]
    if kind == "give" and count > (room := _room(rules, changes[to], what, changes.clock)):
        return Resolution(False, f"{changes.name(to)} can carry only {room} more")
    if changes[eid].get("weapon") != what:
        _lay_by(changes, eid, what)  # campaigns from before D-250 kept it with the owner
    ours, theirs = goods.goods(changes[eid]), goods.goods(changes[to])
    goods.hand_over(ours, theirs, what, count)
    for holder, now in ((eid, ours), (to, theirs)):
        for field, kept in goods.changed(changes[holder], now).items():
            changes.set(holder, field, kept)
    name = changes.name(to)
    line = f"Given to {name}: {said}." if kind == "give" else f"Dropped: {said}."
    verb = f"gives {name} {said}" if kind == "give" else f"drops {said}"
    return Resolution(True, f"{who} {verb}", deltas=changes.deltas, details={"done": line})
