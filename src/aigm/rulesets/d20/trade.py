"""Buying, selling and haggling with coins (issue #326, D-092).

Prices, supply and services come from the pack's ``[items]``, ``[services]`` and
``[trade]`` tables. Code checks who sells, what supply allows, and the coins, and moves
coins and items. A haggling roll (the pack's ``trade.skill``) sets the next deal's price
with that trader: a success moves it by ``trade.haggle`` percent, a natural success halves
it (doubles it when selling), and a natural failure ends dealing with that trader.
"""

from __future__ import annotations

from math import ceil
from typing import TYPE_CHECKING

from aigm import coins
from aigm.core.names import entity_title
from aigm.core.standing import DISLIKES, LIKES, standing
from aigm.ruleset import ITEM_NAMES, JSON, Action, IntentError, Resolution, StateDelta
from aigm.rulesets.d20 import kit

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm.rulesets.d20 import D20, _Changes
    from aigm.rulesets.d20.pack import ItemRule

BARGAIN = "bargain"
"""The last haggling roll: ``{"with": trader ID or None, "result": GOOD/GREAT/NONE/OFF}``."""
PAID_CARE = "paid_care"
"""The healer a character has paid; that healer's next care of them succeeds."""
DRINKS = "drinks"
"""``{"shift": shift number, "count": drinks}`` for the drink limit."""
GOOD, GREAT, NONE, OFF = "good", "great", "none", "off"
CALLED_WORDS = 8
"""The most words kept of what the story calls goods bought as a listed item."""
PERCENT = (25, 400)
"""The range of a local price change the GM may set, in percent."""


def standing_tilt(rules: D20, skill: str, other: object) -> tuple[list[str], list[str]]:
    """A boon when ``other`` is Friendly or closer to the player, a bane when Unfriendly
    or worse, on a persuasion or haggling roll with them (D-219)."""
    social = {rules.pack.trade.skill, rules.pack.npc.persuasion if rules.pack.npc else None}
    if skill not in social - {None} or not isinstance(other, dict):
        return [], []
    score, name = standing(other), entity_title(other) or "someone"
    if score is not None and score >= LIKES:
        return [f"{name} thinks well of you"], []
    if score is not None and score <= DISLIKES:
        return [], [f"{name} dislikes you"]
    return [], []


def bargain(rules: D20, actor: str, trader: object, success: bool, natural: int | None) -> JSON:
    """What a haggling roll leaves for the next deal (natural 1 and 20 are the extremes)."""
    result = OFF if natural == 20 else GREAT if natural == 1 else GOOD if success else NONE
    return {"with": trader if isinstance(trader, str) else None, "result": result}


def _rule(rules: D20, name: str) -> tuple[str, ItemRule] | None:
    return next(((k, r) for k, r in rules.pack.items.items() if k.lower() == name.lower()), None)


def _service(rules: D20, name: str):  # noqa: ANN202 - the pack's Service
    return next(((k, s) for k, s in rules.pack.services.items() if k.lower() == name.lower()), None)


HIRED = "hired"
"""Kept on a hired bodyguard: who hired them and the clock when the hire ends (ch6-59)."""
GROOMED = "groomed"
"""The day each bath-like service last healed the character (issue #407), kept by code."""


def tidy(state: JSON, changes: _Changes) -> None:
    """Drop the story's name for goods that are all gone, such as apples eaten (#923)."""
    for eid, char in state["entities"].items():
        names, held = char.get(ITEM_NAMES) or {}, char.get("items") or {}
        if left := {k: v for k, v in names.items() if not held.get(k)}:
            changes.set(eid, ITEM_NAMES, {k: v for k, v in names.items() if k not in left})


def _shift(state: JSON) -> int:
    from aigm.rulesets.d20 import ACTIVITY_TIME  # the clock's rounds per shift

    clock = state.get("clock")
    rounds = clock if isinstance(clock, int) else 0
    return rounds // ACTIVITY_TIME["shift"]


def resolve(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    """Buy or sell with someone present."""
    chars, params, actor = state["entities"], action.params, action.actor
    pack, units = rules.pack, rules.pack.money
    buying = action.kind == "buy"
    who = entity_title(chars[actor]) or actor
    other = rules._present(state, params.get("trader"), "trader", (actor,))
    them = entity_title(chars[other]) or other
    count = params.get("count", 1)
    if type(count) is not int or not 1 <= count <= 99:
        raise IntentError("count must be a whole number from 1 to 99")
    if not units:
        raise IntentError("this rules pack has no money")
    found = _rule(rules, str(params.get("item", "")))
    service = _service(rules, str(params.get("item", ""))) if buying else None
    if found is None and service is None:
        raise IntentError(f"the rules give {params.get('item')!r} no price")
    deal = chars[actor].get(BARGAIN) or {}
    if deal.get("with") in (None, other) and deal.get("result") == OFF:
        raise IntentError(f"{them} won't deal with {who} after the last haggling")
    percent = params.get("price_percent", 100)
    if type(percent) is not int or not PERCENT[0] <= percent <= PERCENT[1]:
        raise IntentError(f"price_percent must be from {PERCENT[0]} to {PERCENT[1]}")
    if percent != 100 and not str(params.get("price_reason") or "").strip():
        raise IntentError("a local price change needs a reason")
    if found is not None:
        name, rule = found
        if rule.price is None:
            raise IntentError(f"{name} can't be bought or sold for coins")
        base = rule.price
    else:
        name, rule, base = service[0], None, service[1].price
    if buying and rule is not None:
        supply = rule.supply
        if supply == "unique":
            raise IntentError(f"{name} is unique: it is found, never bought")
        if supply == "rare" and not params.get("special_order"):
            raise IntentError(f"{name} is rare: it must be ordered specially")
        if supply == "uncommon" and not (params.get("maker") or params.get("special_order")):
            raise IntentError(f"{name} is uncommon: only its maker sells it")
    haggle = deal.get("result") if deal.get("with") in (None, other) else None
    factor = percent / 100
    if haggle == GOOD:
        factor *= (100 - pack.trade.haggle) / 100 if buying else (100 + pack.trade.haggle) / 100
    elif haggle == GREAT:
        factor *= 0.5 if buying else 2
    if not buying:
        poor = (w := pack.weapons.get(name)) is not None and w.inferior  # D-140: a tenth
        factor *= 0.1 if poor else pack.trade.sell / 100
    total = ceil(base * count * factor) if buying else int(base * count * factor)
    mine = coins.purse(chars[actor], units)
    called = ""
    deltas: list[StateDelta] = []
    items = dict(chars[actor].get("items") or {})
    if buying:
        if not coins.pay_worth(mine, total, units):
            have = coins.words(coins.worth(mine, units), units)
            raise IntentError(f"{who} has {have}, and it costs {coins.words(total, units)}")
        theirs = coins.purse(chars[other], units)
        coins.add(theirs, total, units)
        deltas.append(StateDelta("set", other, coins.COINS, theirs))
        if rule is not None:
            items[name] = items.get(name, 0) + count
            if full := kit.overfull(rules, items):  # special arrows need room (D-140)
                raise IntentError(f"{who} has no room for them: {full}")
            deltas.append(StateDelta("set", actor, "items", items))
            # Apples priced as a ration stay apples in the story (#923).
            called = " ".join(str(params.get("called") or "").split()[:CALLED_WORDS])
            called = "" if called.lower() == name.lower() else called
            if called:
                names = {**(chars[actor].get(ITEM_NAMES) or {}), name: called}
                deltas.append(StateDelta("set", actor, ITEM_NAMES, names))
    else:
        key = next((k for k in items if k.lower() == name.lower()), None)
        if key is None or items[key] < count:
            raise IntentError(f"{who} doesn't carry {count} {name}")
        items[key] -= count
        deltas.append(StateDelta("set", actor, "items", {k: n for k, n in items.items() if n}))
        coins.add(mine, total, units)
    deltas.append(StateDelta("set", actor, coins.COINS, mine))
    if haggle is not None:
        deltas.append(StateDelta("set", actor, BARGAIN, None))
    details: JSON = {"price": coins.words(total, units)}
    verb = "buys" if buying else "sells"
    what = f"{name} ({called})" if called else name
    summary = f"{who} {verb} {count} {what} {'from' if buying else 'to'} {them} for "
    summary += coins.words(total, units)
    if haggle in (GOOD, GREAT):
        summary += " after haggling"
    if service is not None:
        extra, note = _effect(rules, state, actor, other, service[1], count, params, service[0])
        deltas += extra
        summary += note
    return Resolution(True, summary, deltas, details)


def _hire(
    rules: D20,
    state: JSON,
    actor: str,
    seller: str,
    service,  # noqa: ANN001 - the pack's Service
    count: int,
    params: JSON,
) -> tuple[list[StateDelta], str]:
    """A hired bodyguard: the seller, or someone present they send, travels with the party
    as a companion with the service's foe sheet stats, for ``limit`` days a payment."""
    from aigm.rulesets.d20 import DAY, _Changes

    chars = state["entities"]
    guard = params.get("guard") or seller
    here = (state.get("scene") or {}).get("present", [])
    party = state.get("party") or [actor]
    if guard not in chars or guard not in here or guard in party:
        raise IntentError("name the bodyguard: someone present, not in the party")
    sheet = rules.pack.foes.get(service.sheet or "")
    if sheet is None:
        raise IntentError("this rules pack has no stats for a bodyguard")
    changes = _Changes(state)
    if "attack" not in chars[guard] and "foe_kind" not in chars[guard]:
        rules._copy_sheet(changes, guard, service.sheet, sheet)
    days = count * max(service.limit, 1)
    until = state.get("clock", 0) + days * DAY
    changes.set(guard, "companion", True)
    changes.set(guard, HIRED, {"by": actor, "until": until})
    return changes.deltas, f"; {changes.name(guard)} guards the party for {days} days"


def expire(state: JSON, changes: _Changes, end: int) -> list[str]:
    """Hired bodyguards whose hire has run out leave the party."""
    lines = []
    for eid, char in state["entities"].items():
        hire = char.get(HIRED)
        if isinstance(hire, dict) and hire.get("until", 0) <= end:
            changes.set(eid, "companion", False)
            changes.set(eid, HIRED, None)
            lines.append(f"{changes.name(eid)}'s hire as a bodyguard ends")
    return lines


def _effect(
    rules: D20,
    state: JSON,
    actor: str,
    seller: str,
    service,  # noqa: ANN001 - the pack's Service
    count: int,
    params: JSON,
    name: str = "",
) -> tuple[list[StateDelta], str]:
    """A paid healer's care that will succeed, drinks past the limit giving a condition, or
    a bath or haircut that heals a condition."""
    chars = state["entities"]
    if service.effect == "groom":  # once in `limit` days it heals a condition (issue #407)
        char, day = chars[actor], _shift(state) // 4
        last = (char.get(GROOMED) or {}).get(name)
        if isinstance(last, int) and day - last < max(service.limit, 1):
            raise IntentError(f"{name} helps only once in {max(service.limit, 1)} days")
        conditions = list(char.get("conditions") or [])
        healed = conditions.pop(0) if conditions else None
        deltas = [StateDelta("set", actor, GROOMED, {**(char.get(GROOMED) or {}), name: day})]
        if healed is None:
            return deltas, ""
        deltas.append(StateDelta("set", actor, "conditions", conditions))
        return deltas, f"; it heals {healed}"
    if service.effect == "bodyguard":
        return _hire(rules, state, actor, seller, service, count, params)
    if service.effect == "healer":
        patient = params.get("patient") or actor
        if patient not in chars:
            raise IntentError("name who the healer tends")
        return [StateDelta("set", patient, PAID_CARE, seller)], (
            f"; {entity_title(chars[seller]) or seller}'s care will succeed"
        )
    if service.effect == "meal":  # food for the day (issue #365)
        from aigm.rulesets.d20 import _Changes, needs

        changes = _Changes(state)
        needs.fed(changes, actor)
        return changes.deltas, ""
    if service.effect == "lodging":  # a night at an inn (issue #374)
        from aigm.rulesets.d20.camp import LODGING

        day = _shift(state) // 4
        return [StateDelta("set", actor, LODGING, {"day": day, "snore": service.snore})], (
            "; a bed for the night"
        )
    if service.effect != "drink" or not service.limit:
        return [], ""
    char, shift = chars[actor], _shift(state)
    drunk = char.get(DRINKS) if isinstance(char.get(DRINKS), dict) else {}
    before = drunk.get("count", 0) if drunk.get("shift") == shift else 0
    after = before + count
    deltas = [StateDelta("set", actor, DRINKS, {"shift": shift, "count": after})]
    over = max(0, after - max(before, service.limit))
    allowed = rules.pack.trade.drunk
    if not over or not allowed:
        return deltas, ""
    chosen = params.get("condition")
    if chosen is not None and chosen not in allowed:
        raise IntentError(f"too much drink gives one of: {', '.join(allowed)}")
    first = (chosen,) if chosen else ()
    has = list(char.get("conditions") or [])
    for _ in range(over):  # the drinker's pick, the pack's list, then the next unmarked one
        new = next((c for c in (*first, *allowed, *rules.pack.conditions) if c not in has), None)
        if new is not None:
            has.append(new)
    if has != list(char.get("conditions") or []):
        deltas.append(StateDelta("set", actor, "conditions", has))
    return deltas, f"; one too many: {', '.join(has)}"
