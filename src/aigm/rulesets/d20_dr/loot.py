"""What other ships carry, and what a captain's cabin holds (D-268, issue #980).

All of it is optional and comes from the rules pack:

- ``[sea.goods.<name>]``: trade goods. ``price`` is the silver one cargo slot is worth,
  ``text`` a few words for the GM, and ``most`` the most slots of rare goods one ship carries.
  With any listed, a ship met at sea carries only these.
- ``[sea.loot.<kind>]``: a kind of ship to rob. ``full`` is the least and the most of her hold
  that is full, in percent; ``text`` what such a ship tends to carry; ``goods`` the only trade
  goods she may carry (left out, all of them); ``silver`` the dice for the chest in her cabin,
  times ``silver_times``; ``relic`` the chance of a relic in it, in percent with at most one
  decimal. ``stores`` is the dice for the days of food, of water and of rum she has to spare,
  ``timber`` for the hull her timber mends, and ``join`` for how many of her crew would sail
  with the party once it has captured them (D-290).
- ``relic_rise``, in ``[sea]``: how much each cabin without a relic adds to the next chance.
- ``loot = "<kind>"`` on a ship type, or on a meeting for all of its ships.

How full she is, is rolled when she is first sighted; the GM picks the goods then, before
anyone fights her. The block keeps ``laden``, the full slots still without goods.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from aigm.core.names import entity_title
from aigm.dice import BACKGROUND, Dice
from aigm.ruleset import JSON, IntentError
from aigm.rulesets.d20_dr import hold
from aigm.rulesets.d20_dr.purse import purse
from aigm.rulesets.d20_dr.rolls import Roll, roll, roll_of

if TYPE_CHECKING:
    from aigm.rulesets.d20_dr.pack import RulesPack
    from aigm.rulesets.d20_dr.sea import Sea
    from aigm.rulesets.d20_dr.sheet import Changes
    from aigm.rulesets.d20_dr.ships import ShipType

CABINS = "cabins"
"""On a character: how many cabins the party has searched ``since`` it last found a relic in
one, and the ``relics`` it ever found in them."""
PAPERS = ("letter", "manifest", "chart")
"""The one document in every cabin. What it says is the GM's."""
CABIN = "cabin"
"""The place the party went through, as the ship's block keeps it."""


@dataclass(frozen=True)
class Goods:
    price: int
    text: str = ""
    most: int = 0
    """The most slots of it one ship carries; 0 for any number."""


@dataclass(frozen=True)
class Kind:
    full: tuple[int, int]
    text: str = ""
    silver: Roll | None = None
    silver_times: int = 1
    relic: int = 0
    """In tenths of a percent."""
    stores: Roll | None = None
    timber: Roll | None = None
    join: Roll | None = None
    goods: tuple[str, ...] = ()
    """The trade goods it may carry; empty for all of them."""


PIRATE = "pirate"
"""The kind of prize a captain's own ship is, when the pack has it (D-374)."""


def _tenths(value: object, where: str) -> int:
    tenths = round(value * 10) if type(value) in (int, float) else -1  # type: ignore[operator]
    if not 0 <= tenths <= 1000 or tenths != value * 10:  # type: ignore[operator]
        raise ValueError(f"{where} is a percentage with at most one decimal")
    return tenths


def read(sea: Mapping[str, Any]) -> dict[str, Any]:
    """The pack's goods and kinds of ship, as fields of ``Sea``."""
    goods, kinds = {}, {}
    for name, row in sea.get("goods", {}).items():
        price = row.get("price") if isinstance(row, dict) else None
        if type(price) is not int or price < 1:
            raise ValueError(f"sea.goods.{name}.price must be a whole number of 1 or more")
        if type(most := row.get("most", 0)) is not int or most < 0:
            raise ValueError(f"sea.goods.{name}.most must be a whole number of 1 or more")
        try:
            goods[hold.named(name)] = Goods(price, str(row.get("text", "")), most)
        except IntentError as why:
            raise ValueError(f"sea.goods.{name}: {why}") from why
    for name, row in sea.get("loot", {}).items():
        at = f"sea.loot.{name}"
        full = row.get("full") if isinstance(row, dict) else None
        if (
            not isinstance(full, list)
            or len(full) != 2
            or any(type(n) is not int for n in full)
            or not 0 <= full[0] <= full[1] <= 100
        ):
            raise ValueError(f"{at}.full is the least and the most, in percent")
        times = row.get("silver_times", 1)
        if type(times) is not int or times < 1:
            raise ValueError(f"{at}.silver_times must be 1 or more")
        carries = row.get("goods", [])
        if not isinstance(carries, list) or any(what not in goods for what in carries):
            raise ValueError(f"{at}.goods lists names from sea.goods")
        if goods and all(goods[what].most for what in carries or goods):
            raise ValueError(f"{at} must be able to carry one of the goods without a most")
        rolls = ("silver", "stores", "timber", "join")
        kinds[name] = Kind(
            (full[0], full[1]),
            str(row.get("text", "")),
            silver_times=times,
            relic=_tenths(row.get("relic", 0), f"{at}.relic"),
            goods=tuple(carries),
            **{key: roll_of(row[key], f"{at}.{key}") for key in rolls if key in row},
        )
    rise = _tenths(sea.get("relic_rise", 0), "sea.relic_rise")
    return {"goods": goods, "loot": kinds, "relic_rise": rise}


def kind_of(sea: Sea | None, types: Mapping[str, ShipType], block: JSON) -> Kind | None:
    """What kind of prize a ship is, or ``None`` for one that isn't worth robbing."""
    return sea.loot.get(block.get("loot") or types[block["type"]].loot) if sea else None


def lade(sea: Sea, types: Mapping[str, ShipType], block: JSON, dice: Dice, name: str) -> JSON:
    """The entries of the block of a ship nobody has looked at yet: how much she carries."""
    kind, slots = kind_of(sea, types, block), types[block["type"]].cargo
    if kind is None or not slots or block.get("cargo") or {"hold", "laden"} & set(block):
        return {}
    low, high = kind.full
    (n,) = dice.roll(1, high - low + 1, label=f"{BACKGROUND}how full {name} is")
    return entries({}, (slots * (low + n - 1) + 50) // 100)


def carried(sea: Sea | None, kind: Kind | None) -> dict[str, Goods]:
    """The trade goods a ship of this kind may carry; empty when the pack lists none."""
    goods = sea.goods if sea is not None else {}
    return {what: goods[what] for what in (kind.goods if kind else ()) or goods}


def tends(kind: Kind | None) -> str:
    """What such a ship tends to carry, for the GM."""
    if kind is None:
        return ""
    only = f"She carries only: {', '.join(kind.goods)}." if kind.goods else ""
    return " ".join(part for part in (kind.text, only) if part)


def rides(block: JSON) -> str:
    """How deep she lies, which anyone who sees her can tell."""
    full = block.get("laden", 0) + block["cargo"]
    if full * 3 <= block["cargo_max"]:
        return "rides high, with little or no cargo"
    heavy = full * 3 > block["cargo_max"] * 2
    return "lies low in the water, heavily laden" if heavy else "is about half laden"


def entries(held: dict[str, int], laden: int) -> JSON:
    """A block's entries for these goods and the full slots still without any."""
    return {**hold.filled(held), "laden": laden} if held or not laden else {"laden": laden}


def looted(block: JSON) -> list[str]:
    """The places aboard her that the party has already been through."""
    return list(block.get("looted") or ())


def cabin(sea: Sea | None, types: Mapping[str, ShipType], block: JSON) -> bool:
    """Whether she has a captain's cabin nobody has searched yet."""
    return kind_of(sea, types, block) is not None and CABIN not in looted(block)


def search(
    pack: RulesPack,
    changes: Changes,
    ship: str,
    block: JSON,
    actor: str,
    pcs: Sequence[str],
    dice: Dice,
) -> list[str]:
    """The captain's cabin, once for each ship: silver, one document and rarely a relic.
    Returns what was found."""
    kind = kind_of(pack.sea, pack.ships, block)
    assert kind is not None and pack.sea is not None  # see `cabin`
    name = changes.name(ship)
    changes.set(ship, "ship", {**changes[ship]["ship"], "looted": [*looted(block), CABIN]})
    silver = 0
    if kind.silver is not None:
        silver = max(0, roll(dice, kind.silver, f"{name} chest")) * kind.silver_times
        purse(changes, changes[actor]["own_ship"], (), actor).earn(silver)
    paper = PAPERS[dice.roll(1, len(PAPERS), label=f"{BACKGROUND}the document")[0] - 1]
    items = dict(changes[actor].get("items") or {})
    called = f"{paper} from {entity_title(changes[ship]) or ship}"
    items[called] = items.get(called, 0) + 1
    coins = [f"{silver} silver"] * bool(silver)
    parts = [*coins, f"an unread {paper}"]
    changes.notes.append(f"In the cabin of {name}: {' and '.join([*coins, f'a {paper}'])}.")
    if relic := _relic(pack, changes, kind, pcs, dice):
        items[relic] = 1
        parts.append(relic)
        changes.notes.append(f"Among it lies a relic: {relic}.")
    changes.set(actor, "items", items)
    return parts


def _relic(
    pack: RulesPack, changes: Changes, kind: Kind, pcs: Sequence[str], dice: Dice
) -> str | None:
    """The relic in a cabin, by a chance that rises with every cabin that had none. One that
    somebody has, or that a cabin has given before, is not found."""
    assert pack.sea is not None
    held = {item for eid in changes.ids() for item in changes[eid].get("items") or {}}
    logs = [changes[eid][CABINS] for eid in changes.ids() if CABINS in changes[eid]]
    found = sorted({name for log in logs for name in log["relics"]})
    left = [n for n in (pack.magic.relics if pack.magic else ()) if n not in {*held, *found}]
    if not left or not kind.relic:
        return None
    since = max((log["since"] for log in logs), default=0)
    (n,) = dice.roll(1, 1000, label=f"{BACKGROUND}a relic in the cabin")
    relic = None
    if n <= kind.relic + pack.sea.relic_rise * since:
        relic = left[dice.roll(1, len(left), label="which relic")[0] - 1]
        found.append(relic)
    for eid in changes.ids():  # the whole party shares one log
        if eid in pcs or CABINS in changes[eid]:
            changes.set(eid, CABINS, {"since": 0 if relic else since + 1, "relics": found})
    return relic


def log_ok(value: object) -> bool:
    return (
        isinstance(value, dict)
        and set(value) == {"since", "relics"}
        and type(value["since"]) is int
        and value["since"] >= 0
        and isinstance(value["relics"], list)
        and all(isinstance(name, str) for name in value["relics"])
    )


def stores(kind: Kind, changes: Changes, mine: str, block: JSON, other: str, dice: Dice) -> str:
    """Her food, water and rum go to the party's ship, and her timber mends its hull as far as
    that can be done at sea. Returns what was taken, or nothing."""
    held, name, found = dict(changes[mine]["ship"]), changes.name(other), ""
    if kind.stores is not None:
        days = {s: max(0, roll(dice, kind.stores, f"{name} {s}")) for s in ("food", "water", "rum")}
        held |= {store: held.get(store, 0) + count for store, count in days.items()}
        food, water, rum = days.values()
        found = f"{food} days of food, {water} of water, {rum} of rum"
        changes.notes.append(f"From the stores of {name}: {found}.")
    if kind.timber is not None and block["hp"] < (cap := block["max_hp"] // 2):
        mended = min(cap - block["hp"], max(0, roll(dice, kind.timber, f"{name} timber")))
        held["hp"] = block["hp"] + mended
        changes.notes.append(
            f"Her timber mends {mended} hull of {changes.name(mine)} (now {held['hp']} of "
            f"{block['max_hp']}; at sea at most half)."
        )
    changes.set(mine, "ship", held)
    return found
