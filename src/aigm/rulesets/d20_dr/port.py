"""The buttons while the party's ship lies in port (D-292, #1004).

Every button is an action that can also be typed; this says what each would cost or bring, from
the same functions that then do it, so the panel never promises something else.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from aigm.ruleset import JSON, Action, Button, IntentError, Panel
from aigm.rulesets.d20_dr import (
    berths,
    captives,
    convoy,
    freight,
    hands,
    hold,
    market,
    nations,
    ships,
    trade,
    yard,
)
from aigm.rulesets.d20_dr.pack import RulesPack
from aigm.rulesets.d20_dr.purse import UNSHARED, Purse, purse
from aigm.rulesets.d20_dr.sea import STORES, Sea, Upgrade
from aigm.rulesets.d20_dr.sheet import Changes

BUTTON = "port:"
ALL = "*"
PRIZE, DELIVER = "@prize", "@freight"
"""The options of the sell button that are no single goods."""
JOIN, HIRE, LEAVE, LAND, BACK = "join", "hire", "leave", "land", "back"
"""The options of the crew button that share no silver."""
STAY = 365
"""More days than any work on a hull takes: until it is whole or the silver is gone."""
STORES_DAYS = (10, 30)


def ship_here(state: JSON, actor: str) -> str | None:
    """The actor's own ship, when they are aboard it or in the port it lies in."""
    entities, ship = state["entities"], state["entities"][actor].get("own_ship")
    if not isinstance(ship, str) or ship not in entities:
        return None
    # The sea she sails on is no place to meet her: only a port is.
    berth = entities[ship].get("inside") if yard.in_port(Changes(state), ship) else None
    spot, seen = (state.get("scene") or {}).get("location"), set()
    while isinstance(spot, str) and spot in entities and spot not in seen:
        if spot in (ship, berth):
            return ship
        seen.add(spot)
        spot = entities[spot].get("inside")
    return None


def panel(state: JSON, actor: str, pack: RulesPack) -> Panel | None:
    """What the party can do for its ship in port, or ``None`` anywhere else. All of the party
    pays and shares, also who isn't in the scene, as when the button is pressed."""
    ship, changes = ship_here(state, actor), Changes(state)
    if ship is None or pack.sea is None or state.get("fight") or not yard.in_port(changes, ship):
        return None
    if berths.captain(changes, ship) is not None:
        return None  # her captain sees to all of it (D-382)
    block = ships.block(changes[ship], pack.ships)
    if block is None or block.get("sunk") or block.get("boarded"):
        return None
    everyone = convoy.everyone(changes, block, pack.ships)
    money = purse(changes, ship, state.get("party") or (), actor)
    yard_sea = nations.prices(pack.sea, changes, ship)
    here = market.at(pack.sea, changes, ship)
    shut = nations.refuses(changes, ship)
    sell = _sell(here, pack, changes, ship, block, shut)
    if not any(button.id == "sell" for button in sell):
        sell = [*sell, _carry(changes, ship, block, shut)]
    found = [
        *sell,
        *_buy(here, block, everyone, money, shut),
        *_mend(yard_sea, block, money, shut, changes.clock),
        _upgrade(yard_sea, state, block, money, shut),
        *_crew(pack.sea, changes, block, everyone, money, shut),
    ]
    buttons = tuple(replace(b, id=BUTTON + b.id) for b in found if b is not None)
    return Panel("Port", (), buttons, note=f"Silver: {money.silver():,}")


def press(actor: str, button: str, option: str | None) -> Action:
    what = button.removeprefix(BUTTON)
    if what == "sell" and option == PRIZE:
        return Action("sell_prize", actor, {})
    if what == "carry" or option == DELIVER:
        return Action("freight", actor, {"to": option} if what == "carry" else {})
    if what == "sell":
        return Action("sell_cargo", actor, {} if option == ALL else {"what": option})
    if what == "mend":
        work, _, by = str(option).partition(":")
        return Action("repair_ship", actor, {"work": work, "by": by, "days": STAY})
    if what == "buy" and str(option).isdigit():
        return Action("provision", actor, dict.fromkeys(STORES, int(option or 0)))
    if what == "buy":
        return Action("buy_cargo", actor, {"what": option})
    if what == "upgrade":
        return Action("upgrade_ship", actor, {"upgrade": option})
    if option == JOIN:
        return Action("captives", actor, {"way": captives.JOIN})
    if option == HIRE:
        return Action("hire_crew", actor, {})
    if option in (LAND, BACK):
        return Action("landing_party", actor, {"count": 0} if option == BACK else {})
    if option == LEAVE:
        return Action("crew_event", actor, {"event": "shore_leave"})
    return Action("share_plunder", actor, {"crew": option})


def _silver(count: int) -> str:
    return f"{count:,} silver"


def _days(count: int) -> str:
    return f"{count} day{'' if count == 1 else 's'}"


def _capital(name: str) -> str:
    return name[:1].upper() + name[1:]


def _pick(
    id: str,
    label: str,
    rows: Sequence[tuple[str, str, str]],
    why: str,
    roll: str = "",
    lists: Sequence[tuple[tuple[str, str], ...]] = (),
    go: str = "Take",
) -> Button:
    """A button with ``rows`` of (option, label, what it costs or brings) to pick from. One
    row alone is done by the button itself, which then says what that costs."""
    if len(rows) == 1 and not lists:
        roll = rows[0][2] or roll
    return Button(
        id,
        label,
        not why,
        why,
        tuple((value, name) for value, name, _ in rows),
        roll=roll,
        option_rolls=tuple(says for _, _, says in rows),
        option_lists=tuple(lists),
        go=go,
    )


def _sell(
    sea: Sea, pack: RulesPack, changes: Changes, ship: str, block: JSON, shut: str
) -> list[Button | None]:
    """One button for all there is to sell: the cargo, and the prize the ship brings."""
    stock, prize = trade.for_sale(sea, block), convoy.brought(changes, block, pack.ships)
    worth = {what: trade.worth(sea, block, what, n) for what, n in stock.items()}
    total = f"{hold.slots(sum(stock.values()))} · {_silver(sum(worth.values()))}"
    rows = [(w, _capital(w), f"{hold.slots(n)} · {_silver(worth[w])}") for w, n in stock.items()]
    lists: list[tuple[tuple[str, str], ...]] = [()] * len(rows)
    if len(rows) > 1:
        lists.insert(0, (*((name, says) for _, name, says in rows), ("Total", total)))
        rows.insert(0, (ALL, "Sell all cargo", total))
    label, go, refused = "Sell cargo", "Sell", []
    if prize is not None:
        why = shut or refuses(changes, ship, prize[0])
        name, silver = (
            convoy.title(changes, prize[0]),
            convoy.worth(sea, pack.ships, block, prize[1]),
        )
        if why:
            refused = [Button("prize", "Sell prize", False, why)]
        else:
            slots, _ = convoy.cargo(sea, block, prize[1])
            hers = [("Her cargo", hold.slots(slots))] if slots else []
            state = ("Hull", _capital(convoy.shape(prize[1])[0]))
            if gone := convoy.homeless(block, prize):
                hers.append(("Your crew", f"{gone} leave, no room"))
            lists.append((state, *hers, ("Price", _silver(silver))))
            label = "Sell" if rows else "Sell prize"
            both = dict(stock)  # sold together, they share what the port wants
            for what, slots in hold.goods(prize[1]).items():
                hold.add(both, what, slots)
            cargo = sum(trade.worth(sea, block, what, n) for what, n in both.items())
            total = _silver(convoy.hull(pack.ships, prize[1]) + cargo)
            total = f"Cargo and prize · {total}" if rows else total
            rows.append((PRIZE, name, _silver(silver)))
    if due := freight.due_here(changes, ship, block):
        says = _silver(due["due"])
        if rows:
            label = "Sell or deliver"
            rows.append((DELIVER, "Deliver freight", says))
        else:
            label, go = "Deliver freight", "Deliver"
            rows.append((DELIVER, "1 slot", says))
        lists += [()] * bool(lists)
    if not rows:
        return refused
    return [_pick("sell", label, rows, shut, total, lists, go), *refused]


def _carry(changes: Changes, ship: str, block: JSON, shut: str) -> Button | None:
    """Freight for another port. It stands where there is nothing to sell, so the drawer keeps
    to its six buttons."""
    rows = [(pid, changes.name(pid), "") for pid in freight.ports(changes, ship)]
    if not rows:
        return None
    why = shut or freight.refuses(changes, block)
    rate = f"{freight.MILE} silver a mile · half now"
    return _pick("carry", "Carry freight", rows, why, rate)


def refuses(changes: Changes, ship: str, prize: str) -> str:
    """Why nobody here buys the prize, though the port trades with the party, or empty."""
    nation = nations.owns(changes, ship, prize)
    return f"{nation} won't buy its own ship" if nation else ""


def _mend(sea: Sea, block: JSON, money: Purse, shut: str, clock: int) -> list[Button]:
    """One button for all the work on the hull that can be done, and the rest with its reason."""
    repair, top = sea.repair, block["max_hp"]
    if repair is None:
        return []
    rows: list[tuple[str, str, str]] = []
    no: dict[str, str] = {}
    broken = "The crew takes no orders" if block.get("broken") else ""

    def offer(work: str, by: str, label: str, name: str, why: str, cost: int, says: str) -> None:
        if why := why or _too_dear(cost, money):
            no.setdefault(name, why)
        else:
            rows.append((f"{work}:{by}", label, says))

    if block["hp"] < top:
        for by, each, why in (
            ("shipwright", repair.shipwright_cost, shut),
            ("crew", repair.crew_cost, broken),
        ):
            if not getattr(repair, by):
                continue
            if money.silver() < each:
                no.setdefault("Mend hull", why or f"Costs {_silver(each)} a hull point")
                continue
            work = yard.hull_work(repair, block, by, top, STAY * top, money.silver())
            label = f"Hull, {by}" if work.hp == top else f"Hull to {work.hp}, {by}"
            says = f"{_silver(work.cost)} · {_days(work.days)}"
            offer("hull", by, label, "Mend hull", why, work.cost, says)
    if repair.armor_days and block["armor"] < block["armor_max"]:
        cost = top * repair.armor_cost
        says = f"{_silver(cost)} · {_days(repair.armor_days)}"
        offer("armor", "shipwright", "Armor", "Mend armor", shut, cost, says)
    slower = yard.fouled(repair, block, clock)
    if slower:
        for by, rate, each, why in (
            ("shipwright", repair.careen_shipwright, repair.careen_cost, shut),
            ("crew", repair.careen_crew, 0, broken),
        ):
            if rate:
                paid = f"{_silver(top * each)} · " if each else ""
                says = f"{paid}{_days(-(-top // rate))}"
                offer("careen", by, f"Clean, {by}", "Clean hull", why, top * each, says)
    done = {value.partition(":")[0] for value, _, _ in rows}
    keys = {"Mend hull": "hull", "Mend armor": "armor", "Clean hull": "careen"}
    left = [Button(keys[name], name, False, why) for name, why in no.items()]
    state = [f"Hull {block['hp']} of {top}"] * (block["hp"] < top)
    state += [f"Speed \N{MINUS SIGN}{-slower}"] * bool(slower)
    mend = [_pick("mend", "Mend ship", rows, "", " · ".join(state))] if rows else []
    return [*mend, *(b for b in left if b.id not in done)]


def _buy(sea: Sea, block: JSON, everyone: JSON, money: Purse, shut: str) -> list[Button]:
    """One button for all that comes aboard for silver: the stores, for ``everyone``, and a slot
    of any goods the port has on sale. What can't be bought stands apart with its reason."""
    costs = {n: trade.stores_cost(sea, everyone, dict.fromkeys(STORES, n)) for n in STORES_DAYS}
    if not sea.stores:
        costs = {}  # no fixed price: the GM says what they cost
    stores = [
        (str(n), _days(n), _silver(cost)) for n, cost in costs.items() if cost <= money.silver()
    ]
    on_sale, free = trade.on_sale(sea, block), hold.free(block)
    goods = [
        (what, _capital(what), _silver(cost) + " · cheap" * cheap)
        for what, (cost, cheap) in on_sale.items()
        if cost <= money.silver()
    ]
    left = []
    if costs and (shut or not stores):
        why = shut or _too_dear(min(costs.values()), money)
        left.append(Button("stores", "Take on stores", False, why))
        stores = []
    if on_sale and (shut or not free or not goods):
        least = min(cost for cost, _ in on_sale.values())
        why = shut or ("" if free else "Hold is full") or f"{_too_dear(least, money)} a slot"
        left.append(Button("goods", "Buy cargo", False, why))
        goods = []
    days = _days(min(block.get(store) or 0 for store in STORES))
    room = f"{free} of {hold.slots(block['cargo_max'])} free"
    if stores and goods:
        rows = [(n, f"Stores, {name}", cost) for n, name, cost in stores] + goods
        return [_pick("buy", "Buy", rows, "", f"Stores for {days} · {room}"), *left]
    if stores:
        return [_pick("buy", "Take on stores", stores, "", f"{days} left"), *left]
    return [*([_pick("buy", "Buy cargo", goods, "", room)] if goods else []), *left]


def _upgrade(sea: Sea, state: JSON, block: JSON, money: Purse, shut: str) -> Button | None:
    fits = [up for up in sea.upgrades.values() if _can_have(up, state, block, money)]
    if not fits:
        return None
    fits.sort(key=lambda up: up.cost)
    costs = {up.id: block["max_hp"] * up.cost for up in fits}
    can = [up for up in fits if costs[up.id] <= money.silver()]
    rows = [(up.id, _capital(up.name), _silver(costs[up.id])) for up in can]
    lists = [(*_brings(up), ("Price", _silver(costs[up.id]))) for up in can]
    least = f"{_capital(fits[0].name)} costs {_silver(costs[fits[0].id])}"
    return _pick("upgrade", "Upgrade ship", rows, shut or ("" if can else least), "", lists, "Buy")


def _can_have(up: Upgrade, state: JSON, block: JSON, money: Purse) -> bool:
    """Whether the shipwright could do it at all, whatever it costs."""
    changes = Changes(state)
    rich = replace(money, changes=changes, paid=block["max_hp"] * up.cost)
    try:
        yard.upgrade({up.id: up}, changes, money.ship, block, {"upgrade": up.id}, rich)
    except IntentError:
        return False
    return True


def _brings(up: Upgrade) -> tuple[tuple[str, str], ...]:
    guns = {gun: _capital(gun.replace("_", " ")) for gun, _ in (*up.damage, *up.attacks)}
    rows = [("Speed", up.speed), ("Agility", up.agility), ("Armor", up.armor)]
    rows += [(f"{guns[gun]} damage", more) for gun, more in up.damage]
    rows += [(f"{guns[gun]} attacks", more) for gun, more in up.attacks]
    out = [(what, f"{more:+d}") for what, more in rows if more]
    return (*out, *((("Ram dice", f"×{up.ram_times}"),) if up.ram_times > 1 else ()))


def _crew(
    sea: Sea, changes: Changes, block: JSON, everyone: JSON, money: Purse, shut: str
) -> list[Button]:
    """One button for all that has to do with the crew. ``everyone`` is the ship's block with
    the hands aboard a prize."""
    away = everyone["crew"] - block["crew"]
    room = captives.berths(block, away)
    rows: list[tuple[str, str, str]] = []
    no: list[Button] = []
    if joining := captives.joining(block, away):
        rows.append((JOIN, "Let prisoners join", f"+{joining} crew"))
    elif block.get(captives.WILLING):
        no.append(Button(JOIN, "Let prisoners join", False, "No room for more crew"))
    if room and sea.hire:
        if count := 0 if shut else trade.hands(sea, room, money.silver()):
            cost = _silver(count * sea.hire)
            rows.append((HIRE, "Hire hands", f"+{count} crew · {cost}"))
        else:
            no.append(
                Button(HIRE, "Hire hands", False, shut or f"Costs {_silver(sea.hire)} a hand")
            )
    low = yard.spirits_now(sea.spirits, block, changes.clock) < 0
    if low and sea.spirits is not None and sea.spirits.shore_leave:
        rows.append((LEAVE, "Shore leave", _days(yard.LEAVE_DAYS)))
    if ashore := block.get(hands.ASHORE):
        rows.append((BACK, "Send hands back", ""))
    elif landing := hands.can_land(block):
        rows.append(
            (LAND, "Take hands ashore", f"{landing} fight{'s' * (landing == 1)} beside you")
        )
    shares = _shares(everyone, len(money.who), money)
    lists = [*([()] * len(rows)), *(list_ for *_, list_ in shares)]
    rows += [(value, label, says) for value, label, says, _ in shares]
    if not rows:
        return no
    now = f"{everyone['crew']} of {block['crew_max']}"
    now += (f" · {ashore} ashore" if ashore else "") + " · low spirits" * low
    return [_pick("crew", "Crew", rows, "", now, lists if shares else (), "Share"), *no]


def _shares(
    block: JSON, pcs: int, money: Purse
) -> list[tuple[str, str, str, tuple[tuple[str, str], ...]]]:
    """The ways to share the silver, as rows, each with the list its pop-up shows."""
    earned, crew = min(block.get(UNSHARED, 0), money.silver()), block["crew"]
    rows = []
    for value, label in (("half", "Share, crew's half"), ("equal", "Share equally")):
        way = trade.split(earned, block, pcs, value == "half") if crew else None
        if way is None or not way.hand:
            continue
        shown = (
            (f"Crew ({crew})", _silver(way.crew)),
            ("Each hand", _silver(way.hand)),
            ("You keep", _silver(way.party)),
        )
        rows.append((value, label, f"You keep {_silver(way.party)}", shown))
    return rows


def _too_dear(cost: int, money: Purse) -> str:
    return "" if cost <= money.silver() else f"Costs {_silver(cost)}"
