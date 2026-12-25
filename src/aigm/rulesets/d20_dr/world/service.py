"""Serving under a captain (D-382, issue #1226).

A party without a ship may sign on with a captain who is here. The intent model only names what
the player does; code answers from what the captain has and thinks of them, always with a
reason. The heroes then sail and fight on the captain's ship, which goes where an order leads
or home to the captain's port. Orders are jobs the captain gives. In port the captain sells what
was taken and pays the shares. The player may leave in port; with an order open it is desertion.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from string import Template

from aigm.core import SCENE_TARGET, GameState, apply_delta
from aigm.core.names import entity_title
from aigm.core.standing import NEUTRAL, RELATIONSHIP, standing
from aigm.dice import BACKGROUND, Dice
from aigm.pipeline import deeds
from aigm.pipeline.deaths import dead
from aigm.pipeline.errands import ERRAND
from aigm.pipeline.extraction import HOME
from aigm.pipeline.jobs import jobs
from aigm.pipeline.relations import price, relationship, start
from aigm.ruleset import (
    JSON,
    UNDER,
    IntentError,
    Ruleset,
    Sails,
    StateDelta,
)
from aigm.rulesets.d20_dr.offers import (
    Berths,
)
from aigm.rulesets.d20_dr.prompts import load_fragment
from aigm.rulesets.d20_dr.world.captains import (
    CAPTAIN,
    CREW,
    ENTRANCES,
    SERVICE,
    VESSEL,
    busy_captains,
    captains,
    captains_name,
    keep_delta,
    lived,
    record_of,
)

SERVE = "serve"
"""The intent's field."""
JOIN, LEAVE = "join", "leave"
REFUSED = ("failed", "dropped")


def service_lines() -> dict[str, str]:
    """What the narrator is told, by its name."""
    lines = load_fragment("service", 1).splitlines()
    return dict(line.split(": ", 1) for line in lines if line)


def serving(state: GameState) -> JSON | None:
    """Whom the party serves: ``{"captain", "ship", "since", "done", "refused", "counted"}``."""
    held = record_of(state).get(SERVICE)
    return held if isinstance(held, dict) else None


def _orders(state: GameState, who: str) -> dict[str, JSON]:
    return {j: r for j, r in jobs(state, ("accepted",)).items() if r["giver"] == who}


def _bound(state: GameState, service: JSON) -> list[str]:
    """The ports the captain lets the ship sail to: where an order leads, and home."""
    who = service["captain"]
    spots = [r["place"] for r in _orders(state, who).values() if r.get("place")]
    spots.append(state.entities[who].attrs.get(HOME))
    found = []
    for spot in spots:
        chain = state.place_chain(spot) if spot in state.entities else []
        port = next((p.id for p in chain if p.attrs.get("scale") == "location"), None)
        if port is not None and port not in found:
            found.append(port)
    return found


def bound_deltas(state: GameState) -> list[StateDelta]:
    """The ship's place kept up with the orders, whenever they may have changed."""
    service = serving(state)
    if service is None or service["ship"] not in state.entities:
        return []
    under = {"captain": service["captain"], "to": _bound(state, service)}
    if state.entities[service["ship"]].attrs.get(UNDER) == under:
        return []
    return [StateDelta("set", service["ship"], UNDER, under)]


def _port(state: GameState, ruleset: Ruleset, service: JSON) -> str | None:
    """The place the ship lies at in port, or ``None`` at sea."""
    helm = ruleset.helm(state.to_json()) if isinstance(ruleset, Sails) else None
    if helm is not None and helm.ship == service["ship"]:
        return helm.port
    ship = state.entities.get(service["ship"])
    return ship.attrs.get("inside") if ship is not None else None


def _hiring(state: GameState) -> list[str]:
    return [
        c
        for c in captains(state)
        if c in state.scene.present and ERRAND not in state.entities[c].attrs
    ]


def _has_ship(state: GameState, ruleset: Ruleset) -> bool:
    return isinstance(ruleset, Sails) and ruleset.helm(state.to_json()) is not None


def seeking_brief(state: GameState, ruleset: Ruleset, line: str) -> str:
    """For the intent: which captains of this port a party without a ship can look for."""
    if state.fight or not isinstance(ruleset, Berths) or serving(state) is not None:
        return ""
    around = {p.id for p in state.place_chain(state.scene.location)}
    away = busy_captains(state, state.scene.present)
    found = [
        f"{captains_name(state, c)} ({c})"
        for c, r in captains(state).items()
        if r["ship"] and c not in away and state.entities[c].attrs.get(HOME) in around
    ]
    if not found or _hiring(state) or _has_ship(state, ruleset):
        return ""
    return "\n\n" + Template(line).safe_substitute(names=", ".join(found))


def service_schema(state: GameState, ruleset: Ruleset) -> JSON:
    """The intent's ``serve`` field when the player could sign on here or leave, else nothing."""
    if state.fight or not isinstance(ruleset, Berths):
        return {}
    fields: JSON = {}
    if (service := serving(state)) is not None:
        if _port(state, ruleset, service) is None:
            return {}
        fields["do"] = {"const": LEAVE}
    elif not _has_ship(state, ruleset) and (here := _hiring(state)):
        fields = {"do": {"const": JOIN}, "captain": {"enum": here}}
    if not fields:
        return {}
    return {SERVE: {"type": "object", "required": [*fields], "properties": fields}}


def _feels(state: GameState, who: str, act: str, what: str, good: bool) -> list[StateDelta]:
    """What the captain thinks of the party after ``act``, and remembers of it."""
    rel = relationship(state, who) or start("curious")
    assert rel is not None
    memory = {"what": what, "good": good, "at": state.clock, "turn": state.turn}
    return [
        StateDelta("set", who, RELATIONSHIP, price(rel, act, "seen")[1]),
        StateDelta("set", who, deeds.REMEMBERS, [*deeds.memories(state, who), memory]),
    ]


def _answer(state: GameState, who: str, heroes: int) -> str:
    """Whether the captain takes the party on: the line that says so, or why not."""
    captain = captains(state)[who]
    if not captain["ship"]:
        return "no_ship"
    if any(m["what"] == service_lines()["deserted_deed"] for m in deeds.memories(state, who)):
        return "deserter"
    if (standing(state.entities[who].attrs) or 0) < NEUTRAL:
        return "distrust"
    if captain["crew"] + heroes > CREW[captain["ship"]]:
        return "full"
    return "yes"


class _Laid:
    """The state as it changes, with what changed it and what is told."""

    def __init__(self, state: GameState, lines: Mapping[str, str]) -> None:
        self.state, self.lines = state, lines
        self.deltas: list[StateDelta] = []
        self.told: list[str] = []

    def lay(self, *new: StateDelta) -> None:
        for delta in new:
            self.state = apply_delta(self.state, delta)
        self.deltas.extend(new)

    def tell(self, line: str, **words: object) -> None:
        self.told.append(Template(self.lines[line]).safe_substitute(words))

    @property
    def out(self) -> tuple[list[StateDelta], str]:
        return self.deltas, "".join(f"\n{line}" for line in self.told)


def service_deltas(
    data: object,
    state: GameState,
    ruleset: Ruleset,
    pcs: Collection[str],
    day: int,
    dice: Dice,
    lines: Mapping[str, str],
) -> tuple[list[StateDelta], str]:
    """The player signs on or leaves this turn, and the shares are paid in port; with the
    brief's lines."""
    if state.fight or not isinstance(ruleset, Berths):
        return [], ""
    laid, service = _Laid(state, lines), serving(state)
    row = data.get(SERVE) if isinstance(data, dict) else None
    row = row if isinstance(row, dict) else {}
    if service is not None:
        _pay(laid, ruleset, service, day)
        port = _port(state, ruleset, service)
        if row.get("do") == LEAVE and port is not None:
            _leave(laid, ruleset, service, port, day)
        return laid.out
    who = row.get("captain")
    if row.get("do") != JOIN or _has_ship(state, ruleset) or who not in _hiring(state):
        return [], ""
    captain, name = captains(state)[who], captains_name(state, who)
    line = _answer(state, who, len(pcs))
    if line == "yes":
        size, vessel = captain["ship"], captain.get(VESSEL, {})
        had = vessel.get("id") if vessel.get("size") == size else None
        try:
            ship, new = ruleset.sign_on(
                state.to_json(), who, size, captain["crew"] / CREW[size], had,
                Dice(seed=dice.roll(1, 10**6, f"{BACKGROUND}captains: a berth")[0]),
            )  # fmt: skip
        except IntentError:
            line = "no_port"
    if line != "yes":
        laid.tell(line, name=name)
        return laid.out
    laid.lay(*new)
    laid.lay(StateDelta("set", who, CAPTAIN, {**captain, VESSEL: {"id": ship, "size": size}}))
    # Orders of an earlier time with this captain are settled already.
    old = [j for j, r in jobs(state, ("done", *REFUSED)).items() if r["giver"] == who]
    kept = {"captain": who, "ship": ship, "since": day, "done": 0, "refused": 0, "counted": old}
    record = record_of(laid.state)
    # Whoever was on the way to meet the party as strangers has found them.
    rest = [n for n in record.get(ENTRANCES, []) if n["id"] != who]
    laid.lay(keep_delta(laid.state, {**record, SERVICE: kept, ENTRANCES: rest}))
    laid.lay(*bound_deltas(laid.state))
    ship_name = entity_title(laid.state.entities[ship].attrs) or ship
    laid.tell("yes", name=name, ship=ship_name, id=ship)
    return laid.out


def _pay(laid: _Laid, ruleset: Berths, service: JSON, day: int) -> None:
    who = service["captain"]
    if dead(laid.state, who):
        return
    payday = ruleset.pay_off(laid.state.to_json(), service["ship"])
    if payday is None:
        return
    laid.lay(*payday.deltas)
    if payday.earned:
        captain = {**laid.state.entities[who].attrs[CAPTAIN]}
        captain["silver"] += payday.captain
        laid.lay(StateDelta("set", who, CAPTAIN, captain))
        name = captains_name(laid.state, who)
        laid.tell("paid", name=name, earned=payday.earned, share=payday.share)


def _leave(laid: _Laid, ruleset: Berths, service: JSON, port: str, day: int) -> None:
    who = service["captain"]
    name, open_orders = captains_name(laid.state, who), _orders(laid.state, who)
    for job in open_orders:
        laid.lay(StateDelta("set", job, "status", "failed"))
        laid.lay(StateDelta("set", job, "reason", laid.lines["deserted_reason"]))
    if not dead(laid.state, who):
        if open_orders:
            laid.lay(*_feels(laid.state, who, "betrayal", laid.lines["deserted_deed"], False))
        elif service["done"]:
            laid.lay(*_feels(laid.state, who, "small help", laid.lines["parted_deed"], True))
    _end(laid, ruleset, service, port)
    laid.tell("deserted" if open_orders else "parted", name=name)


def _end(laid: _Laid, ruleset: Berths, service: JSON, port: str | None) -> None:
    """The party is nobody's hand. In port they stand on the quay."""
    aboard = service["ship"] in {p.id for p in laid.state.place_chain(laid.state.scene.location)}
    laid.lay(*ruleset.sign_off(laid.state.to_json(), service["ship"]))
    if aboard and port is not None:
        laid.lay(StateDelta("set", SCENE_TARGET, "location", port))
    record = {k: v for k, v in record_of(laid.state).items() if k != SERVICE}
    laid.lay(keep_delta(laid.state, record))


def service_upkeep(
    state: GameState, ruleset: Ruleset, pcs: Collection[str], day: int, lines: Mapping[str, str]
) -> tuple[list[StateDelta], str]:
    """Orders done or refused since the last turn are counted and remembered, and the service
    ends when the ship is lost, nobody of the party is a hand on it, or its captain is dead or
    gone and it lies in port."""
    service = serving(state)
    if service is None or state.fight or not isinstance(ruleset, Berths):
        return [], ""
    laid, who = _Laid(state, lines), service["captain"]
    record = state.entities[who].attrs[CAPTAIN]
    alive = not dead(state, who) and not record.get("gone")
    closed = {
        j: r
        for j, r in jobs(state, ("done", *REFUSED)).items()
        if r["giver"] == who and j not in service["counted"]
    }
    for job in closed.values():
        done = job["status"] == "done"
        service = {**service, "done": service["done"] + done}
        service["refused"] += not done
        if alive:
            text = Template(lines["done_deed" if done else "refused_deed"])
            what = text.safe_substitute(goal=job["goal"])
            act = "real help" if done else "real harm"
            laid.lay(*_feels(laid.state, who, act, what, done))
    if closed:
        service = {**service, "counted": [*service["counted"], *closed]}
        laid.lay(keep_delta(laid.state, {**record_of(laid.state), SERVICE: service}))
    name, ship = captains_name(state, who), service["ship"]
    vessel = ruleset.vessel(state.to_json(), ship)  # type: ignore[attr-defined]
    port = _port(state, ruleset, service)
    if vessel is None or vessel.lost:
        if alive:
            captain = {k: v for k, v in record.items() if k != VESSEL}
            captain |= {"ship": 0, "crew": 0}
            lived(captain, lines["lost_life"], day)
            laid.lay(StateDelta("set", who, CAPTAIN, captain))
        _end(laid, ruleset, service, port)
        laid.tell("lost", name=name)
    elif not any(state.entities[pc].attrs.get("own_ship") == ship for pc in pcs):
        _end(laid, ruleset, service, port)
    elif not alive and port is not None:
        _end(laid, ruleset, service, port)
        laid.tell("leaderless", name=name)
    else:
        crew = round(vessel.manned * CREW[record["ship"]])
        if alive and record["ship"] and abs(crew - record["crew"]) > 1:
            laid.lay(StateDelta("set", who, CAPTAIN, {**record, "crew": crew}))
        laid.lay(*bound_deltas(laid.state))
    return laid.out


def service_brief(state: GameState, lines: Mapping[str, str]) -> str:
    """For the narrator: whom the party serves, and how that captain gives orders."""
    service = serving(state)
    if service is None or state.fight:
        return ""
    who, ship = service["captain"], state.entities.get(service["ship"])
    if ship is None:
        return ""
    name = captains_name(state, who)
    ports = [captains_name(state, p) for p in (ship.attrs.get(UNDER) or {}).get("to", [])]
    words = {"name": name, "id": who, "ship": entity_title(ship.attrs) or ship.id,
             "ports": ", ".join(ports), "done": service["done"], 
             "refused": service["refused"]}  # fmt: skip
    if dead(state, who):
        return "\n" + Template(lines["dead"]).safe_substitute(words)
    text = "\n" + Template(lines["serving"]).safe_substitute(words)
    return (
        text
        + "\n"
        + Template(lines["order" if _orders(state, who) else "no_order"]).safe_substitute(words)
    )
