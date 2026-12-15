"""The treasure deck and special finds (D-134, D-135, issue #569).

A rules pack may hold a ``[[treasures]]`` deck. A plain card names an item (or a coin) and a
count, a whole number or dice such as ``"2d6"``; it goes back into the deck once drawn. A
special card names a category and, if it likes, the base item and one effect from that
category's list; what it leaves open the AI picks later, and code checks the pick. A drawn
special card does not come back in the same game. Card text stays in private packs
(golden rule 5).
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from aigm.dice import Dice
from aigm.ruleset import JSON, Find, FindLines

EFFECTS: dict[str, tuple[str, ...]] = {
    "weapon": ("mastercrafted", "spell", "damage_bonus"),
    "armor": ("mastercrafted", "spell", "armor_bonus"),
    "worn": ("store_wp", "spell", "skill_boon"),
    "carried": ("spell", "skill_boon", "scroll"),
    "potion": ("heal", "cure", "spell_once"),
    "clue": ("clue",),
}
"""Each category and the only effects code allows for it (D-135)."""
SPELL_EFFECTS = ("spell", "scroll", "spell_once")
USED_UP = ("scroll", "heal", "cure", "spell_once")
"""Effects that are gone after one use: a scroll and every potion (D-135)."""
DICE = re.compile(r"([1-9]\d?)d([1-9]\d{0,2})")


@dataclass(frozen=True)
class Card:
    id: str
    item: str | None = None
    count: int | tuple[int, int] = 1
    """A plain card's count: a whole number, or dice as (how many, sides)."""
    category: str | None = None
    """A special card's category, ``None`` for a plain card."""
    effect: str | None = None
    spell: str | None = None
    skill: str | None = None


@dataclass(frozen=True)
class Known:
    """What a special card may name: the pack's weapons, armor (helmets and shields too),
    spells and skills."""

    weapons: Collection[str]
    armor: Collection[str]
    spells: Collection[str]
    skills: Collection[str]


def read(rows: object, known: Known) -> tuple[Card, ...]:
    if rows is None:
        return ()
    if not isinstance(rows, list):
        raise ValueError("treasures must be a list of cards")
    cards = tuple(_card(i, row, known) for i, row in enumerate(rows))
    ids = [c.id for c in cards]
    if len(set(ids)) != len(ids):
        raise ValueError("treasures: card IDs must be unique")
    return cards


def _card(index: int, row: object, known: Known) -> Card:
    if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"].strip():
        raise ValueError(f"treasures[{index}] needs an id")
    where = f"treasures.{row['id']}"
    texts = {k: row.get(k) for k in ("item", "category", "effect", "spell", "skill")}
    if any(v is not None and not (isinstance(v, str) and v.strip()) for v in texts.values()):
        raise ValueError(f"{where}: item, category, effect, spell and skill must be words")
    if not row.get("special"):
        if texts["item"] is None or any(texts[k] for k in ("category", "effect", "spell")):
            raise ValueError(f"{where}: a plain card names an item and a count only")
        return Card(row["id"], texts["item"], _count(row.get("count", 1), where))
    card = Card(row["id"], **texts)
    if why := check(_record(card), known, whole=False):
        raise ValueError(f"{where}: {why}")
    return card


def _count(value: object, where: str) -> int | tuple[int, int]:
    if type(value) is int and value >= 1:
        return value
    if isinstance(value, str) and (m := DICE.fullmatch(value.strip())):
        return int(m[1]), int(m[2])
    raise ValueError(f"{where}: count must be a whole number of at least 1 or dice like 2d6")


def _record(card: Card) -> JSON:
    found: JSON = {"card": card.id, "category": card.category, "item": card.item}
    found["effect"] = card.effect
    found.update({k: v for k, v in (("spell", card.spell), ("skill", card.skill)) if v})
    return found


def check(found: Mapping[str, Any], known: Known, whole: bool = True) -> str | None:
    """Why a special find breaks the category rules, or ``None``. With ``whole``, the item
    and the effect must both be there, as once the AI has picked them."""
    category, item, effect = found.get("category"), found.get("item"), found.get("effect")
    if category not in EFFECTS:
        return f"category must be one of {', '.join(EFFECTS)}"
    if whole and (not item or not effect):
        return "a special find needs an item and an effect"
    if effect is not None and effect not in EFFECTS[category]:
        return f"a {category} may only have {', '.join(EFFECTS[category])}"
    if category == "weapon" and item and item not in known.weapons:
        return f"{item} is not a weapon the rules know"
    if category == "armor" and item and item not in known.armor:
        return f"{item} is not armor the rules know"
    spell, skill = found.get("spell"), found.get("skill")
    if effect in SPELL_EFFECTS and (whole or spell) and spell not in known.spells:
        return "the spell must be one the rules know"
    if effect == "skill_boon" and (whole or skill) and skill not in known.skills:
        return "the boon must be to a skill the rules know"
    if (spell and effect not in SPELL_EFFECTS) or (skill and effect != "skill_boon"):
        return "one effect per item"
    return None


def draw(cards: Sequence[Card], count: int, drawn: Collection[str], dice: Dice) -> list[Find]:
    """``count`` cards, each picked with ``dice``; a special card leaves the deck once drawn
    (here and in ``drawn``), a plain one goes back."""
    finds: list[Find] = []
    out = set(drawn)
    for _ in range(count):
        deck = [c for c in cards if c.category is None or c.id not in out]
        if not deck:
            break
        (pick,) = dice.roll(1, len(deck), label="treasure card")
        card = deck[pick - 1]
        if card.category is not None:
            out.add(card.id)
            finds.append(Find(card.item or "", 1, _record(card)))
            continue
        number = card.count
        if isinstance(number, tuple):
            number = sum(dice.roll(number[0], number[1], label=f"treasure: {card.item}"))
        finds.append(Find(card.item or "", number))
    return finds


def describe(found: Mapping[str, Any]) -> str:
    """What code knows of a special find, and what is still open, in a few words."""
    category = str(found.get("category"))
    parts = [f"a special {category}"]
    if found.get("item"):
        parts.append(f"base item {found['item']}")
    else:
        parts.append(f"base: open, any {category} the rules know")
    effect = found.get("effect")
    if effect:
        detail = found.get("spell") or found.get("skill")
        parts.append(f"effect {effect}" + (f" ({detail})" if detail else ""))
    else:
        parts.append(f"effect: open, one of {', '.join(EFFECTS.get(category, ()))}")
    if effect in SPELL_EFFECTS and not found.get("spell"):
        parts.append("spell: open, one the rules know")
    if effect == "skill_boon" and not found.get("skill"):
        parts.append("skill: open, one the rules know")
    return "; ".join(parts)


KINDS = {
    "weapon": "Weapon",
    "armor": "Armor",
    "worn": "Worn item",
    "carried": "Carried item",
    "potion": "Potion",
    "clue": "Clue",
}
SAYS = {
    "mastercrafted": "Mastercrafted: lighter to wield, harder to break",
    "damage_bonus": "+1 damage",
    "armor_bonus": "+1 armor",
    "store_wp": "Stores willpower for spells",
    "heal": "Heals when drunk",
    "cure": "Cures poison or an ailment when drunk",
    "clue": "Points the way to a place",
}
"""Each effect in the player's words. A held spell stays unknown until identified."""


def lines(pack: Any, found: Mapping[str, Any], hero: Mapping[str, Any]) -> FindLines:
    """A special find for the player: its kind, its effect, and next to the hero's gear."""
    category, item, effect = found.get("category"), found.get("item"), found.get("effect")
    kind = KINDS.get(str(category), "Find") + (f" · {item}" if item else "")
    if effect in SPELL_EFFECTS:
        says = "Holds a spell, not yet known"
    elif effect == "skill_boon":
        says = f"A boon to {found['skill']}" if found.get("skill") else "A boon to one skill"
    else:
        says = SAYS.get(str(effect), "Its power is not yet known")
    if effect == "scroll" or category == "potion":
        says += "; gone after one use"
    compare = None
    if category == "weapon" and item in pack.weapons:
        bonus = 1 if effect == "damage_bonus" else 0
        mine = hero.get("weapon")
        compare = (
            _hits(item, pack.weapons[item], bonus),
            _hits(mine, pack.weapons[mine], 0) if mine in pack.weapons else "nothing",
        )
    elif category == "armor" and item:
        table = pack.helmets if item in pack.helmets else pack.armor
        slot = "helmet" if item in pack.helmets else "armor"
        if item in table:
            bonus = 1 if effect == "armor_bonus" else 0
            mine = hero.get(slot)
            compare = (
                f"{item} · armor {table[item].value + bonus}",
                f"{mine} · armor {table[mine].value}" if mine in table else "nothing",
            )
    return FindLines(kind, says, compare)


def _hits(name: str, weapon: Any, bonus: int) -> str:
    count, sides = weapon.damage
    return f"{name} · damage {count}d{sides}" + (f"+{bonus}" if bonus else "")
