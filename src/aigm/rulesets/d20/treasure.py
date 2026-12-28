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
from aigm.ruleset import JSON, StateDelta
from aigm.rulesets.d20.equipment import MASTERCRAFTED
from aigm.rulesets.d20.finds import FINDS, Find, FindLines, in_use
from aigm.rulesets.d20.magic import GENERAL

POWERS = ("ability", "immune", "skill_bane", "bound_spell")
"""Powers a legendary weapon or armor may add (D-140, issue #601)."""
EFFECTS: dict[str, tuple[str, ...]] = {
    "weapon": (
        "mastercrafted",
        "spell",
        "damage_bonus",
        "slayer",
        "life_drain",
        "recall",
        "poison",
        *POWERS,
    ),
    "armor": ("mastercrafted", "spell", "armor_bonus", *POWERS),
    "worn": ("store_wp", "spell", "skill_boon"),
    "carried": ("spell", "skill_boon", "scroll"),
    "potion": ("heal", "cure", "spell_once"),
    "clue": ("clue",),
}
"""Each category and the only effects code allows for it (D-135, D-140)."""
NEEDS: dict[str, tuple[str, ...]] = {
    "spell": ("spell",),
    "scroll": ("spell",),
    "spell_once": ("spell",),
    "skill_boon": ("skill",),
    "ability": ("ability",),
    "slayer": ("against", "dice"),
    "life_drain": ("dice",),
    "recall": ("wp",),
    "poison": ("poison",),
    "immune": ("immune",),
    "skill_bane": ("skill",),
    "bound_spell": ("spell", "power"),
}
"""What each effect names besides itself: a spell, a skill, dice and the like."""
MORE = "more"
"""A find's further effects after its first: ``[{"effect", ...}]`` (D-140)."""
POWERS_NAMING = (
    "ability", "slayer", "life_drain", "recall", "poison", "immune", "skill_bane", "bound_spell",
)  # fmt: skip
"""The newer effects, checked in full by ``_named`` when a find's first effect is one."""
SPELL_EFFECTS = ("spell", "scroll", "spell_once")
FIRST_ONLY = (*SPELL_EFFECTS, "heal", "cure", "store_wp", "mastercrafted")
"""Effects code reads only as a find's first, so never among its further effects."""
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
    more: tuple[JSON, ...] = ()
    """A special card's further effects, each checked like the first (D-140)."""
    params: JSON | None = None
    """What a special card's first effect names besides a spell or skill (D-140)."""
    name: str | None = None
    history: str | None = None
    """A legendary card's own name and history, kept as written (D-140)."""
    deck: bool = True
    """``False``: never drawn at random, only placed by a setting by its ID (issue #623)."""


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
    abilities: Collection[str] = ()
    """Heroic abilities a legendary item may grant."""
    natures: Collection[str] = ()
    """Foe natures, such as undead, a slayer may be against."""
    diseases: Collection[str] = ()
    """The pack's diseases, which an item may make its bearer immune to."""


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
    if "deck" in row and (not row.get("special") or type(row["deck"]) is not bool):
        raise ValueError(f"{where}: deck = true or false, on a special card only")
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
    more = row.get(MORE, [])
    if not isinstance(more, list) or any(not isinstance(m, dict) for m in more):
        raise ValueError(f"{where}: more lists further effects as tables")
    told = {k: row.get(k) for k in ("name", "history")}
    if any(v is not None and not (isinstance(v, str) and v.strip()) for v in told.values()):
        raise ValueError(f"{where}: name and history must be words")
    if (told["name"] is None) != (told["history"] is None) or (told["name"] and table):
        raise ValueError(f"{where}: a named card has both a name and a history, and one item")
    named = {k for e in NEEDS.values() for k in e} - {"spell", "skill"}
    params = {k: row[k] for k in named if k in row} or None
    card = Card(
        row["id"],
        **texts,
        table=table,
        more=tuple(more),
        params=params,
        **told,
        deck=row.get("deck", True),
    )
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
    found.update(card.params or {})
    if card.more:
        found[MORE] = [dict(m) for m in card.more]
    if card.name:
        found.update(name=card.name, history=card.history)
    return found


def effects(found: Mapping[str, Any]) -> list[JSON]:
    """Every effect of a special find, its first and any more (D-140), each with what it
    names."""
    first = {"effect": found.get("effect")}
    first.update({k: found[k] for k in NEEDS.get(str(first["effect"]), ()) if k in found})
    more = found.get(MORE)
    rest = [m for m in more if isinstance(m, dict)] if isinstance(more, list) else []
    return [first, *rest] if first["effect"] else rest


def has(found: Mapping[str, Any], effect: str) -> JSON | None:
    """The find's effect of this kind, or ``None``."""
    return next((e for e in effects(found) if e.get("effect") == effect), None)


def _more_check(found: Mapping[str, Any], known: Known) -> str | None:
    """Why a find's further effects break the rules, or ``None`` (D-140): each on the
    category's list, none twice, at most one spell held, and what each names known."""
    category = found.get("category")
    rows = effects(found)
    if found.get(MORE) is not None and not isinstance(found.get(MORE), list):
        return "more must list further effects"
    seen = set()
    for row in rows[1:] if found.get("effect") else rows:
        effect = row.get("effect")
        if effect not in EFFECTS.get(str(category), ()):
            return f"a {category} may only have {', '.join(EFFECTS.get(str(category), ()))}"
        if effect in FIRST_ONLY:
            return f"{effect} can only be an item's first effect"
        if set(row) - {"effect", *NEEDS.get(effect, ())} or any(
            row.get(k) is None for k in NEEDS.get(effect, ())
        ):
            return f"{effect} names {', '.join(NEEDS.get(effect, ())) or 'nothing more'}"
        if why := _named(row, known):
            return why
    for row in rows:
        mark = (row.get("effect"), *(str(row.get(k)) for k in NEEDS.get(row.get("effect"), ())))
        if mark in seen or (row.get("effect"), None) in seen:
            return "no effect twice on one item"
        seen.add(mark if row.get("effect") == "bound_spell" else (row.get("effect"), None))
    if sum(r.get("effect") in SPELL_EFFECTS for r in rows) > 1:
        return "an item holds at most one spell to cast"
    if rows and rows[0].get("effect") != found.get("effect"):
        return "a find with more effects names its first as effect"
    return None


def _dice_ok(value: object) -> bool:
    return (
        isinstance(value, list)
        and len(value) == 2
        and all(type(n) is int and n >= 1 for n in value)
    )


def _bindable(spell: Any) -> bool:
    """Whether a spell can be bound into an item for good: one that only runs on the
    wearer, as code reads running spells (D-140)."""
    effect = getattr(spell, "effect", None)
    return effect in ("ward", "gm") or (effect == "boost" and spell.boost != "dragon")


def _named(row: Mapping[str, Any], known: Known) -> str | None:
    """Why what a further effect names is unknown, or ``None``."""
    effect = row["effect"]
    if effect == "ability" and row["ability"] not in known.abilities:
        return "the ability must be one the rules know"
    if effect == "slayer" and (row["against"] not in known.natures or not _dice_ok(row["dice"])):
        return "a slayer is against a foe nature the rules know, with dice like [1, 10]"
    if effect == "life_drain" and not _dice_ok(row["dice"]):
        return "life drain heals dice like [1, 2]"
    if effect == "recall" and (type(row["wp"]) is not int or row["wp"] < 0):
        return "recall costs a whole number of WP"
    if effect == "poison" and row["poison"] not in known.poisons:
        return "the poison must be one the rules know"
    if effect == "immune" and row["immune"] not in (*known.poisons, *known.diseases):
        return "immunity is to a poison or disease the rules know"
    if effect in ("skill_bane", "skill_boon") and row["skill"] not in known.skills:
        return "the skill must be one the rules know"
    if effect in (*SPELL_EFFECTS, "bound_spell") and row["spell"] not in known.spells:
        return "the spell must be one the rules know"
    if effect == "bound_spell" and (type(row["power"]) is not int or not 1 <= row["power"] <= 3):
        return "a bound spell works at power 1 to 3"
    spells = known.spells if isinstance(known.spells, Mapping) else {}
    bound = spells.get(row["spell"]) if effect == "bound_spell" else None
    if bound is not None and not _bindable(bound):
        return "only a ward, a boost on the wearer or a spell the GM rules can be bound"
    return None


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
    needs = NEEDS.get(str(effect), ())
    if (spell and "spell" not in needs) or (skill and "skill" not in needs):
        return "one effect per item"
    first = effects(found)[0] if effect else {}
    extra = set(NEEDS.get(str(effect), ())) if effect in POWERS_NAMING else set()
    fixed = extra - {"spell", "skill"}  # the AI fills only a spell or a skill
    if extra and (whole or fixed or any(k in found for k in extra)):
        if any(found.get(k) is None for k in (extra if whole else fixed)):
            return f"{effect} names {', '.join(NEEDS[str(effect)])}"
        if all(found.get(k) is not None for k in extra) and (why := _named(first, known)):
            return why
    return _more_check(found, known) if found.get(MORE) is not None else None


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


def _slot_effects(row: Mapping[str, Any]) -> list[JSON]:
    kept = row.get("powers")
    return [e for e in kept if isinstance(e, dict)] if isinstance(kept, list) else effects(row)


def bonus(char: Mapping[str, Any], effect: str) -> int:
    """+1 for each special find in the character's slots with this effect (D-135)."""
    return len(powers(char, effect))


def powers(char: Mapping[str, Any], effect: str) -> list[JSON]:
    """The effects of this kind on special finds in the character's slots (D-140)."""
    return [e for _, e in named_powers(char, effect)]


def named_powers(char: Mapping[str, Any], effect: str) -> list[tuple[str, JSON]]:
    """The effects of this kind on special finds in the character's slots, each with the
    find's name and slot as ``(name, effect)``; the effect also carries ``slot``."""
    return [
        (row["find"], {**e, "slot": slot})
        for slot, row in in_use(char).items()
        for e in _slot_effects(row)
        if e.get("effect") == effect
    ]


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
        if (f := found.get(k))
        and any(e["effect"] == "skill_boon" and e.get("skill") == skill for e in effects(f))
    )


def stored(found: Mapping[str, Any]) -> int:
    """The WP in a ``store_wp`` find; 0 for any other."""
    if has(found, "store_wp") is None:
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
        deck = [c for c in cards if c.deck and (c.category is None or c.id not in out)]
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


def placed(cards: Sequence[Card], card_id: str) -> Find | None:
    """The special card ``card_id`` as a find a setting places by hand (issue #623): one
    fixed item, with every power, name and history the card gives. ``None`` for no such
    card, a plain card, or one whose item is left open or rolled from a table."""
    card = next((c for c in cards if c.id == card_id), None)
    if card is None or card.category is None or card.table or not card.item:
        return None
    return Find(card.item, 1, _record(card))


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
        parts.append(
            f"effect: open, one of {', '.join(EFFECTS.get(category, ()))}; up to two more "
            "may be stacked on it, each named once"
        )
    for row in effects(found)[1:] if effect else []:
        named = [str(v) for k, v in row.items() if k != "effect"]
        parts.append(f"also {row['effect']}" + (f" ({', '.join(named)})" if named else ""))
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
        says = _power_words(effects(found)[0]) if effect else "Its power is not yet known"
    more = [_power_words(row) for row in effects(found)[1:]] if effect else []
    says = "; ".join([says, *more])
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


def _power_words(row: Mapping[str, Any]) -> str:
    """One effect of a special find in the player's words (D-140)."""
    effect = row.get("effect")
    if effect == "skill_boon":
        return f"A boon to {row['skill']}" if row.get("skill") else "A boon to one skill"
    if effect in SPELL_EFFECTS:
        return "Holds a spell, not yet known"
    dice = row.get("dice")
    roll = f"{dice[0]}d{dice[1]}" if isinstance(dice, list) and len(dice) == 2 else ""
    words = {
        "ability": f"Grants the ability {row.get('ability')}",
        "slayer": f"+{roll} damage against {row.get('against')}",
        "life_drain": f"Each kill heals {roll} HP and WP",
        "recall": f"Flies back to hand for {row.get('wp')} WP",
        "poison": f"Coated with {row.get('poison')}",
        "immune": f"Keeps its bearer safe from {row.get('immune')}",
        "skill_bane": f"A bane to {row.get('skill')}",
        "bound_spell": f"{row.get('spell')} works on its bearer",
    }
    return words.get(str(effect)) or SAYS.get(str(effect), "Its power is not yet known")


def _hits(name: str, weapon: Any, bonus: int) -> str:
    count, sides = weapon.damage
    return f"{name} · damage {count}d{sides}" + (f"+{bonus}" if bonus else "")
