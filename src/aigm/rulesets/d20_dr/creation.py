"""Step-by-step character creation for d20_dr (D-122, issue #482).

The pack gives the tables and classes; code rolls and checks every pick.

- ``[tables.<id>]``: ``die`` and ``rows``. A row has ``roll`` (or ``from`` and ``to``),
  ``text``, and what it gives: ``items`` (name to a count or dice such as ``"d4"``),
  ``weapon``, ``armor``, ``hat``, ``silver`` (dice) times ``silver_times``, ``feature`` (a
  name from ``[features]``), ``relic`` / ``ritual`` (true: a random relic, or a random
  ritual learned),
  and ``table`` (another table rolled as well, such as a pet).
- ``[creation]``: ``gear`` (tables every character rolls), ``weapons``, ``clothing`` and
  ``hats`` (the tables a class rolls with its own die), ``traits`` (tables the player may
  pick from or roll), ``names`` (a table of names, optional), ``shot`` (shot a gun-user
  starts with, plus Presence), ``pets`` (the table whose items are animals: each becomes a
  companion of its owner instead of a thing they carry, optional), ``after_death`` (an
  optional class a dead player character comes back as, once; off unless set).
- ``[classes.<id>]``: ``name``, ``text``, ``abilities`` (modifier changes), ``hp`` (dice
  added to Toughness), ``luck_die``, ``weapon_die`` / ``clothing_die`` / ``hat_die`` (0 for
  none), or a fixed ``weapon``; ``items``; ``grants`` (features every member has);
  ``features`` (tables rolled at the start, each once); ``level_features`` (tables rolled
  for a new feature at each level up); ``prayers`` (how many random prayers members know
  at the start; they learn one more at each level up); ``spells`` (how many random spells
  at rank 1 at the start; each level up rolls one: new at rank 1, or a known one a rank
  up); ``best_of_four`` (roll 4d6 and
  drop the lowest for each ability, for those with no class).

Optional classes: a class with ``kinds`` (a table) has its members roll on that table
when they take it. A row may give ``abilities`` (modifier changes), and ``class``: "roll"
(roll one of the main classes as well) or a class id whose numbers the character uses,
such as a ``hidden`` class (never offered or rolled on its own). The character's sheet
keeps that class; the optional class is its ``calling``. With no such row, the optional
class's own numbers are used. Rows may roll a further ``table`` as usual.

Ready-made heroes: ``[creation.ready."<title>"]`` is a character the player can take as it
is. ``name`` may be left out for the player to choose, and a name already typed is kept. So
may any row of ``traits``: the player may still pick one, but needn't. ``variant_of`` is a
shared title for one hero in several versions, such as a woman and a man, and starts the
title of each. The other keys are ``text`` (who they are, for the player
choosing), ``class`` (not an optional one), ``abilities`` (all five modifiers), ``hp``,
``luck``, ``silver``, ``items``, ``weapon``, ``armor``, ``hat``, ``features``, ``prayers``,
``rituals`` and ``spells`` (each at rank 1), ``traits`` (a row's number for each traits
table), and ``facts``: plain sentences that are true of them, which the GM knows and the
sheet shows.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import Any

from aigm.dice import Dice
from aigm.ruleset import JSON, CreationError, CreationOption, CreationStep
from aigm.rulesets.d20_dr.rolls import Roll, roll_of

ROLL = "roll"
CALLING = "_calling"
"""An optional class on the sheet: its id (``class``) and the kinds rolled (``kinds``)."""
ABILITY_IDS = ("strength", "agility", "presence", "toughness", "spirit")
READY = "ready"
FACTS = "player_facts"
"""The sheet's key for details that are true of the hero, which the GM is told (D-201)."""


@dataclass(frozen=True)
class Row:
    low: int
    high: int
    text: str
    items: dict[str, Roll] = field(default_factory=dict)
    weapon: str = ""
    armor: str = ""
    hat: str = ""
    silver: Roll | None = None
    silver_times: int = 1
    feature: str = ""
    table: str = ""
    relic: bool = False
    ritual: bool = False
    klass: str = ""
    abilities: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class Table:
    id: str
    die: int
    rows: tuple[Row, ...]

    def row(self, number: int) -> Row:
        for row in self.rows:
            if row.low <= number <= row.high:
                return row
        raise ValueError(f"table {self.id} has no row for {number}")

    def up_to(self, die: int) -> tuple[Row, ...]:
        return tuple(r for r in self.rows if r.low <= die)


@dataclass(frozen=True)
class Klass:
    id: str
    name: str
    text: str
    abilities: dict[str, int]
    hp: Roll
    luck_die: int
    weapon_die: int = 0
    clothing_die: int = 0
    hat_die: int = 0
    weapon: str = ""
    items: dict[str, Roll] = field(default_factory=dict)
    features: tuple[str, ...] = ()
    grants: tuple[str, ...] = ()
    best_of_four: bool = False
    level_features: tuple[str, ...] = ()
    prayers: int = 0
    spells: int = 0
    kinds: str = ""
    hidden: bool = False


@dataclass(frozen=True)
class Ready:
    """A ready-made hero: the draft they fill in, and what the player reads about them."""

    text: str
    draft: JSON
    variant_of: str = ""


@dataclass(frozen=True)
class Creation:
    tables: dict[str, Table]
    classes: dict[str, Klass]
    gear: tuple[str, ...]
    weapons: str
    clothing: str
    hats: str
    traits: tuple[str, ...]
    names: str
    shot: int
    after_death: str = ""
    pets: frozenset[str] = frozenset()
    """The things that are living pets, so companions and never carried (D-243)."""
    ready: dict[str, Ready] = field(default_factory=dict)

    def offered(self) -> list[str]:
        """The classes a player may pick or roll."""
        return [k.id for k in self.classes.values() if not k.hidden]

    def told(self, item: str) -> str:
        """What a starting gear table adds to an item's name: the words in brackets, or what
        it is for."""
        for name in self.gear:
            for row in self.tables[name].rows:
                if row.silver is None and item.lower() in (i.lower() for i in row.items):
                    found = re.search(r"\((?!pg)([^)]+)\)|\b(for .+?)(?= or one of|$)", row.text)
                    return next(g for g in found.groups() if g) if found else ""
        return ""

    def main(self) -> list[str]:
        """The classes an optional class's row rolls among."""
        return [k.id for k in self.classes.values() if not k.hidden and not k.kinds]


def _row(row: dict[str, Any], where: str) -> Row:
    if "roll" in row:
        low = high = row["roll"]
    else:
        low, high = row["from"], row["to"]
    if type(low) is not int or type(high) is not int or low > high:
        raise ValueError(f"{where}: a row needs roll, or from and to")
    times = row.get("silver_times", 1)
    if type(times) is not int or times < 1:
        raise ValueError(f"{where}.silver_times must be 1 or more")
    mods = row.get("abilities", {})
    if not isinstance(mods, dict) or any(
        k not in ABILITY_IDS or type(v) is not int for k, v in mods.items()
    ):
        raise ValueError(f"{where}.abilities must give whole numbers for abilities")
    return Row(
        low,
        high,
        str(row.get("text", "")),
        {k: roll_of(v, f"{where}.items.{k}") for k, v in row.get("items", {}).items()},
        str(row.get("weapon", "")),
        str(row.get("armor", "")),
        str(row.get("hat", "")),
        roll_of(row["silver"], f"{where}.silver") if "silver" in row else None,
        times,
        str(row.get("feature", "")),
        str(row.get("table", "")),
        row.get("relic") is True,
        row.get("ritual") is True,
        str(row.get("class", "")),
        dict(mods),
    )


def read(
    data: dict[str, Any], weapons: set[str], armor: set[str], hats: set[str], features: set[str]
) -> Creation:
    tables = {}
    for tid, table in data.get("tables", {}).items():
        rows = tuple(_row(r, f"tables.{tid}") for r in table["rows"])
        die = table["die"]
        if type(die) is not int or die < 1 or not rows:
            raise ValueError(f"tables.{tid} needs a die and rows")
        tables[tid] = Table(tid, die, rows)
    for table in tables.values():
        for row in table.rows:
            where = f"tables.{table.id}"
            if row.table and row.table not in tables:
                raise ValueError(f"{where}: unknown table {row.table!r}")
            if row.weapon and row.weapon not in weapons:
                raise ValueError(f"{where}: unknown weapon {row.weapon!r}")
            if row.armor and row.armor not in armor:
                raise ValueError(f"{where}: unknown armor {row.armor!r}")
            if row.hat and row.hat not in hats:
                raise ValueError(f"{where}: unknown hat {row.hat!r}")
            if row.feature and row.feature not in features:
                raise ValueError(f"{where}: unknown feature {row.feature!r}")
    spec = data.get("creation")
    if spec is None:
        return Creation(tables, {}, (), "", "", "", (), "", 0)

    def table(key: str, required: bool = True) -> str:
        tid = spec.get(key, "")
        if (required or tid) and tid not in tables:
            raise ValueError(f"creation.{key}: unknown table {tid!r}")
        return str(tid)

    classes = {}
    for cid, row in data.get("classes", {}).items():
        where = f"classes.{cid}"
        mods = row.get("abilities", {})
        if any(k not in ABILITY_IDS or type(v) is not int for k, v in mods.items()):
            raise ValueError(f"{where}.abilities must give whole numbers for abilities")
        tables_rolled = tuple(row.get("features", ()))
        levelled = tuple(row.get("level_features", ()))
        if any(f not in tables for f in tables_rolled + levelled):
            raise ValueError(f"{where}.features and level_features must name tables")
        grants = tuple(row.get("grants", ()))
        if any(g not in features for g in grants):
            raise ValueError(f"{where}.grants must name features")
        weapon = str(row.get("weapon", ""))
        if weapon and weapon not in weapons:
            raise ValueError(f"{where}: unknown weapon {weapon!r}")
        kinds = str(row.get("kinds", ""))
        if kinds and kinds not in tables:
            raise ValueError(f"{where}.kinds: unknown table {kinds!r}")
        classes[cid] = Klass(
            id=cid,
            name=str(row["name"]),
            text=str(row.get("text", "")),
            abilities=dict(mods),
            hp=roll_of(row["hp"], f"{where}.hp"),
            luck_die=int(row["luck_die"]),
            weapon_die=int(row.get("weapon_die", 0)),
            clothing_die=int(row.get("clothing_die", 0)),
            hat_die=int(row.get("hat_die", 0)),
            weapon=weapon,
            items={k: roll_of(v, f"{where}.items.{k}") for k, v in row.get("items", {}).items()},
            features=tables_rolled,
            grants=grants,
            best_of_four=row.get("best_of_four") is True,
            level_features=levelled,
            prayers=int(row.get("prayers", 0)),
            spells=int(row.get("spells", 0)),
            kinds=kinds,
            hidden=row.get("hidden") is True,
        )
    if not any(not k.hidden for k in classes.values()):
        raise ValueError("creation needs [classes]")
    for each in tables.values():
        for row in each.rows:
            if row.klass and row.klass != ROLL and row.klass not in classes:
                raise ValueError(f"tables.{each.id}: unknown class {row.klass!r}")
    after_death = str(spec.get("after_death", ""))
    if after_death and not (after_death in classes and classes[after_death].kinds):
        raise ValueError(f"creation.after_death: {after_death!r} is not an optional class")
    for key in ("gear", "traits"):
        unknown = [t for t in spec.get(key, ()) if t not in tables]
        if unknown:
            raise ValueError(f"creation.{key}: unknown tables {unknown}")
    pets = table("pets", required=False)
    known = {"weapon": weapons, "armor": armor, "hat": hats, "features": features}
    ready = {
        str(name): _ready(str(name), row, tables, classes, tuple(spec.get("traits", ())), known)
        for name, row in spec.get(READY, {}).items()
    }
    return Creation(
        tables,
        classes,
        tuple(spec.get("gear", ())),
        table("weapons"),
        table("clothing"),
        table("hats"),
        tuple(spec.get("traits", ())),
        table("names", required=False),
        int(spec.get("shot", 0)),
        after_death,
        frozenset(k for r in tables[pets].rows for k in r.items) if pets else frozenset(),
        ready,
    )


def _ready(
    name: str,
    row: dict[str, Any],
    tables: dict[str, Table],
    classes: dict[str, Klass],
    traits: tuple[str, ...],
    known: dict[str, set[str]],
) -> Ready:
    """Check a ready-made hero, so that taking one can never give half a sheet."""
    where = f"creation.ready.{name}"
    klass = classes.get(row.get("class", ""))
    if klass is None or klass.kinds:
        raise ValueError(f"{where}.class must name a main class")
    abilities, picked = row.get("abilities", {}), row.get("traits", {})
    if set(abilities) != set(ABILITY_IDS) or any(type(v) is not int for v in abilities.values()):
        raise ValueError(f"{where}.abilities must give a whole number for each ability")
    if not set(picked) <= set(traits) or any(
        n not in {r.low for r in tables[t].rows} for t, n in picked.items()
    ):
        raise ValueError(f"{where}.traits must name rows of the traits tables")
    hp, luck, silver = row.get("hp"), row.get("luck"), row.get("silver", 0)
    if type(hp) is not int or hp < 1 or type(silver) is not int or silver < 0:
        raise ValueError(f"{where} needs hp of 1 or more, and silver of 0 or more")
    if type(luck) is not int or not 1 <= luck <= klass.luck_die:
        raise ValueError(f"{where}.luck must fit the class's luck die")
    items = row.get("items", {})
    if any(type(n) is not int or n < 1 for n in items.values()):
        raise ValueError(f"{where}.items must give a count of 1 or more")
    kit: JSON = {"items": dict(items), "silver": silver, "hp": hp, "luck": luck}
    for key in ("features", "prayers", "rituals"):
        kit[key] = [str(x) for x in row.get(key, ())]
    kit["spells"] = {str(s): 1 for s in row.get("spells", ())}
    for key in ("weapon", "armor", "hat"):
        if row.get(key):
            kit[key] = str(row[key])
    for key, names in known.items():
        wanted = kit.get(key, [])
        unknown = [x for x in ([wanted] if isinstance(wanted, str) else wanted) if x not in names]
        if unknown:
            raise ValueError(f"{where}.{key}: unknown {unknown}")
    carried = [f"{n} {i}" if n > 1 else i for i, n in items.items()]
    kit["lines"] = [
        *(kit[key] for key in ("weapon", "armor", "hat") if key in kit),
        *carried,
        *([f"{silver} silver"] if silver else []),
        f"HP {hp}, luck {luck}",
    ]
    draft: JSON = {
        **({"name": str(row["name"])} if row.get("name") else {}),
        "class": klass.id,
        "abilities": dict(abilities),
        "kit": kit,
        "traits": dict(picked),
        "facts": [str(f) for f in row.get("facts", ())],
    }
    return Ready(str(row.get("text", "")), draft, str(row.get("variant_of", "")))


# --- the steps --------------------------------------------------------------------------


def steps(c: Creation, pack: Any, draft: JSON) -> list[CreationStep]:
    roll = (CreationOption(ROLL, "Roll for it", family="roll"),)
    klass = c.classes.get(draft.get("class", ""))
    base = _base(c, draft)
    picks = [c.classes[k] for k in c.offered()]
    out = []
    if c.ready:
        taken = draft.get(READY)
        out.append(
            CreationStep(
                READY,
                "Ready-made",
                tuple(
                    CreationOption(
                        n,
                        n,
                        description=h.text,
                        facts=_ready_facts(c, pack, h),
                        variant_of=h.variant_of,
                    )
                    for n, h in c.ready.items()
                ),
                0,
                (taken,) if taken else (),
            )
        )
    out.append(
        CreationStep(
            "class",
            "Class",
            tuple(CreationOption(k.id, k.name, description=k.text) for k in picks) + roll,
            0 if klass else 1,
            (klass.id,) if klass else (),
            facts=(*_calling_lines(c, draft), *_class_facts(base, pack)) if base else (),
        )
    )
    rolled = draft.get("abilities")
    out.append(
        CreationStep(
            "abilities",
            "Abilities",
            () if rolled or not klass else (CreationOption(ROLL, "Roll the dice"),),
            0 if rolled else 1,
            facts=tuple(f"{pack.abilities[a].name} {rolled[a]:+d}" for a in ABILITY_IDS)
            if rolled
            else (),
        )
    )
    kit = draft.get("kit")
    out.append(
        CreationStep(
            "kit",
            "Gear and starting luck",
            () if kit or not rolled else (CreationOption(ROLL, "Roll the dice"),),
            0 if kit else 1,
            facts=tuple(kit.get("lines", ())) if kit else (),
        )
    )
    traits = draft.get("traits") or {}
    for tid in c.traits:
        table = c.tables[tid]
        picked = traits.get(tid)
        out.append(
            CreationStep(
                f"trait:{tid}",
                tid.capitalize(),
                tuple(
                    CreationOption(str(r.low), r.text or str(r.low), family=f"{r.low}")
                    for r in table.rows
                )
                + roll,
                0 if picked is not None or draft.get(READY) else 1,
                (str(picked),) if picked is not None else (),
            )
        )
    names = c.tables.get(c.names)
    out.append(
        CreationStep(
            "name",
            "Name",
            roll if names else (),
            0 if draft.get("name") else 1,
            (draft["name"],) if draft.get("name") else (),
            free_text=True,
        )
    )
    return out


def _base(c: Creation, draft: JSON) -> Klass | None:
    """The class whose numbers the character uses: an optional class's rolled one."""
    calling = draft.get("calling")
    if isinstance(calling, dict) and calling.get("base") in c.classes:
        return c.classes[calling["base"]]
    return c.classes.get(draft.get("class", ""))


def _calling_rows(c: Creation, draft: JSON) -> list[tuple[Table, Row]]:
    calling = draft.get("calling")
    rows = calling.get("rows", []) if isinstance(calling, dict) else []
    return [(c.tables[tid], c.tables[tid].row(low)) for tid, low in rows]


def _calling_lines(c: Creation, draft: JSON) -> tuple[str, ...]:
    lines = [f"{t.id.capitalize()}: {r.text}" for t, r in _calling_rows(c, draft) if r.text]
    base = _base(c, draft)
    if base is not None and base.id != draft.get("class"):
        lines.append(f"Main class: {base.name}")
    return tuple(lines)


def calling(c: Creation, klass: Klass, dice: Dice) -> JSON:
    """Roll an optional class's kind, any further table its row names, and the class
    whose numbers the character uses."""
    rows, base, table = [], klass.id, c.tables[klass.kinds]
    for _ in range(3):
        (n,) = dice.roll(1, table.die, label=table.id)
        row = table.row(n)
        rows.append([table.id, row.low])
        if row.klass == ROLL:
            main = c.main()
            (m,) = dice.roll(1, len(main), label="class")
            base = main[m - 1]
        elif row.klass:
            base = row.klass
        if not row.table:
            break
        table = c.tables[row.table]
    return {"rows": rows, "base": base}


def _ready_facts(c: Creation, pack: Any, hero: Ready) -> tuple[str, ...]:
    draft = hero.draft
    kit = draft["kit"]
    return (
        f"Class: {c.classes[draft['class']].name}",
        *(f"{pack.abilities[a].name}: {draft['abilities'][a]:+d}" for a in ABILITY_IDS),
        f"HP: {kit['hp']}",
        *(f"{f}: {pack.features[f].text}" for f in kit["features"]),
        f"Carries: {', '.join(kit['lines'][:-1])}",
    )


def _class_facts(klass: Klass, pack: Any) -> tuple[str, ...]:
    mods = ", ".join(f"{pack.abilities[a].name} {v:+d}" for a, v in klass.abilities.items())
    return tuple(
        x
        for x in (
            mods,
            f"HP: Toughness + {klass.hp}",
            f"Luck die: d{klass.luck_die}",
        )
        if x
    )


def apply(c: Creation, pack: Any, draft: JSON, step: str, choice: str, dice: Dice) -> JSON:
    draft = dict(draft)
    if step == READY:
        if choice not in c.ready:
            raise CreationError("Pick a hero from the list.")
        kept = {k: draft[k] for k in ("party_size", "name") if draft.get(k)}
        return {**copy.deepcopy(c.ready[choice].draft), READY: choice, **kept}
    if step == "class":
        ids = c.offered()
        if choice == ROLL:
            (n,) = dice.roll(1, len(ids), label="class")
            choice = ids[n - 1]
        if choice not in ids:
            raise CreationError("Pick a class from the list.")
        if draft.get("class") != choice:  # a new class rolls abilities and gear afresh
            stale = ("abilities", "kit", "calling", READY, "facts")
            draft = {k: v for k, v in draft.items() if k not in stale}
        draft["class"] = choice
        if c.classes[choice].kinds and "calling" not in draft:
            draft["calling"] = calling(c, c.classes[choice], dice)
        return draft
    if step == "abilities":
        klass = _base(c, draft)
        if klass is None:
            raise CreationError("Choose a class first.")
        if draft.get("abilities"):
            raise CreationError("The abilities are already rolled.")
        extra: dict[str, int] = {}
        for _, row in _calling_rows(c, draft):
            for ability, change in row.abilities.items():
                extra[ability] = extra.get(ability, 0) + change
        draft["abilities"] = _abilities(klass, pack, dice, extra)
        return draft
    if step == "kit":
        klass = _base(c, draft)
        if klass is None or not draft.get("abilities"):
            raise CreationError("Roll the abilities first.")
        if draft.get("kit"):
            raise CreationError("The gear is already rolled.")
        draft["kit"] = _kit(c, pack, klass, draft["abilities"], dice, _calling_rows(c, draft))
        return draft
    if step.startswith("trait:") and step[6:] in c.traits:
        table = c.tables[step[6:]]
        if choice == ROLL:
            (number,) = dice.roll(1, table.die, label=table.id)
            choice = str(table.row(number).low)
        if not choice.isdigit() or not any(r.low == int(choice) for r in table.rows):
            raise CreationError("Pick a row from the table.")
        traits = dict(draft.get("traits") or {})
        traits[table.id] = int(choice)
        draft["traits"] = traits
        return draft
    if step == "name":
        names = c.tables.get(c.names)
        if choice == ROLL and names is not None:
            choice = _roll_name(names, dice)
        text = " ".join(choice.split())
        if not 1 <= len(text) <= 100:
            raise CreationError("A name is 1 to 100 characters.")
        draft["name"] = text
        return draft
    raise CreationError(f"No step {step!r}.")


def _roll_name(names: Table, dice: Dice) -> str:
    (number,) = dice.roll(1, names.die, label="name")
    return names.row(number).text


def _abilities(
    klass: Klass, pack: Any, dice: Dice, extra: dict[str, int] | None = None
) -> dict[str, int]:
    low, high = pack.ability_range
    out = {}
    for ability in ABILITY_IDS:
        name = pack.abilities[ability].name
        if klass.best_of_four:
            rolls = sorted(dice.roll(4, 6, label=name), reverse=True)[:3]
        else:
            rolls = list(dice.roll(3, 6, label=name))
        value = pack.modifier(sum(rolls)) + klass.abilities.get(ability, 0)
        value += (extra or {}).get(ability, 0)
        out[ability] = max(low, min(high, value))
    return out


def _count(dice: Dice, spec: Roll, label: str) -> int:
    if not spec.count:
        return spec.bonus
    return sum(dice.roll(spec.count, spec.sides, label=label)) + spec.bonus


def _take(c: Creation, table: Table, number: int, dice: Dice, kit: JSON, depth: int = 0) -> None:
    """Add a table row to the kit. Only what a row lists under `items` is carried, so a row
    that names a possession (a pet, a trinket) lists it there too."""
    row = table.row(number)
    _add(table, row, dice, kit)
    if row.table and depth < 3:
        sub = c.tables[row.table]
        (n,) = dice.roll(1, sub.die, label=sub.id)
        _take(c, sub, n, dice, kit, depth + 1)


def _add(table: Table, row: Row, dice: Dice, kit: JSON, line: bool = True) -> None:
    if line:
        kit["lines"].append(f"{table.id.capitalize()}: {row.text}" if row.text else table.id)
    for item, spec in row.items.items():
        count = _count(dice, spec, item)
        if count > 0:
            kit["items"][item] = kit["items"].get(item, 0) + count
    for key in ("weapon", "armor", "hat"):
        if getattr(row, key):
            kit[key] = getattr(row, key)
    if row.silver is not None:
        kit["silver"] += _count(dice, row.silver, "silver") * row.silver_times
    if row.feature:
        kit["features"].append(row.feature)
    for flag, key in ((row.relic, "relics"), (row.ritual, "rituals")):
        if flag:
            kit[key] = [*kit.get(key, []), True]  # chosen in _kit, where the pack is known


def random_prayer(pack: Any, known: list[str], dice: Dice) -> str:
    """A prayer the character doesn't know yet, or "" when they know them all."""
    prayers = pack.magic.prayers if pack.magic is not None else {}
    left = [p for p in prayers if p not in known]
    if not left:
        return ""
    (n,) = dice.roll(1, len(left), label="prayer")
    return left[n - 1]


def next_spell(pack: Any, known: dict[str, int], dice: Dice, new_only: bool = False) -> str:
    """A spell rolled from the whole list: one not yet at its top rank (or, with
    ``new_only``, not yet known). A roll that can't be used is rolled again."""
    spells = pack.magic.spells if pack.magic is not None else {}
    names = list(spells)
    usable = [n for n in names if n not in known or (not new_only and known[n] < len(spells[n]))]
    if not usable:
        return ""
    for _ in range(20):
        (n,) = dice.roll(1, len(names), label="spell")
        if names[n - 1] in usable:
            return names[n - 1]
    (n,) = dice.roll(1, len(usable), label="spell")
    return usable[n - 1]


def _kit(
    c: Creation,
    pack: Any,
    klass: Klass,
    abilities: dict[str, int],
    dice: Dice,
    calling: list[tuple[Table, Row]] | None = None,
) -> JSON:
    kit: JSON = {"lines": [], "items": {}, "silver": 0, "features": [], "prayers": [], "spells": {}}
    for table, row in calling or ():  # already rolled with the class
        _add(table, row, dice, kit, line=False)
    for tid in c.gear:
        table = c.tables[tid]
        (n,) = dice.roll(1, table.die, label=tid)
        _take(c, table, n, dice, kit)
    for tid, die in (
        (c.weapons, klass.weapon_die),
        (c.clothing, klass.clothing_die),
        (c.hats, klass.hat_die),
    ):
        if die > 0:
            (n,) = dice.roll(1, die, label=tid)
            _take(c, c.tables[tid], n, dice, kit)
    if klass.weapon:
        kit["weapon"] = klass.weapon
        kit["lines"].append(f"Weapon: {klass.weapon}")
    for item, spec in klass.items.items():
        count = _count(dice, spec, item)
        if count > 0:
            kit["items"][item] = kit["items"].get(item, 0) + count
    kit["features"].extend(klass.grants)
    for tid in klass.features:
        table = c.tables[tid]
        (n,) = dice.roll(1, table.die, label=tid)
        _take(c, table, n, dice, kit)
    for _ in range(klass.prayers):
        prayer = random_prayer(pack, kit["prayers"], dice)
        if prayer:
            kit["prayers"].append(prayer)
            kit["lines"].append(f"Prayer: {prayer}")
    for _ in range(klass.spells):
        spell = next_spell(pack, {k: 1 for k in kit["spells"]}, dice, new_only=True)
        if spell:
            kit["spells"][spell] = 1
            kit["lines"].append(f"Spell: {spell}")
    _magic_finds(pack, kit, dice)
    weapon = pack.gear.weapons.get(kit.get("weapon", ""))
    if weapon is not None and weapon.gun and pack.gear.shot:
        shot = max(0, c.shot + abilities.get("presence", 0))
        kit["items"][pack.gear.shot] = kit["items"].get(pack.gear.shot, 0) + shot
        kit["lines"].append(f"{shot} {pack.gear.shot}")
    hp = abilities.get("toughness", 0) + _count(dice, klass.hp, "HP")
    kit["hp"] = max(1, hp)
    (luck,) = dice.roll(1, klass.luck_die, label="luck")
    kit["luck"] = luck
    kit["lines"].append(f"HP {kit['hp']}, luck {luck}")
    if kit["silver"]:
        kit["lines"].append(f"{kit['silver']} silver")
    return kit


def _magic_finds(pack: Any, kit: JSON, dice: Dice) -> None:
    """Rows that give a random relic (carried) or ritual (known) get one each."""
    magic = pack.magic
    for key, label in (("relics", "relic"), ("rituals", "ritual")):
        wanted, kit[key] = len(kit.pop(key, [])), []
        names = list(getattr(magic, key)) if magic is not None else []
        for _ in range(wanted):
            left = [n for n in names if n not in kit[key]]
            if not left:
                break
            (n,) = dice.roll(1, len(left), label=label)
            kit[key].append(left[n - 1])
            kit["lines"].append(f"{label.capitalize()}: {left[n - 1]}")
    for relic in kit.pop("relics"):
        kit["items"][relic] = kit["items"].get(relic, 0) + 1


def roll_rest(c: Creation, pack: Any, draft: JSON, dice: Dice) -> JSON:
    if not draft.get("class"):
        draft = apply(c, pack, draft, "class", ROLL, dice)
    if not draft.get("abilities"):
        draft = apply(c, pack, draft, "abilities", ROLL, dice)
    if not draft.get("kit"):
        draft = apply(c, pack, draft, "kit", ROLL, dice)
    for tid in c.traits:
        if tid not in (draft.get("traits") or {}) and not draft.get(READY):
            draft = apply(c, pack, draft, f"trait:{tid}", ROLL, dice)
    if not draft.get("name") and c.names:
        draft = apply(c, pack, draft, "name", ROLL, dice)
    return draft


def finish(c: Creation, pack: Any, draft: JSON) -> JSON:
    klass = _base(c, draft)
    kit, abilities = draft.get("kit"), draft.get("abilities")
    if klass is None or not kit or not abilities:
        raise CreationError("Choose a class and roll the abilities and gear first.")
    picked = [t for t in c.traits if t in (draft.get("traits") or {})]
    if len(picked) < len(c.traits) and not draft.get(READY):
        raise CreationError("Pick or roll every table first.")
    if not draft.get("name"):
        raise CreationError("Give your character a name.")
    sheet: JSON = {
        "name": draft["name"],
        **{a: abilities[a] for a in ABILITY_IDS},
        "hp": kit["hp"],
        "max_hp": kit["hp"],
        "luck": kit["luck"],
        "luck_die": klass.luck_die,
        "class": klass.id,
        "items": dict(kit["items"]),
        "coins": {"silver": kit["silver"]},
        "features": list(kit["features"]),
        **({"prayers": list(kit["prayers"])} if kit.get("prayers") else {}),
        **({"rituals": list(kit["rituals"])} if kit.get("rituals") else {}),
        # Shown by the ruleset under the optional class's name (sheet_facts).
        **(
            {
                CALLING: {
                    "class": draft["class"],
                    "kinds": [r.text for _, r in _calling_rows(c, draft) if r.text],
                }
            }
            if draft.get("calling")
            else {}
        ),
        # Kept off the raw sheet: the ruleset shows them with their ranks (sheet_facts).
        **({"_spells": dict(kit["spells"])} if kit.get("spells") else {}),
        # The feature's own words, for the player and the narrator (D-122).
        "feature_text": {
            f: pack.features[f].text for f in kit["features"] if pack.features[f].text
        },
        "traits": [
            {"table": t, "text": c.tables[t].row(int(draft["traits"][t])).text} for t in picked
        ],
        **({FACTS: list(draft["facts"])} if draft.get("facts") else {}),
    }
    weapon = pack.gear.weapons.get(kit.get("weapon", ""))
    if weapon is not None:
        sheet["weapon"] = weapon.name
        if weapon.gun:
            sheet["loaded"] = [weapon.name]
    armor = pack.gear.armor.get(kit.get("armor", ""))
    sheet["armor"] = armor.tier if armor is not None else 0
    if armor is not None:
        sheet["armor_item"] = armor.name
    if kit.get("hat") in pack.gear.hats:
        sheet["hat"] = kit["hat"]
    return sheet
