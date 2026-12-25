"""Captains who live their own lives (D-364, issue #1187).

A captain is an ordinary person with a record code keeps under ``captain``: ship, crew,
silver, temper, ambition, aim, what they feel about each other and what they remember. The game
master model decides what they do offstage, and code keeps the facts (D-372): see
``developments``.

There are many of them, and most stay light (D-371): a line in the ``ROSTER`` entity with a
name, a home port and the record, which only that model is shown. What happens to them is their
story. When the player is in a port, code makes one who lives there a person like any other, who
gets a sheet when they are met (D-068). What captains do is never told as news. The player meets
it as a sign in a place, or when one of them walks in.
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Mapping, Sequence
from string import Template

from aigm.coins import purse, worth
from aigm.core import CAMPAIGN_TARGET, GameState
from aigm.core.names import entity_title
from aigm.core.standing import ADJECTIVE, LETTERS, PORTS, RELATIONSHIP, WANTED, kept, nations
from aigm.dice import BACKGROUND, Dice
from aigm.pipeline.deaths import dead
from aigm.pipeline.errands import ERRAND
from aigm.pipeline.extraction import HOME
from aigm.pipeline.returns import local
from aigm.ruleset import (
    JSON,
    Coins,
    Ruleset,
    StateDelta,
)
from aigm.rulesets.d20_dr.offers import (
    Reckoned,
)
from aigm.rulesets.d20_dr.prompts import load_fragment

CAPTAIN = "captain"
"""The person's record, and the prompt that invents one."""
CAPTAINS = "captains"
"""The campaign record's key: the ``day`` lived up to, the ``news`` not yet too old, the day some
was last ``told``, the day new captains were last ``asked`` for, and the ``deeds`` among them."""
ROSTER = "captains_at_sea"
"""The one entity, of kind ``captains``, that holds the light ones by ID."""
AIM = "aim"
"""What a captain is after at the moment, in the game master's words."""
LIFE = "life"
"""The latest big events of a life, ``{"day", "text"}``."""
LIFE_KEPT = 6
SIGNS = "signs"
"""On the campaign's record: what captains' doings left for the player to run into,
``{"day", "place", "text", "truth", "secret", "about"}``, and the day it was ``shown``."""
SIGN_DAYS = 3
"""How long the narrator has one sign at hand before the next."""
HAND_TURNS = 15
"""The turns after which a sign or a notice makes room for the next on the same day (D-381)."""
ENTRANCES = "entrances"
"""On the campaign's record: who is on the way to meet the heroes in person,
``{"id", "place", "day", "how", "why", "deeds"}``."""
VESSEL = "vessel"
"""On the captain's record: the ship the party met them in, ``{"id", "size"}``, and until the
party is done with it ``at``, the clock when they met (D-374)."""
SERVICE = "service"
"""On the campaign's record: whom the party serves (D-382), see ``service``."""
TRUSTED, HATED = 45, -35
NEWS_KEPT = 8
NEWS_DAYS = 20
MANY = 40
"""How many captains sail these waters (D-371)."""
MISSING = 6
"""How many must be missing before new ones are thought up, all at once."""
BEFORE = 60
"""The days behind them when they first come in, which the first developments fill."""

TEMPERS = ("bold", "careful", "greedy", "honourable", "sly", "cruel")
AMBITIONS: Mapping[str, str] = {
    "first": "to be the one all others answer to",
    "rich": "to get rich and get out",
    "rule": "to rule this place",
    "free": "to obey nobody",
    "fame": "to be remembered",
    "cause": "to fight for something worth it",
}
SHIPS = ("no ship", "a small ship", "a middling ship", "a great ship")
CREW = (0, 80, 130, 200)
NAME_WORDS = 5

CAPTAIN_SCHEMA: JSON = {
    "type": "object",
    "required": [CAPTAINS],
    "properties": {
        CAPTAINS: {
            "type": "array",
            "maxItems": MANY,
            "items": {
                "type": "object",
                "required": ["name", "home", "temper", "ambition", "ship"],
                "properties": {
                    "name": {"type": "string", "description": f"At most {NAME_WORDS} words."},
                    "home": {"type": "string", "description": "A listed port's ID."},
                    "temper": {"enum": list(TEMPERS)},
                    "ambition": {"enum": list(AMBITIONS)},
                    "ship": {"enum": [1, 2, 3]},
                },
            },
        }
    },
}


def captain_lines() -> dict[str, str]:
    """What each piece of news says, by its name."""
    lines = load_fragment("captains", 1).splitlines()
    return dict(line.split(": ", 1) for line in lines if line)


def new_captain(row: object) -> tuple[JSON, str | None]:
    """A setting pack's ``captain`` table as a record, or why it is none."""
    if not isinstance(row, dict) or row.keys() - {
        "ship", "crew", "silver", "temper", "ambition", "vision", "feels"
    }:  # fmt: skip
        return {}, "captain has only ship, crew, silver, temper, ambition, vision and feels"
    ship, feels = row.get("ship", 1), row.get("feels", {})
    if row.get("temper") not in [*TEMPERS] or row.get("ambition") not in [*AMBITIONS]:
        return {}, f"captain needs a temper ({', '.join(TEMPERS)}) and an ambition"
    if type(ship) is not int or not 0 <= ship < len(SHIPS):
        return {}, "captain ship is 0 to 3"
    crew, silver = row.get("crew", CREW[ship] // 2), row.get("silver", 300)
    if type(crew) is not int or not 0 <= crew <= CREW[ship]:
        return {}, f"captain crew is 0 to {CREW[ship]} for that ship"
    if type(silver) is not int or silver < 0:
        return {}, "captain silver is a whole number of 0 or more"
    vision = row.get("vision")
    if vision is not None and (not isinstance(vision, str) or not vision.strip()):
        return {}, "captain vision is a text"
    if not isinstance(feels, dict) or any(
        type(n) is not int or abs(n) > 100 for n in feels.values()
    ):
        return {}, "captain feels gives other captains' IDs a number from -100 to 100"
    record = {"ship": ship, "crew": crew, "silver": silver, "feels": dict(feels)}
    return {**record, **{k: row[k] for k in ("temper", "ambition", "vision") if k in row}}, None


def captains(state: GameState) -> dict[str, JSON]:
    """The living captains who are people of the game and still about, by ID."""
    return {
        eid: e.attrs[CAPTAIN]
        for eid, e in sorted(state.entities.items())
        if isinstance(e.attrs.get(CAPTAIN), dict)
        and not e.attrs[CAPTAIN].get("gone")
        and not dead(state, eid)
    }


def light(state: GameState) -> dict[str, JSON]:
    """The captains the player has not heard of yet, by ID, each with a ``name`` and ``home``."""
    roster = state.entities.get(ROSTER)
    return dict(sorted(roster.attrs.items())) if roster is not None else {}


def record_of(state: GameState) -> JSON:
    record = (state.campaign or {}).get(CAPTAINS)
    return record if isinstance(record, dict) else {}


def keep_delta(state: GameState, record: JSON) -> StateDelta:
    return StateDelta("set", CAMPAIGN_TARGET, "", {**(state.campaign or {}), CAPTAINS: record})


def captains_name(state: GameState, eid: str) -> str:
    """What the player may hear them called: a captain still in the roster is a stranger."""
    known = state.entities.get(eid)
    return (entity_title(known.attrs) or eid) if known is not None else "another captain"


def news_delta(state: GameState, day: int, text: str, about: Sequence[str]) -> StateDelta:
    """One more thing worth hearing, which people may pass on."""
    record = record_of(state)
    news = [*record.get("news", []), {"day": day, "text": text, "about": [*about]}]
    return keep_delta(state, {**record, "news": news[-NEWS_KEPT:]})


def lived(captain: JSON, text: str, day: int) -> None:
    captain[LIFE] = [*captain.get(LIFE, []), {"day": day, "text": text}][-LIFE_KEPT:]


def _reason(captain: JSON, by: str, good: bool) -> str:
    """Why this captain trusts or hates ``by``: the latest such deed, or empty."""
    rows = [m for m in captain.get("remembers", []) if m["by"] == by and m["good"] is good]
    return rows[-1]["what"] if rows else ""


def _weight(ship: int, manned: float, silver: int, name: int) -> int:
    """What somebody counts for among captains: ship (0 to 3), how well it is manned (0 to 1),
    silver and name (0 to 100). The same for the player's party and for a captain."""
    crew = 15 * min(1.0, manned) if ship else 0
    return round(20 * ship + crew + min(20, silver // 250) + min(100, name) / 4)


def captain_weight(captain: JSON) -> int:
    ship = captain["ship"]
    manned = captain["crew"] / CREW[ship] if ship else 0
    return _weight(ship, manned, captain["silver"], 10 * len(captain.get(LIFE, [])))


def party_weight(state: GameState, ruleset: Ruleset, pcs: Collection[str]) -> int:
    """What the player's party counts for among captains: ship, crew, silver and name."""
    ship, manned, name = (
        ruleset.reckoned(state.to_json()) if isinstance(ruleset, Reckoned) else (0, 0.0, 0)
    )
    units = ruleset.coin_units() if isinstance(ruleset, Coins) else {}
    held = sum(worth(purse(state.entities[pc].attrs, units), units) for pc in pcs)
    silver = held // units.get("silver", min(units.values())) if units else 0
    return _weight(ship, manned, silver, name)


def busy_captains(state: GameState, with_party: Collection[str]) -> set[str]:
    """The captains with no days of their own: with the player, on an errand or held on one,
    met at sea just now, or the party's own captain."""
    away = {c for c in captains(state) if ERRAND in state.entities[c].attrs}
    met = {c for c, r in captains(state).items() if "at" in r.get(VESSEL, {})}
    served = record_of(state).get(SERVICE) or {}
    met |= {served["captain"]} if served else set()
    return away | met | {c for c in captains(state) if c in with_party}


def aboard(state: GameState) -> list[str]:
    """The captains on a ship in sight of where the party is."""
    near = {p.id for p in state.places_in_sight(state.place_chain(state.scene.location))}
    return [c for c, r in captains(state).items() if r.get(VESSEL, {}).get("id") in near]


def start_deltas(state: GameState, day: int) -> tuple[list[StateDelta], bool]:
    """The count of days begun where a setting has captains, and whether new ones are wanted,
    at most once a day."""
    record = record_of(state)
    if not captains(state) and not record:
        return [], False
    if "day" not in record:  # nothing yet, or counted in months, as before D-371
        record = {"day": day, "news": []}
    missing = MANY - len(captains(state)) - len(light(state))
    wanted = missing >= MISSING and record.get("asked") != day
    if wanted:
        record = {**record, "asked": day}
    return ([keep_delta(state, record)] if record != record_of(state) else []), wanted


# ---- New captains


def _ports(state: GameState) -> list[str]:
    """Where a captain may be at home: the nations' ports, places with a market, and where the
    captains there are live."""
    found = {p for n in nations({e.id: e.attrs for e in state.entities.values()}).values()
             for p in n[PORTS]}  # fmt: skip
    found |= {e.id for e in state.entities.values() if "market" in e.attrs}
    found |= {str(e.attrs.get(HOME)) for e in state.entities.values() if CAPTAIN in e.attrs}
    return sorted(p for p in found if p in state.entities)


def captain_slots(state: GameState, story: str) -> dict[str, str]:
    everyone, flags = [*captains(state), *light(state)], {}
    for nation in nations({e.id: e.attrs for e in state.entities.values()}).values():
        flags |= {p: f" ({nation.get(ADJECTIVE)})" for p in nation[PORTS]}
    names = [captains_name(state, c) for c in captains(state)]
    names += [r["name"] for r in light(state).values()]
    ports = "\n".join(f"- {p}: {captains_name(state, p)}{flags.get(p, '')}" for p in _ports(state))
    return {
        "count": str(MANY - len(everyone)),
        "ports": ports,
        "living": ", ".join(names) or "(none)",
        "story": story or "(just begun)",
    }


def risen_deltas(
    text: str, state: GameState, day: int, dice: Dice
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """The captains the game master thought up, added to the roster, and the rows code refused.
    With the first ones, the count goes back some days, so that their past is told next."""
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    rows = data.get(CAPTAINS) if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return [], [(text, "captains must be a list")]
    first, sea = ROSTER not in state.entities, light(state)
    ports, bad = _ports(state), []
    taken = {str(e.attrs.get("name", "")).casefold() for e in state.entities.values()}
    taken |= {r["name"].casefold() for r in sea.values()}
    label = f"{BACKGROUND}captains: a newcomer's"
    room = MANY - len(captains(state)) - len(sea)
    for row in rows:
        info = row if isinstance(row, dict) else {}
        name = " ".join(str(info.get("name") or "").split())
        ship = info.get("ship")
        why = None
        if room <= 0:
            why = "there are captains enough"
        elif not 1 <= len(name.split()) <= NAME_WORDS or name.casefold() in taken:
            why = f"a captain needs a name of their own, of at most {NAME_WORDS} words"
        elif info.get("home") not in ports or type(ship) is not int or ship not in (1, 2, 3):
            why = "a captain needs a listed port and a ship of 1 to 3"
        record: JSON = {}
        if why is None:
            (hands,), (silver,) = dice.roll(1, 50, f"{label} crew"), dice.roll(1, 600, label)
            record, why = new_captain(
                {"ship": ship, "crew": CREW[ship] * (40 + hands) // 100, "silver": silver * ship}
                | {k: info.get(k) for k in ("temper", "ambition")}
            )
        if why:
            bad.append((row, why))
            continue
        stem = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40] or CAPTAIN
        eid = next(
            i
            for i in (stem, *(f"{stem}_{n}" for n in range(2, 999)))
            if i not in state.entities and i not in sea
        )
        sea[eid] = {"name": name, HOME: info["home"], **record}
        taken.add(name.casefold())
        room -= 1
    if not sea or sea == light(state):
        return [], bad
    whole = {"kind": CAPTAINS, **sea}
    deltas = [StateDelta("create" if first else "set", ROSTER, "", whole)]
    if first:
        deltas.append(keep_delta(state, {**record_of(state), "day": day - BEFORE}))
    return deltas, bad


# ---- What the player meets


def person_deltas(state: GameState, eid: str) -> list[StateDelta]:
    """A light captain made a person like any other, who usually is in their home port."""
    row = light(state)[eid]
    kept = {k: v for k, v in row.items() if k not in ("name", HOME, RELATIONSHIP)}
    person = {"name": row["name"], "label": "a ship's captain", HOME: row[HOME], CAPTAIN: kept}
    if RELATIONSHIP in row:
        person[RELATIONSHIP] = row[RELATIONSHIP]
    return [
        StateDelta("remove", ROSTER, eid),
        StateDelta("create", eid, "", {"kind": "character", **person}),
    ]


def in_port_deltas(state: GameState) -> list[StateDelta]:
    """A light captain of the port the player is in becomes a person who usually is there, so
    that they can be met: one at a time. Whoever is behind something the player can run into
    comes first, then whoever has most to do with those already met."""
    here, known = {p.id for p in state.place_chain(state.scene.location)}, captains(state)
    sea = {c: r for c, r in light(state).items() if r[HOME] in here}
    unmet = [
        c
        for c in known
        if "vision" not in known[c]  # the setting's own wait for nobody
        and not state.entities[c].attrs.get("knows_player")
        and state.entities[c].attrs.get(HOME) in here
    ]
    if not sea or unmet or state.fight:
        return []

    behind = {c for n in record_of(state).get(SIGNS, []) for c in n["about"]}

    def ties(eid: str) -> int:
        return sum(abs(n) for c, n in sea[eid]["feels"].items() if c in known)

    return person_deltas(state, max(sea, key=lambda c: (c in behind, ties(c), sea[c]["ship"])))


def _hears(state: GameState, here: Collection[str]) -> bool:
    """Whether somebody here would know: in some captain's home waters, or in any port."""
    if not here or state.fight:
        return False
    homes = {state.entities[c].attrs.get(HOME) for c in captains(state)}
    homes |= {r[HOME] for r in light(state).values()}
    near = local(state, state.scene.location)
    if any(near & local(state, home) for home in homes):
        return True
    return any("market" in p.attrs for p in state.place_chain(state.scene.location))


def papers(state: GameState, eid: str) -> list[str]:
    """What nations have settled about a captain: a price on their head, a letter of marque."""
    held, out = nations({e.id: e.attrs for e in state.entities.values()}), []
    for nid, nation in held.items():
        name = captains_name(state, nid)
        if wanted := kept(nation, WANTED).get(eid):
            out.append(f"{name} pays {wanted['silver']} silver for their head ({wanted['why']})")
        if letter := kept(nation, LETTERS).get(eid):
            enemy = captains_name(state, letter["against"])
            out.append(f"sails under a letter of marque from {name} against {enemy}")
    return out


def seen_as(party: int, captain: JSON) -> str:
    """How a captain takes a party that counts for ``party``."""
    mine = captain_weight(captain)
    if party * 2 < mine:
        return "nobody much"
    if party * 5 < mine * 4:
        return "somebody small, but worth watching"
    return "an equal" if party * 4 <= mine * 5 else "stronger than they are"


def at_hand(state: GameState, row: JSON, day: int, days: int) -> bool:
    """Whether a sign or a notice, once ``shown``, is still the one the player can run into."""
    turns = state.turn - row.get("shown_turn", state.turn)
    return "shown" in row and day - row["shown"] < days and turns < HAND_TURNS


def _sign(state: GameState, day: int) -> JSON | None:
    """What captains' doings left where the player is: the one at hand, else the next."""
    if state.fight:
        return None
    around = {p.id for p in state.place_chain(state.scene.location)}
    signs = [
        n
        for n in record_of(state).get(SIGNS, [])
        if n["place"] in around and day - n["day"] <= NEWS_DAYS
    ]
    current = [n for n in signs if at_hand(state, n, day, SIGN_DAYS)]
    fresh = [n for n in signs if "shown" not in n]
    return next(iter(current or fresh), None)


def captains_brief(
    state: GameState,
    here: Collection[str],
    day: int,
    lines: Mapping[str, str],
    party: int | None = None,
) -> tuple[str, list[StateDelta]]:
    """One piece of news a day where people would know it, each once, and what the narrator needs
    to play a captain who is here."""
    text, deltas, record = "", [], record_of(state)
    if record.get("told") != day and _hears(state, here):
        fresh = [n for n in record.get("news", []) if not n.get("told")]
        # Nobody here has to be told what they did themselves.
        item = next((n for n in fresh if not set(n["about"]) & set(here)), None)
        if item is not None:
            text += "\n" + Template(lines["heard"]).safe_substitute(news=item["text"])
            news = [{**n, "told": True} if n is item else n for n in record["news"]]
            deltas.append(keep_delta(state, {**record, "news": news, "told": day}))
    if (found := _sign(state, day)) is not None:
        hard = " It is a secret: only proof, or somebody who knows, gives it away."
        text += "\n" + Template(lines["sign"]).safe_substitute(
            sign=found["text"], truth=found["truth"], secret=hard if found["secret"] else ""
        )
        if "shown" not in found:
            record = deltas[-1].value[CAPTAINS] if deltas else record
            now = {**found, "shown": day, "shown_turn": state.turn}
            signs = [now if n == found else n for n in record[SIGNS]]
            deltas.append(keep_delta(state, {**record, SIGNS: signs}))
    living = captains(state)
    afloat = [c for c in aboard(state) if c not in here]
    for eid in (*here, *afloat):
        if eid not in living:
            continue
        captain = living[eid]
        facts = [f"is aboard {captain[VESSEL]['id']}, in sight"] if eid in afloat else []
        facts += [f"{captain['temper']}, has {SHIPS[captain['ship']]}"]
        facts.append(f"wants {AMBITIONS[captain['ambition']]}")
        facts += papers(state, eid)
        if captain.get("vision"):
            facts.append(f"sees this place as {captain['vision']}")
        feels = [(n, c) for c, n in sorted(captain["feels"].items()) if c in living]
        for n, c in feels:
            if n >= TRUSTED or n <= HATED:
                why = _reason(captain, c, n > 0)
                verb = "trusts" if n > 0 else "hates"
                facts.append(f"{verb} {captains_name(state, c)}" + (f" ({why})" if why else ""))
        facts += [
            f"keeps this secret: {d['what']}"
            for d in record.get("deeds", [])
            if d.get("secret") and eid in d["knows"]
        ]
        if captain.get(AIM):
            facts.append(f"is after this now: {captain[AIM]}")
        if captain.get(LIFE):
            past = " / ".join(event["text"] for event in captain[LIFE])
            facts.append(f"has lived through this: {past}")
        if party is not None:
            facts.append(f"takes the player for {seen_as(party, captain)}")
        text += "\n" + Template(lines["here"]).safe_substitute(
            name=captains_name(state, eid),
            facts="; ".join(facts),
            they="they",
            them="them",
            their="their",
        )
    return text, deltas
