"""What a beaten enemy leaves behind (D-291, issue #976).

A foe's belongings are settled when it first fights, so it leaves what it fought with:

- its weapons are the attacks of its sheet that name one of the pack's, or say so with
  ``item``. A foe with one attack a round carries one hand weapon and one gun of those its
  sheet offers. It can't use one that was taken from it;
- ``wears``, in ``[foes.<kind>]``, is the armor it has on;
- ``[spoils]`` in the rules pack holds the rest: ``silver`` is the dice for its purse, and
  ``keepsake`` the chance, in percent, of one personal thing whose name is the GM's;
  ``leader_silver`` and ``leader_keepsake`` are those of a leader or someone with a name.
  A kind with ``penniless = true`` has neither, and nor do animals and monsters.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from aigm.core.names import entity_name, entity_title
from aigm.dice import BACKGROUND, Dice
from aigm.goods import ITEMS, carried
from aigm.ruleset import JSON, IntentError, StateDelta, TakenOff
from aigm.rulesets.d20_dr import fight, hold, sheet
from aigm.rulesets.d20_dr.rolls import roll
from aigm.rulesets.d20_dr.worn import readied

if TYPE_CHECKING:
    from aigm.rulesets.d20_dr.gear import FoeSheet
    from aigm.rulesets.d20_dr.pack import RulesPack
    from aigm.rulesets.d20_dr.sheet import Changes

KEEPSAKE = "keepsake"
"""On a foe: it carries one personal thing that the GM has not named yet."""
WORDS = 6
_MONEY = re.compile(r"\b(coins?|money|purse|cash|treasure|doubloons?|pieces of eight)\b", re.I)
_POWER = re.compile(
    r"\b(magic\w*|enchanted|cursed|blessed|holy|haunted|potions?|relics?|scrolls?|spells?)\b", re.I
)


def equip(
    pack: RulesPack, changes: Changes, eid: str, kind: FoeSheet | None, person: bool, dice: Dice
) -> None:
    """Give a foe on its first fight what it will leave when it is beaten."""
    name, char = changes.name(eid), changes[eid]
    held = carried(char)
    if kind is not None and any(a.item for a in kind.attacks):
        rows = zip(changes[eid]["attacks"], kind.attacks, strict=True)
        changes.set(eid, "attacks", [{**r, "item": a.item} if a.item else r for r, a in rows])
        if kind.per_round == 1:
            _choose_arms(pack, changes, eid, dice)
    arms = [row["item"] for row in changes[eid].get("attacks") or () if "item" in row]
    for item in dict.fromkeys([*arms, *([kind.wears] if kind and kind.wears else [])]):
        key = sheet.carried_key(char, (item,)) or item
        held[key] = max(1, held.get(key, 0))
    if held != carried(char):
        changes.set(eid, ITEMS, held)
    if kind and kind.wears:
        changes.set(eid, fight.WEARS, kind.wears)
    if pack.gear.spoils is None or not person or (kind is not None and kind.penniless):
        return
    leader = changes[eid].get("leader") is True or entity_name(char) is not None
    purse = pack.gear.spoils.leader_silver if leader else pack.gear.spoils.silver
    if not char.get("coins"):
        silver = max(0, roll(dice, purse, f"{BACKGROUND}{name} silver"))
        changes.set(eid, "coins", {"silver": silver} if silver else {})
    chance = pack.gear.spoils.leader_keepsake if leader else pack.gear.spoils.keepsake
    if chance and dice.roll(1, 100, label=f"{BACKGROUND}{name} keepsake")[0] <= chance:
        changes.set(eid, KEEPSAKE, True)


def _choose_arms(pack: RulesPack, changes: Changes, eid: str, dice: Dice) -> None:
    """One hand weapon and one gun of those a foe's sheet offers; what it fights with
    besides, such as claws, stays."""
    rows = list(changes[eid].get("attacks") or ())
    dropped = []
    for gun in (False, True):
        arms = [r for r in rows if "item" in r and pack.gear.weapons[r["item"]].gun is gun]
        if len(arms) > 1:
            label = f"{BACKGROUND}{changes.name(eid)} {'gun' if gun else 'weapon'}"
            (n,) = dice.roll(1, len(arms), label=label)
            dropped += [r for i, r in enumerate(arms, 1) if i != n]
    if dropped:
        changes.set(eid, "attacks", [r for r in rows if r not in dropped])


def refusal(holder: str, state: JSON) -> str | None:
    """Why nothing can be taken from ``holder``, or ``None`` once they are beaten."""
    char, fight = state["entities"].get(holder) or {}, state.get("fight") or {}
    if char.get("surrendered") is True or not sheet.can_fight(char, state.get("clock", 0)):
        return None
    name = entity_title(char) or holder
    return f"{name} is {'still fighting' if holder in fight.get('foes', ()) else 'not beaten'}"


def worn(pack: RulesPack, holder: str, state: JSON) -> dict[str, list[StateDelta]]:
    """What someone with a character's own sheet has in hand and on. A foe's things are all
    among its items. Armor comes off the dead alone: its protection is a number apart."""
    char = state["entities"].get(holder) or {}
    fields = ["weapon"]
    fields += ["hat"] if char.get("hat_broken") is not True else []
    fields += ["armor_item"] if sheet.is_dead(char) else []
    out: dict[str, list[StateDelta]] = {}
    for field in fields:
        if isinstance(name := char.get(field), str) and name:
            off = StateDelta("set", holder, field, None)
            armor = pack.gear.armor.get(name) if field == "armor_item" else None
            if armor is not None and (left := fight.tier(char)) < armor.tier:
                off = TakenOff("set", holder, field, None, wear=left)  # still damaged
            if field == "weapon" and (gun := readied(char, name))[0]:  # still loaded
                also = tuple(StateDelta("set", holder, f, v) for f, v in gun[1].items())
                off = TakenOff("set", holder, field, None, wear=gun[0], also=also)
            out.setdefault(name, []).append(off)
    return out


def keepsakes(state: JSON) -> tuple[str, ...]:
    """The beaten here who carry a personal thing the GM has yet to name."""
    if state.get("fight"):
        return ()
    here = (state.get("scene") or {}).get("present") or ()
    return tuple(
        eid
        for eid in here
        if (state["entities"].get(eid) or {}).get(KEEPSAKE) is True and refusal(eid, state) is None
    )


def name_keepsake(pack: RulesPack, state: JSON, holder: object, what: object) -> list[StateDelta]:
    """Lay the GM's personal thing on ``holder``, once. Raises :class:`IntentError` for one
    that isn't theirs to have, or isn't an ordinary thing."""
    if not isinstance(holder, str) or holder not in keepsakes(state):
        raise IntentError("nobody beaten here has a personal item left to name by that ID")
    name = " ".join(what.split()) if isinstance(what, str) else ""
    if not name or len(name.split()) > WORDS:
        raise IntentError(f"a personal item needs a name of up to {WORDS} words")
    # What it is comes before "of" and the like: a portrait of a captain is no person.
    head = re.split(r"\b(?:of|from|to|for|with|by|about)\b", name)[0].strip()
    people = hold.PEOPLE.search(head)
    if people is not None and people.end() == len(head):
        raise IntentError(f"a person is nobody's item: {name}")
    if _MONEY.search(head) or head.casefold() == "silver":
        raise IntentError(f"a personal item is no money: {name}")
    if _POWER.search(name):
        raise IntentError(f"a personal item has no powers: {name}")
    if any(re.search(rf"(^|\W){re.escape(n)}$", head, re.I) for n in _known(pack)):
        raise IntentError(f"the rules already have a thing called that: {name}")
    items = carried(state["entities"][holder])
    items[name] = items.get(name, 0) + 1
    return [StateDelta("set", holder, ITEMS, items), StateDelta("set", holder, KEEPSAKE, False)]


def _known(pack: RulesPack) -> list[str]:
    """Everything with rules or a price of its own."""
    relics = pack.magic.relics if pack.magic is not None else ()
    goods = pack.sea.goods if pack.sea is not None else ()
    return [*pack.gear.weapons, *pack.gear.armor, *pack.gear.hats, *relics, *goods]
