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

from aigm.core.delta import CAMPAIGN_TARGET
from aigm.dice import BACKGROUND, Dice
from aigm.finds import FINDS, in_use
from aigm.ruleset import JSON, Find, FindLines, StateDelta
from aigm.rulesets.d20.equipment import MASTERCRAFTED
from aigm.rulesets.d20.magic import GENERAL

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
IDENTIFIED = "identified"
"""A find's entry: its spell was identified by a roll, so anyone holding it can use it."""
STORED = "wp"
"""A ``store_wp`` find's entry: the WP in it, full (:data:`STORE`) until first used."""
STORE = 10
"""The WP a ``store_wp`` find holds: what one power level of Charge stores (p. 62)."""
DICE = re.compile(r"([1-9]\d?)d([1-9]\d{0,2})(?:\s*[x×]\s*([1-9]\d{0,3}))?", re.IGNORECASE)
ENTRY = re.compile(r"(?:([1-9]\d{0,3})\s+)?(\S.*)")
TABLE_MOST = 20


@dataclass(frozen=True)
class Card:
    id: str
    item: str | None = None
    count: int | tuple[int, int] = 1
    """A plain card's count: a whole number, or dice as (how many, sides)."""
    times: int = 1
    """What a rolled count is multiplied by ("2d6x10")."""
    table: tuple[tuple[str, int | None], ...] = ()
    """Items to roll among, one die the size of the list: each with its own count, or
    ``None`` to use the card's."""
    category: str | None = None
    """A special card's category, ``None`` for a plain card."""
    effect: str | None = None
    spell: str | None = None
    skill: str | None = None
    trap: JSON | None = None
    """A plain card's catch (issue #593): ``skill`` to roll, and ``damage`` dice armor
    doesn't stop or ``poisons`` to roll among. With no item or table it lays nothing."""
    hidden: JSON | None = None
    """``{"name", "skill"}``: the rolled item lies as an unknown ``name`` until identified."""
    grimoire: JSON | None = None
    """``{"ranks", "spells"}``: a grimoire whose school, rank and number of spells are
    rolled: a school or general magic, one of ``ranks`` (0: tricks), ``spells`` dice."""


@dataclass(frozen=True)
class Known:
    """What a special card may name: the pack's weapons, armor (helmets and shields too),
    spells and skills."""

    weapons: Collection[str]
    armor: Collection[str]
    spells: Collection[str]
    skills: Collection[str]
    healers: Collection[str] = ()
    """Items with a healing rule: a healing potion heals as its base item does."""
    poisons: Collection[str] = ()
    """The pack's poisons, for a trap's."""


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
    table = _table(row.get("table"), where)
    if table and texts["item"] is not None:
        raise ValueError(f"{where}: a card names an item or a table, not both")
    if not row.get("special"):
        trap = _trap(row.get("trap"), known, where)
        hidden = _hidden(row.get("hidden"), table, known, where)
        grimoire = _grimoire(row.get("grimoire"), texts["item"], where)
        if not (texts["item"] or table or trap) or any(
            texts[k] for k in ("category", "effect", "spell")
        ):
            raise ValueError(f"{where}: a plain card names an item or a table, and a count")
        count, times = _count(row.get("count", 1), where)
        return Card(
            row["id"],
            texts["item"],
            count,
            times,
            table,
            trap=trap,
            hidden=hidden,
            grimoire=grimoire,
        )
    if any(k in row for k in ("trap", "hidden", "grimoire")):
        raise ValueError(f"{where}: a special card has no trap, hidden contents or grimoire")
    if any(n is not None for _, n in table):
        raise ValueError(f"{where}: a special card's table names items only, no counts")
    card = Card(row["id"], **texts, table=table)
    for item in [i for i, _ in table] or [card.item]:
        if why := check({**_record(card), "item": item}, known, whole=False):
            raise ValueError(f"{where}: {why}")
    return card


def _trap(value: object, known: Known, where: str) -> JSON | None:
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) - {"skill", "damage", "poisons"}:
        raise ValueError(f"{where}: trap has a skill, and damage or poisons")
    if value.get("skill") not in known.skills:
        raise ValueError(f"{where}: a trap's skill must be one the rules know")
    damage, poisons = value.get("damage"), value.get("poisons")
    if (damage is None) == (poisons is None):
        raise ValueError(f"{where}: a trap deals damage or a poison, one of them")
    if damage is not None:
        m = DICE.fullmatch(damage.strip()) if isinstance(damage, str) else None
        if m is None or m[3]:
            raise ValueError(f"{where}: a trap's damage is dice like 1d6")
        return {"skill": value["skill"], "damage": [int(m[1]), int(m[2])]}
    if not isinstance(poisons, list) or not poisons or any(p not in known.poisons for p in poisons):
        raise ValueError(f"{where}: a trap's poisons must be the pack's poisons")
    return {"skill": value["skill"], "poisons": list(poisons)}


def _hidden(value: object, table: tuple, known: Known, where: str) -> JSON | None:
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {"name", "skill"} or not table:
        raise ValueError(f"{where}: hidden has a name and a skill, on a card with a table")
    if not isinstance(value["name"], str) or not value["name"].strip():
        raise ValueError(f"{where}: hidden.name must be words")
    if value["skill"] not in known.skills:
        raise ValueError(f"{where}: hidden.skill must be one the rules know")
    return {"name": value["name"].strip(), "skill": value["skill"]}


def _grimoire(value: object, item: str | None, where: str) -> JSON | None:
    if value is None:
        return None
    ranks = value.get("ranks") if isinstance(value, dict) else None
    if (
        not item
        or not isinstance(ranks, list)
        or not 1 <= len(ranks) <= TABLE_MOST
        or any(type(r) is not int or r < 0 for r in ranks)
        or set(value) != {"ranks", "spells"}
    ):
        raise ValueError(f"{where}: grimoire has ranks (whole numbers, 0 for tricks) and spells")
    number, times = _count(value["spells"], f"{where} grimoire")
    if times != 1:
        raise ValueError(f"{where}: grimoire.spells is a number or dice like 1d4")
    return {"ranks": list(ranks), "spells": number}


def _table(value: object, where: str) -> tuple[tuple[str, int | None], ...]:
    """``["dagger", "10 silver"]``: what a roll on the card may give, with its count."""
    if value is None:
        return ()
    if not isinstance(value, list) or not 2 <= len(value) <= TABLE_MOST:
        raise ValueError(f"{where}: table must list 2 to {TABLE_MOST} items")
    rows = []
    for entry in value:
        if not isinstance(entry, str) or not (m := ENTRY.fullmatch(entry.strip())):
            raise ValueError(f"{where}: table entries are words, such as 'dagger' or '10 silver'")
        rows.append((m[2], int(m[1]) if m[1] else None))
    return tuple(rows)


def _count(value: object, where: str) -> tuple[int | tuple[int, int], int]:
    """The count and what a rolled count is multiplied by."""
    if type(value) is int and value >= 1:
        return value, 1
    if isinstance(value, str) and (m := DICE.fullmatch(value.strip())):
        return (int(m[1]), int(m[2])), int(m[3] or 1)
    raise ValueError(
        f"{where}: count must be a whole number of at least 1 or dice like 2d6 or 2d6x10"
    )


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
    if category == "armor" and effect == "mastercrafted" and item and item not in known.weapons:
        return "only a weapon or a shield can be mastercrafted"  # the book's rule (p. 74)
    if effect == "heal" and item not in known.healers:
        return f"a healing potion heals as an item the rules heal with: {', '.join(known.healers)}"
    spell, skill = found.get("spell"), found.get("skill")
    if effect in SPELL_EFFECTS and (whole or spell) and spell not in known.spells:
        return "the spell must be one the rules know"
    if effect == "skill_boon" and (whole or skill) and skill not in known.skills:
        return "the boon must be to a skill the rules know"
    if (spell and effect not in SPELL_EFFECTS) or (skill and effect != "skill_boon"):
        return "one effect per item"
    return None


def slot_for(pack: Any, found: Mapping[str, Any]) -> tuple[str, str] | None:
    """Where a special weapon or armor goes and the pack's key it holds there (D-136): a
    weapon in hand, a shield in the shield hand, armor or a helmet worn; a mastercrafted one
    as the pack's mastercrafted weapon. ``None`` for other finds, and while the item or
    effect is open."""
    item, effect = found.get("item"), found.get("effect")
    if found.get("category") not in ("weapon", "armor") or not item or not effect:
        return None
    if item in pack.weapons:  # armor that is a weapon is a shield, held as one
        made = MASTERCRAFTED + item
        slot = "shield" if found.get("category") == "armor" else "weapon"
        return slot, made if effect == "mastercrafted" and made in pack.weapons else item
    if item in pack.armor:
        return "armor", item
    if item in pack.helmets:
        return "helmet", item
    return None


def bonus(char: Mapping[str, Any], effect: str) -> int:
    """+1 for each special find in the character's slots with this effect (D-135)."""
    return sum(row.get("effect") == effect for row in in_use(char).values())


def held(char: Mapping[str, Any]) -> set[str]:
    """What a character holds by name: carried, wielded or worn."""
    items = char.get("items")
    names = {k for k, n in items.items() if n} if isinstance(items, dict) else set()
    return names | {row["find"] for row in in_use(char).values()}


def mine(char: Mapping[str, Any], name: object, found: Mapping[str, JSON]) -> str | None:
    """The special find ``name`` the character holds, matched without case, or ``None``."""
    if not isinstance(name, str):
        return None
    return next((k for k in held(char) if k.lower() == name.lower() and k in found), None)


def item_boons(char: Mapping[str, Any], skill: str, found: Mapping[str, JSON]) -> list[str]:
    """The special finds the character holds that give a boon to ``skill`` (D-135)."""
    return sorted(
        k
        for k in held(char)
        if (f := found.get(k)) and f.get("effect") == "skill_boon" and f.get("skill") == skill
    )


def stored(found: Mapping[str, Any]) -> int:
    """The WP in a ``store_wp`` find; 0 for any other."""
    if found.get("effect") != "store_wp":
        return 0
    value = found.get(STORED, STORE)
    return value if type(value) is int and value >= 0 else 0


def record(state: Mapping[str, Any], rows: Mapping[str, JSON]) -> StateDelta:
    """The campaign record with ``rows`` set on these finds."""
    campaign = dict(state.get("campaign") or {})
    known = dict(campaign.get(FINDS) or {})
    for name, fields in rows.items():
        known[name] = {**known[name], **fields}
    return StateDelta("set", CAMPAIGN_TARGET, "", {**campaign, FINDS: known})


def draw(
    cards: Sequence[Card],
    count: int,
    drawn: Collection[str],
    dice: Dice,
    spells: Mapping[str, Any] | None = None,
    schools: Sequence[str] = (),
) -> list[Find]:
    """``count`` cards, each picked with ``dice``; a special card leaves the deck once drawn
    (here and in ``drawn``), a plain one goes back. A grimoire rolls its spells among
    ``spells`` of ``schools`` and general magic."""
    finds: list[Find] = []
    out = set(drawn)
    for _ in range(count):
        deck = [c for c in cards if c.category is None or c.id not in out]
        if not deck:
            break
        (pick,) = dice.roll(1, len(deck), label="treasure card")
        card = deck[pick - 1]
        item, number = card.item, None
        if card.table:
            secret = BACKGROUND if card.hidden else ""  # the row would tell the contents
            (row,) = dice.roll(1, len(card.table), label=f"{secret}treasure table: {card.id}")
            item, number = card.table[row - 1]
        if card.category is not None:
            out.add(card.id)
            finds.append(Find(item or "", 1, {**_record(card), "item": item}))
            continue
        if number is None and isinstance(card.count, tuple):
            shown = card.hidden["name"] if card.hidden else item  # never the true contents
            rolled = dice.roll(card.count[0], card.count[1], label=f"treasure: {shown}")
            number = sum(rolled) * card.times
        number = number if number is not None else int(card.count)
        hidden = None
        if card.hidden is not None:
            hidden = {**card.hidden, "table": [i for i, _ in card.table]}
        if card.grimoire is not None and item:
            school, held = _grimoire_spells(card.grimoire, spells or {}, schools, dice)
            item = f"{item} of {school}"
            finds.append(Find(item, 1, trap=card.trap, spells=held))
            continue
        finds.append(Find(item or "", number if item else 0, trap=card.trap, hidden=hidden))
    return finds


def _grimoire_spells(
    rule: JSON, spells: Mapping[str, Any], schools: Sequence[str], dice: Dice
) -> tuple[str, tuple[str, ...]]:
    """A found grimoire's school and spells, rolled as the card says (issue #593)."""
    choices = [*schools, GENERAL]
    (pick,) = dice.roll(1, len(choices), label="grimoire school")
    school = choices[pick - 1]
    ranks = rule["ranks"]
    (pick,) = dice.roll(1, len(ranks), label="grimoire rank")
    rank = ranks[pick - 1]
    many = rule["spells"]
    if isinstance(many, tuple):
        many = sum(dice.roll(many[0], many[1], label="grimoire spells"))
    pool = sorted(
        name
        for name, sp in spells.items()
        if sp.school == school and (sp.trick if rank == 0 else not sp.trick and sp.rank == rank)
    )
    held: list[str] = []
    while pool and len(held) < many:
        (pick,) = dice.roll(1, len(pool), label="grimoire spell")
        held.append(pool.pop(pick - 1))
    words = "general magic" if school == GENERAL else school
    return words, tuple(sorted(held))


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
    if effect in SPELL_EFFECTS and found.get(IDENTIFIED):
        says = f"Holds the spell {found.get('spell')}"
    elif effect in SPELL_EFFECTS:
        says = "Holds a spell, not yet known"
    elif effect == "store_wp":
        says = f"Stores willpower for spells: {stored(found)} of {STORE} WP"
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
