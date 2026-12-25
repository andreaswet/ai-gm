"""What the captains do offstage, decided by the game master model (D-372, issue #1202).

Every few of the plans' days, or every so many turns (D-381), one call gets every captain as
code keeps them: means, temper, wish, aim, feelings, what they remember and what they know. It
answers with a handful of developments: who did what, why, how it turned out and what it
changed. No dice are rolled.

Code keeps the facts. It refuses a whole development, with the reason logged, when it names
somebody who is dead, busy with the party or unknown, when a captain acts on a deed they can't
know of, or when silver, crew or a ship comes from nowhere. What it accepts is kept as a deed
with ``knows``, as memories of those it was done to and as an event in the lives of all in it,
so that the next answer can grow out of it.

Nothing of it is told as news. It prepares what the player meets: a sign in a place, without a
name, or somebody who comes to the heroes in person. Others who remember a hero, however long
ago it was, can become captains too. Most developments must touch something in the heroes'
world. The model also gets how the heroes are doing, and decides what the moment needs.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from string import Template

from aigm.core import GameState
from aigm.core.delta import SCENE_TARGET, apply_recorded_delta
from aigm.core.standing import ADJECTIVE, HIGH, LOW, PORTS, RELATIONSHIP, RIVALS, nations, step
from aigm.pipeline import deeds
from aigm.pipeline.companions import stays_at
from aigm.pipeline.deaths import dead, died_deltas, failed_jobs
from aigm.pipeline.errands import ERRAND
from aigm.pipeline.extraction import HOME, LAST_PLACE
from aigm.pipeline.jobs import jobs
from aigm.pipeline.minds import KNOWS_PLAYER
from aigm.pipeline.pace import FULL, GENTLE, pace
from aigm.pipeline.relations import relationship, start
from aigm.ruleset import JSON, StateDelta
from aigm.rulesets.d20_dr.world.captains import (
    AIM,
    AMBITIONS,
    CAPTAIN,
    CAPTAINS,
    CREW,
    ENTRANCES,
    HATED,
    LIFE,
    NEWS_DAYS,
    ROSTER,
    SHIPS,
    SIGNS,
    TEMPERS,
    TRUSTED,
    busy_captains,
    captains,
    captains_name,
    keep_delta,
    light,
    lived,
    new_captain,
    person_deltas,
    record_of,
    seen_as,
)
from aigm.rulesets.d20_dr.world.crowns import (
    CROWN,
    EARNED,
    LETTER,
    PEACE,
    PRICE,
    WAR,
    answer,
    crown_lines,
    price_refs,
    realm_deltas,
    realm_lines,
    realms,
    war_or_peace,
)
from aigm.rulesets.d20_dr.world.works import PLAYER, paid, paid_in, unfinished

ROLE = "developments"
CYCLE = 3
"""Days between two calls. Time that passes at once is one call, however long."""
TURNS = {FULL: 25, GENTLE: 50}
"""Turns between two calls, when fewer days pass, by the plot's pace; never while it is off."""
RETRY_TURNS = 5
"""Turns before a failed call is tried again on the same day."""
REALMS = "nations"
"""The answer's field for a war begun or a peace made: one a call (D-376)."""
MOST = 10
"""Most developments in one answer."""
DEEDS = "deeds"
"""On the captains' record: what was done, ``{"id", "what", "who", "others", "day", "knows"}``,
and ``secret`` when nobody else can know."""
DEEDS_KEPT = 40
ENTRANCES_KEPT = 6
SIGNS_KEPT = 12
LOST = "lost"
"""On the captains' record: how many dead the model has been told of."""
CALLS = "calls"
"""On the captains' record: how many calls code could read, so that old faces take turns."""
FACES = 12
"""How many who remember a hero, and are no captains, one call is told of."""
WORD_DAYS = 6
"""Days until everybody has heard of a deed that is no secret."""
PRIZE = 600
"""Most silver one development brings in from outside, for each size of ship and each cycle that
passed, up to five."""
AT_SEA = "at sea"
"""Where a captain may come to the heroes besides a place, when the party has a ship (D-374)."""
FIGHT, TALK = "fight", "talk"
FEEL, FEEL_PLAYER = 60, 15
"""How far one development moves a feeling, toward a captain and toward the player."""
LIMITS = {"what": 40, "why": 25, "public": 30, "sign": 25, "comes": 25, AIM: 20}
"""Most words in each text."""

_TEXT = {"type": "string"}
_IDS = {"type": "array", "items": _TEXT}
DEVELOPMENTS_SCHEMA: JSON = {
    "type": "object",
    "required": [ROLE],
    "properties": {
        ROLE: {
            "type": "array",
            "maxItems": MOST,
            "items": {
                "type": "object",
                "required": ["who", "what", "why", "days_ago", "toward", "secret"],
                "properties": {
                    "who": {**_TEXT, "description": "The captain who acts, by ID."},
                    "others": {**_IDS, "description": "Captains it was done to or with."},
                    "what": {**_TEXT, "description": f"At most {LIMITS['what']} words."},
                    "why": {**_TEXT, "description": f"At most {LIMITS['why']} words."},
                    "because": {**_IDS, "description": "IDs of the deeds it grows out of."},
                    "settles": {**_IDS, "description": "Of those, the ones now paid back."},
                    "days_ago": {"type": "integer", "minimum": 0},
                    "toward": {"enum": ["good", "bad", "neither"]},
                    "secret": {"type": "boolean"},
                    "knows": {**_IDS, "description": "Others who know of it at once."},
                    "touches": {**_TEXT, "description": "What of the heroes' world it touches."},
                    "rises": {
                        "type": "object",
                        "required": ["temper", "ambition", "ship"],
                        "properties": {
                            "temper": {"enum": list(TEMPERS)},
                            "ambition": {"enum": list(AMBITIONS)},
                            "ship": {"enum": [1, 2]},
                        },
                        "description": "Only when `who` is an old face who now has a ship.",
                    },
                    "comes": {
                        "type": "object",
                        "required": ["id", "place", "why"],
                        "properties": {
                            "id": _TEXT,
                            "place": {**_TEXT, "description": "A listed place's ID."},
                            "wants": {
                                "enum": [FIGHT, TALK],
                                "description": f"Only when `place` is `{AT_SEA}`.",
                            },
                            "why": {
                                **_TEXT,
                                "description": f"At most {LIMITS['comes']} words.",
                            },
                        },
                        "description": "A captain who goes to meet the heroes in person.",
                    },
                    "leaves": {
                        "type": "object",
                        "required": ["place", "sign"],
                        "properties": {
                            "place": {**_TEXT, "description": "A listed place's ID."},
                            "sign": {
                                **_TEXT,
                                "description": f"At most {LIMITS['sign']} words, no names.",
                            },
                        },
                    },
                    "public": {**_TEXT, "description": "What people see of a secret deed."},
                    "changes": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": ["id"],
                            "properties": {
                                "id": _TEXT,
                                "silver": {"type": "integer"},
                                "crew": {"type": "integer"},
                                "ship": {"enum": [0, 1, 2, 3]},
                                AIM: _TEXT,
                                "fate": {"enum": ["dead", "left"]},
                            },
                        },
                    },
                    "feels": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": ["id", "toward", "by"],
                            "properties": {"id": _TEXT, "toward": _TEXT, "by": {"type": "integer"}},
                        },
                    },
                    CROWN: {
                        "type": "object",
                        "required": ["nation", "does"],
                        "properties": {
                            "nation": _TEXT,
                            "does": {"enum": [PRICE, LETTER, EARNED]},
                            "silver": {"type": "integer", "description": f"For `{PRICE}`."},
                            "against": {**_TEXT, "description": f"For `{LETTER}`: the enemy."},
                        },
                        "description": "What a nation does about it, if anything.",
                    },
                    "pays": {
                        "type": "object",
                        "required": ["work", "silver"],
                        "properties": {"work": _TEXT, "silver": {"type": "integer"}},
                    },
                },
            },
        },
        REALMS: {
            "type": "array",
            "maxItems": 1,
            "items": {
                "type": "object",
                "required": ["does", "nations", "why"],
                "properties": {"does": {"enum": [WAR, PEACE]}, "nations": _IDS, "why": _TEXT},
            },
        },
        "tells": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["deed", "by", "to"],
                "properties": {"deed": _TEXT, "by": _TEXT, "to": _IDS},
            },
        },
    },
}


def days_due(state: GameState, day: int) -> int | None:
    """The days the captains have still to live, once a cycle of days or of turns is full;
    ``None`` when neither is, when there is nobody, or just after a call that failed. An evening
    of play may pass within one day, so 0 is a fair answer (D-381)."""
    record, turns = record_of(state), TURNS.get(pace(state))
    since = record.get("day")
    if since is None or not (captains(state) or light(state)):
        return None
    failed = record.get("failed")
    if record.get("tried") == day and (failed is None or state.turn - failed < RETRY_TURNS):
        return None
    full = turns is not None and state.turn - record.get("turn", 0) >= turns
    return max(0, day - since) if full or day - since >= CYCLE else None


def most(days: int) -> int:
    """How many developments ``days`` have room for."""
    return min(MOST, 2 + days // CYCLE)


def _far(days: int) -> int:
    """How many of them may have nothing to do with the heroes."""
    return max(1, most(days) // 3)


def knows_of(deed: JSON, who: str, day: int) -> bool:
    return who in deed["knows"] or (not deed.get("secret") and day - deed["day"] >= WORD_DAYS)


# ---- What the model is told


def _open(state: GameState, eid: str) -> list[JSON]:
    """The player's deeds that ``eid`` remembers and has not paid back."""
    rows = deeds.memories(state, eid)
    return [m for m in rows if not m.get("repaid") and type(m.get("at")) is int]


def _with(state: GameState, pcs: Collection[str]) -> set[str]:
    return {*state.scene.present, *pcs}


def faces(state: GameState, pcs: Collection[str]) -> list[str]:
    """Those who are no captains and remember a hero for something, away from the party. They
    take turns, so that nobody is forgotten, however long ago it was."""
    found = [
        eid
        for eid, e in sorted(state.entities.items())
        if e.kind == "character"
        and CAPTAIN not in e.attrs
        and eid not in _with(state, pcs)
        and not dead(state, eid)
        and ERRAND not in e.attrs
        and stays_at(state, eid) is None
        and _open(state, eid)
    ]
    turn = record_of(state).get(CALLS, 0) * FACES % len(found) if len(found) > FACES else 0
    return [*found[turn:], *found[:turn]][:FACES]


def _of_player(state: GameState, pcs: Collection[str]) -> dict[str, tuple[str, JSON]]:
    """What captains and old faces remember of the player, by an ID for the call."""
    who = [*captains(state), *faces(state, pcs)]
    rows = [(c, m) for c in who for m in deeds.fitting(state, _open(state, c))]
    return {f"p{n}": row for n, row in enumerate(rows, 1)}


def near(state: GameState, pcs: Collection[str]) -> dict[str, str]:
    """What the heroes' world is made of, by ID: where they are, who knows them and where those
    live, their jobs and what they have paid for."""
    out, places = {}, [p.id for p in state.place_chain(state.scene.location)]
    for eid, e in sorted(state.entities.items()):
        if e.kind != "character" or eid in pcs or e.attrs.get("dead"):
            continue
        if not e.attrs.get(KNOWS_PLAYER) and eid not in state.party:
            continue
        home = e.attrs.get(HOME) or e.attrs.get(LAST_PLACE)
        where = f", usually in {home}" if home in state.entities else ""
        out[eid] = f"{captains_name(state, eid)}, whom they know{where}"
        places += [str(home)] * bool(where)
    for eid, job in jobs(state, ("offered", "accepted")).items():
        out[eid] = f"a job they have: {job.get('title') or eid}"
    for place, w in unfinished(state):
        if w.get("gave", {}).get(PLAYER):
            out[w["id"]] = f"{w['name']}, which they have paid for"
            places.append(place)
    first = {p: f"{captains_name(state, p)}, a place they use" for p in dict.fromkeys(places)}
    return {**first, **out}


def _line(state: GameState, eid: str, name: str, home: object, captain: JSON) -> str:
    ship = captain["ship"]
    means = f"{SHIPS[ship]}, {captain['crew']} hands, " if ship else "no ship, "
    parts = [
        f"{name}, of {home}",
        f"{means}{captain['silver']} silver",
        f"{captain['temper']}, wants {AMBITIONS[captain['ambition']]}",
    ]
    if captain.get("vision"):
        parts.append(f"sees home as {captain['vision']}")
    if captain.get(AIM):
        parts.append(f"now: {captain[AIM]}")
    feels = sorted(captain["feels"].items())
    for word, some in (
        ("trusts", [c for c, n in feels if n >= TRUSTED]),
        ("hates", [c for c, n in feels if n <= HATED]),
    ):
        if some:
            parts.append(f"{word} {', '.join(some)}")
    old = [
        f"{m['what']} ({m['deed']})" for m in captain.get("remembers", []) if not m.get("repaid")
    ]
    if old:
        parts.append(f"has not settled: {' / '.join(old)}")
    if captain.get(LIFE):
        parts.append(f"last: {captain[LIFE][-1]['text']}")
    return f"- {eid}: {'; '.join(parts)}"


def places(state: GameState, pcs: Collection[str]) -> list[str]:
    """Where a sign may be left: the places the heroes use and every captain's home."""
    homes = {state.entities[c].attrs.get(HOME) for c in captains(state)}
    homes |= {r[HOME] for r in light(state).values()} | set(near(state, pcs))
    return sorted(p for p in homes if p in state.entities and state.entities[p].kind == "place")


def _lost(state: GameState, pcs: Collection[str]) -> list[str]:
    """The dead the heroes knew, in the order the game got to know them."""
    return [
        captains_name(state, eid)
        for eid, e in state.entities.items()
        if e.kind == "character" and dead(state, eid) and (eid in pcs or e.attrs.get(KNOWS_PLAYER))
    ]


def _mood(state: GameState, pcs: Collection[str], day: int, mix: str) -> str:
    """How the heroes are doing, for the model to judge what the moment needs."""
    record = record_of(state)
    lines = [f"- They are in {state.scene.location or 'no known place'}. {mix}".rstrip()]
    if pace(state) == GENTLE:
        lines.append("- The player asked for a gentle plot: fewer pushes and more room.")
    if state.fight:
        lines.append("- They are in a fight now.")
    fresh = _lost(state, pcs)[record.get(LOST, 0) :]
    if fresh:
        lines.append(f"- Dead since the last time you were asked: {', '.join(fresh)}.")
    last = record.get("entered")
    lines.append(
        "- No captain has come to them in person yet."
        if last is None
        else f"- A captain last came to them in person {day - last} days ago."
    )
    return "\n".join(lines)


def development_slots(
    state: GameState,
    day: int,
    days: int,
    pcs: Collection[str],
    party: int,
    day_size: int,
    story: str,
    mix: str,
    sea: bool = False,
) -> dict[str, str]:
    known, unknown, busy = captains(state), light(state), busy_captains(state, _with(state, pcs))
    lines = [
        _line(state, c, captains_name(state, c), state.entities[c].attrs.get(HOME), r)
        + ("; is busy now and takes no part" if c in busy else "")
        for c, r in known.items()
    ]
    lines += [_line(state, c, r["name"], r[HOME], r) for c, r in unknown.items()]
    told = []
    for d in record_of(state).get(DEEDS, []):
        if d.get("secret"):
            who = f"secret, known only to {', '.join(d['knows'])}"
        elif day - d["day"] >= WORD_DAYS:
            who = "known to all"
        else:
            who = f"known so far to {', '.join(d['knows'])}"
        told.append(f"- {d['id']} ({day - d['day']} days ago, {who}): {d['what']}")
    player = []
    thinks = {c: relationship(state, c) for c in (*known, *faces(state, pcs))}
    thinks |= {c: r.get(RELATIONSHIP) for c, r in unknown.items()}
    for c, rel in thinks.items():
        if rel is not None:
            captain = known.get(c) or unknown.get(c)
            seen = f" and takes them for {seen_as(party, captain)}" if captain else ""
            player.append(f"- {c} is {step(rel['score'])} toward them{seen}")
    player += [
        f"- {p}: {c} remembers {deeds.hero_name(state, m)} for "
        f"{'a good turn' if m.get('good') else 'a wrong'}, "
        f'{(state.clock - m["at"]) // day_size} days ago: "{m["what"]}"'
        for p, (c, m) in _of_player(state, pcs).items()
    ]
    world = []
    held = nations({e.id: e.attrs for e in state.entities.values()})
    for eid, nation in held.items():
        rivals = [captains_name(state, r) for r in nation.get(RIVALS, []) if r in held]
        world.append(
            f"- {captains_name(state, eid)} ({nation.get(ADJECTIVE)}): ports "
            f"{', '.join(nation[PORTS])}; at odds with {', '.join(rivals) or 'nobody'}"
        )
    building = [
        f"- {w['id']} in {place}: {w['name']}, {paid(w)} of {w['price']} silver paid"
        for place, w in unfinished(state)
        if w.get("gave")
    ]
    return {
        "days": str(days) if days else "0, only some hours",
        "most": str(most(days)),
        "captains": "\n".join(lines),
        "deeds": "\n".join(told) or "(nothing yet: these are the first)",
        "player": "\n".join(player) or "(no captain has dealt with them)",
        "world": "\n".join(world) or "(no nations)",
        "crowns": realm_lines(state) or "(nothing: no wars, prices or letters yet)",
        "works": "\n".join(building) or "(nothing)",
        "far": str(_far(days)),
        "near": "\n".join(f"- {i}: {what}" for i, what in near(state, pcs).items()),
        "places": ", ".join(places(state, pcs)),
        "sea": f"And `{AT_SEA}`, for `comes` alone: the heroes have a ship." if sea else "",
        "story": story or "(just begun)",
        "mood": _mood(state, pcs, day, mix),
        "faces": "\n".join(
            f"- {f}: {captains_name(state, f)}, {state.entities[f].attrs.get('label') or 'known'}"
            for f in faces(state, pcs)
        )
        or "(nobody)",
        "coming": "\n".join(
            f"- {n['id']} to {n['place']}: {n['why']}" for n in record_of(state).get(ENTRANCES, [])
        )
        or "(nobody)",
    }


# ---- What code makes of the answer


class _Refused(ValueError):
    pass


def _need(true: object, why: str) -> None:
    if not true:
        raise _Refused(why)


def _ids(row: JSON, key: str) -> list[str]:
    value = row.get(key) or []
    _need(isinstance(value, list) and all(isinstance(v, str) for v in value), f"{key} lists IDs")
    return list(dict.fromkeys(value))


def _text(row: JSON, key: str, needed: bool = True) -> str:
    text = " ".join(str(row.get(key) or "").split())
    _need(text or not needed, f"a development needs a {key}")
    _need(len(text.split()) <= LIMITS[key], f"{key} has at most {LIMITS[key]} words")
    return text


def _number(row: JSON, key: str) -> int:
    value = row.get(key) or 0
    _need(type(value) is int, f"{key} is a whole number")
    return value


@dataclass
class _World:
    """Everything a development may change. One that is refused leaves no trace."""

    all: dict[str, JSON]
    busy: Collection[str]
    deeds: list[JSON]
    count: int
    deaths: int
    """How many may still die in these days."""
    of_player: Mapping[str, tuple[str, JSON]]
    near: Collection[str]
    places: Collection[str]
    works: dict[tuple[str, str], int]
    """The silver still missing for what is being built, by place and ID."""
    strangers: Collection[str]
    """The names the player has no reason to know."""
    far: int
    """How many may still have nothing to do with the heroes."""
    sea: bool = False
    """Whether the party has a ship on which it can be met."""
    nations: dict[str, JSON] = field(default_factory=dict)
    paid_back: set[str] = field(default_factory=set)
    thinks: dict[str, JSON] = field(default_factory=dict)
    fates: dict[str, tuple[str, str]] = field(default_factory=dict)
    pays: list[tuple[str, str, str, int]] = field(default_factory=list)
    signs: list[JSON] = field(default_factory=list)
    faces: dict[str, JSON] = field(default_factory=dict)
    """Old faces who may rise to be captains, by ID: ``name`` and ``home``."""
    entrances: list[JSON] = field(default_factory=list)

    def one(self, eid: object) -> str:
        _need(isinstance(eid, str) and eid in self.all, f"{eid!r} is no living captain")
        assert isinstance(eid, str)
        _need(eid not in self.fates, f"{eid} is dead or gone by then")
        _need(eid not in self.busy, f"{eid} is busy with the party or on an errand")
        return eid

    def remember(self, eid: str, deed: JSON) -> None:
        if deed["toward"] == "neither" or eid not in deed["others"]:
            return
        row = {
            "what": deed["what"],
            "by": deed["who"],
            "good": deed["toward"] == "good",
            "day": deed["day"],
            "deed": deed["id"],
        }
        self.all[eid]["remembers"] = deeds.with_memory(self.all[eid].get("remembers", []), row)

    def develop(self, row: JSON, day: int, days: int) -> None:
        if row.get("rises") is not None:
            self.rise(row["rises"], row.get("who"))
        who = self.one(row.get("who"))
        others = [self.one(o) for o in _ids(row, "others") if o != who]
        cast = [who, *others]
        ago = _number(row, "days_ago")
        _need(0 <= ago <= days, f"days_ago is 0 to {days}")
        when, what, why = day - ago, _text(row, "what"), _text(row, "why")
        self.reasons(row, who, when)
        toward = row.get("toward")
        _need(toward in ("good", "bad", "neither"), "toward is good, bad or neither")
        secret = row.get("secret") is True
        told = [self.one(k) for k in _ids(row, "knows")]
        # Whoever is wronged in secret doesn't know by whom, unless the answer says so.
        knows = [who, *([] if secret else others), *told]
        self.count += 1
        deed: JSON = {"id": f"d{self.count}", "what": what, "who": who, "others": others}
        deed |= {"day": when, "toward": toward, "knows": list(dict.fromkeys(knows))}
        if secret:
            deed["secret"] = True
        self.relevant(row, deed)
        self.deeds.append(deed)
        for eid in others:
            if eid in knows:
                self.remember(eid, deed)
        self.changes(row, cast, what, days)
        if row.get(CROWN) is not None:
            why_not = answer(self.nations, row[CROWN], deed, self.all, self.fates, day)
            _need(why_not is None, str(why_not))
        self.feelings(row, {*cast, *knows})
        public = _text(row, "public", needed=False) if secret else what
        if secret:
            name = self.all[who]["name"]
            _need(name.casefold() not in public.casefold(), "public must not tell who did it")
        for eid in cast:
            if eid in knows:
                lived(self.all[eid], f"{what} ({why})" if eid == who else what, when)
            elif public:
                lived(self.all[eid], public, when)
        self.entrance(row, deed, day)

    def rise(self, rises: object, eid: object) -> None:
        """Somebody who remembers a hero has got hold of a ship."""
        _need(eid in self.faces, f"{eid!r} is no old face")
        info = rises if isinstance(rises, dict) else {}
        _need(info.get("ship") in (1, 2), "whoever rises has a ship of 1 or 2")
        record, why = new_captain({k: info.get(k) for k in ("temper", "ambition", "ship")})
        _need(why is None, str(why))
        self.all[str(eid)] = {**record, **self.faces.pop(str(eid))}

    def entrance(self, row: JSON, deed: JSON, day: int) -> None:
        """One of those in it goes to meet the heroes."""
        comes = row.get("comes")
        if comes is None:
            return
        _need(isinstance(comes, dict), "comes names a captain, a place and why")
        who = self.one(comes.get("id"))
        _need(who in (deed["who"], *deed["others"]), "only one of those in it comes")
        place, wants = comes.get("place"), comes.get("wants")
        if place == AT_SEA:
            _need(self.sea, "the heroes have no ship to be met on")
            _need(self.all[who]["ship"], f"{who} has no ship to meet them in")
            _need(wants in (FIGHT, TALK), f"who comes {AT_SEA} wants to {FIGHT} or to {TALK}")
            taken = any(n["place"] == AT_SEA for n in self.entrances)
            _need(not taken, "somebody waits for them at sea already")
        else:
            _need(place in self.places, "a captain comes to a listed place")
        why = " ".join(str(comes.get("why") or "").split())
        _need(0 < len(why.split()) <= LIMITS["comes"], "comes needs a short why")
        _need(all(n["id"] != who for n in self.entrances), f"{who} is on the way already")
        _need(len(self.entrances) < ENTRANCES_KEPT, "enough captains are on the way")
        _need(all(n["day"] != day for n in self.entrances), "one at a time comes to the heroes")
        old = [
            self.of_player[ref][1]
            for ref in _ids(row, "because")
            if ref in self.of_player and self.of_player[ref][0] == who
        ]
        found = {"id": who, "place": place, "day": day, "how": deed["what"], "why": why}
        if place == AT_SEA:
            found["wants"] = wants
        self.entrances.append({**found, DEEDS: old})

    def relevant(self, row: JSON, deed: JSON) -> None:
        """Most of what happens touches the heroes' world, within a few steps, and leaves
        something they can run into."""
        touches, leaves = row.get("touches"), row.get("leaves")
        if touches:
            linked = {d["id"] for d in self.deeds if d.get("touches")}
            known = touches in self.near or touches in self.of_player or touches in linked
            _need(known, f"{touches!r} is nothing in the heroes' world")
            _need(leaves or row.get("comes"), "what touches the heroes leaves or brings something")
            deed["touches"] = touches
        else:
            _need(self.far > 0, "too little of this has to do with the heroes")
            self.far -= 1
        if leaves:
            _need(isinstance(leaves, dict), "leaves names a place and a sign")
            _need(leaves.get("place") in self.places, "a sign is left in a listed place")
            sign = _text(leaves, "sign")
            told = next((n for n in self.strangers if n.casefold() in sign.casefold()), None)
            _need(told is None, f"a sign must not name {told}")
            about = [deed["who"], *deed["others"]]
            row = {"day": deed["day"], "place": leaves["place"], "text": sign, "about": about}
            self.signs.append({**row, "truth": deed["what"], "secret": bool(deed.get("secret"))})

    def reasons(self, row: JSON, who: str, when: int) -> None:
        """``who`` can only act on what they know."""
        because = _ids(row, "because")
        by_id, prices = {d["id"]: d for d in self.deeds}, price_refs(self.nations)
        for ref in because:
            if ref in prices:  # posted for all to read
                _need(prices[ref] != who, f"{who} doesn't go after their own head")
            elif ref in self.of_player:
                _need(self.of_player[ref][0] == who, f"{who} doesn't remember {ref}")
            else:
                own = any(m.get("deed") == ref for m in self.all[who].get("remembers", []))
                _need(own or ref in by_id, f"there is no deed {ref}")
                _need(own or knows_of(by_id[ref], who, when), f"{who} can't know of {ref}")
        for ref in _ids(row, "settles"):
            _need(ref in because, "a deed that is settled must be one it grows out of")
            if ref in self.of_player:
                _need(ref not in self.paid_back, f"{ref} is settled already")
                self.paid_back.add(ref)
                continue
            mine = [m for m in self.all[who].get("remembers", []) if m.get("deed") == ref]
            _need(mine, f"{ref} was not done to {who}, who can't settle it")
            _need(not any(m.get("repaid") for m in mine), f"{ref} is settled already")
            for memory in mine:
                memory["repaid"] = True

    def changes(self, row: JSON, cast: Sequence[str], what: str, days: int) -> None:
        rows = row.get("changes") or []
        _need(
            isinstance(rows, list) and all(isinstance(r, dict) for r in rows), "changes is a list"
        )
        _need(len({str(r.get("id")) for r in rows}) == len(rows), "one change for each captain")
        won, largest = 0, max(self.all[c]["ship"] for c in cast)
        for change in rows:
            eid = change.get("id")
            _need(eid in cast, "only those in a development are changed by it")
            captain, silver = self.all[str(eid)], _number(change, "silver")
            _need(captain["silver"] + silver >= 0, f"{eid} doesn't have that much silver")
            captain["silver"] += silver
            won += silver
            if "ship" in change:
                ship = change["ship"]
                _need(type(ship) is int and 0 <= ship < len(SHIPS), "ship is 0 to 3")
                _need(ship <= captain["ship"] + 1, "a ship grows by one size at a time")
                captain["ship"] = ship
            crew = captain["crew"] + _number(change, "crew")
            captain["crew"] = max(0, min(CREW[captain["ship"]], crew))
            if AIM in change:
                captain[AIM] = _text(change, AIM, needed=False)
            if (fate := change.get("fate")) is not None:
                _need(fate in ("dead", "left"), "fate is dead or left")
                if fate == "dead":
                    _need(self.deaths > 0, "nobody more dies in so few days")
                    self.deaths -= 1
                self.fates[str(eid)] = (fate, what)
        cycles = max(1, days // CYCLE)
        _need(won <= PRIZE * max(1, largest) * min(cycles, 5), "that much silver has no source")
        pays = row.get("pays")
        if pays is not None:
            _need(isinstance(pays, dict), "pays names a work and silver")
            giver, silver = self.all[cast[0]], _number(pays, "silver")
            _need(0 < silver <= giver["silver"], f"{cast[0]} can't pay that")
            giver["silver"] -= silver
            wid = str(pays.get("work"))
            place = str(giver[HOME])
            _need((place, wid) in self.works, f"no {wid} is being built in {place}")
            _need(silver <= self.works[place, wid], f"{wid} needs less silver than that")
            self.works[place, wid] -= silver
            self.pays.append((cast[0], place, wid, silver))

    def feelings(self, row: JSON, touched: Collection[str]) -> None:
        rows = row.get("feels") or []
        _need(isinstance(rows, list) and all(isinstance(r, dict) for r in rows), "feels is a list")
        pairs = {(str(f.get("id")), str(f.get("toward"))) for f in rows}
        _need(len(pairs) == len(rows), "one change of feeling for each pair")
        for feeling in rows:
            eid, toward, by = feeling.get("id"), feeling.get("toward"), _number(feeling, "by")
            _need(eid in touched, "only those who know of a development feel anything about it")
            if toward == PLAYER:
                rel = self.thinks.get(str(eid)) or start("curious") or {}
                by = max(-FEEL_PLAYER, min(FEEL_PLAYER, by))
                score = max(LOW, min(HIGH, rel["score"] + by))
                self.thinks[str(eid)] = {**rel, "score": score}
                continue
            _need(toward in self.all and toward != eid, f"{toward!r} is no living captain")
            feels = self.all[str(eid)]["feels"]
            by = max(-FEEL, min(FEEL, by))
            feels[toward] = max(LOW, min(HIGH, feels.get(toward, 0) + by))

    def tell(self, row: JSON, day: int) -> None:
        """A captain passes on an old deed they know of."""
        deed = next((d for d in self.deeds if d["id"] == row.get("deed")), None)
        by = self.one(row.get("by"))
        _need(deed is not None and knows_of(deed, by, day), f"{by} can't know of that deed")
        assert deed is not None
        for eid in _ids(row, "to"):
            self.one(eid)
            if eid not in deed["knows"]:
                deed["knows"] = [*deed["knows"], eid]
                self.remember(eid, deed)


def development_deltas(
    text: str,
    state: GameState,
    day: int,
    days: int,
    pcs: Collection[str],
    sea: bool = False,
    lines: Mapping[str, str] | None = None,
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """What the answer changes, and each part code refused with why. An answer that can't be
    read changes nothing, and tomorrow asks again for all the days."""
    record, lines = record_of(state), crown_lines() if lines is None else lines
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    rows = data.get(ROLE) if isinstance(data, dict) else None
    if not isinstance(rows, list):
        failed = {**record, "tried": day, "failed": state.turn}
        return [keep_delta(state, failed)], [(text, f"{ROLE} must be a list")]
    known, unknown = captains(state), light(state)
    everyone = {
        c: {
            **copy.deepcopy(r),
            "name": captains_name(state, c),
            HOME: state.entities[c].attrs.get(HOME),
        }
        for c, r in known.items()
    }
    everyone |= {c: copy.deepcopy(r) for c, r in unknown.items()}
    remembering = [*known, *faces(state, pcs)]
    thinks = {c: rel for c in remembering if (rel := relationship(state, c)) is not None}
    thinks |= {c: r[RELATIONSHIP] for c, r in unknown.items() if RELATIONSHIP in r}
    world = _World(
        everyone,
        busy_captains(state, _with(state, pcs)),
        copy.deepcopy(record.get(DEEDS, [])),
        record.get("count", 0),
        1 + days // 30,
        _of_player(state, pcs),
        set(near(state, pcs)),
        places(state, pcs),
        {(p, w["id"]): w["price"] - paid(w) for p, w in unfinished(state) if w.get("gave")},
        [r["name"] for c, r in everyone.items() if c not in _met(state)],
        # The first ones tell of the time before the heroes came.
        far=MOST if not record.get("count") else _far(days),
        thinks=dict(thinks),
        faces={
            f: {"name": captains_name(state, f), HOME: _home(state, f)} for f in faces(state, pcs)
        },
        entrances=copy.deepcopy(record.get(ENTRANCES, [])),
        sea=sea,
        nations=copy.deepcopy(realms(state)),
    )
    bad: list[tuple[object, str]] = []

    def attempt(row: object, tell: bool) -> None:
        nonlocal world
        trial = copy.deepcopy(world)
        try:
            _need(isinstance(row, dict), "not an object")
            assert isinstance(row, dict)
            if tell:
                trial.tell(row, day)
            else:
                trial.develop(row, day, days)
        except _Refused as exc:
            bad.append((row, str(exc)))
        else:
            world = trial

    # The oldest first, so that one can grow out of another in the same answer's days.
    def when(row: object) -> int:
        ago = row.get("days_ago") if isinstance(row, dict) else 0
        return -ago if type(ago) is int else 0

    for row in sorted(rows[: most(days)], key=when):
        attempt(row, tell=False)
    bad += [(row, "more than these days have room for") for row in rows[most(days) :]]
    tells = data.get("tells") if isinstance(data, dict) else None
    for row in tells[:MOST] if isinstance(tells, list) else []:
        attempt(row, tell=True)
    turns = data.get(REALMS) if isinstance(data, dict) else None
    for row in turns[:1] if isinstance(turns, list) else []:
        if why := war_or_peace(world.nations, row, day, world.strangers):
            bad.append((row, why))
    laid = _laid(state, pcs, world, record, day, known, unknown, thinks)
    for delta in laid:
        state = apply_recorded_delta(state, delta)
    return [*laid, *realm_deltas(state, world.nations, world.fates, day, lines)], bad


def _home(state: GameState, eid: str) -> str:
    attrs = state.entities[eid].attrs
    home = next((p for p in (attrs.get(HOME), attrs.get(LAST_PLACE)) if p in state.entities), None)
    return str(home or state.scene.location)


def _met(state: GameState) -> set[str]:
    return {c for c in captains(state) if state.entities[c].attrs.get(KNOWS_PLAYER)}


def _laid(
    state: GameState,
    pcs: Collection[str],
    world: _World,
    record: JSON,
    day: int,
    known: Mapping[str, JSON],
    unknown: Mapping[str, JSON],
    thinks: Mapping[str, JSON],
) -> list[StateDelta]:
    out: list[StateDelta] = []

    def lay(new: Sequence[StateDelta]) -> None:
        nonlocal state
        for delta in new:
            state = apply_recorded_delta(state, delta)
            out.append(delta)

    for eid in [c for c in world.all if c not in unknown]:
        old, home = known.get(eid), world.all[eid][HOME]
        if old is None and state.entities[eid].attrs.get(HOME) != home:
            lay([StateDelta("set", eid, HOME, home)])
        after = {k: v for k, v in world.all[eid].items() if k not in ("name", HOME)}
        fate, how = world.fates.get(eid, ("", ""))
        if fate == "left":
            after["gone"] = how
        if after != old:
            lay([StateDelta("set", eid, CAPTAIN, after)])
        if fate == "left":
            lay(failed_jobs(state, eid, "The giver left for good"))
        elif fate == "dead":
            lay(died_deltas(state, eid, how, None))
        if (rel := world.thinks.get(eid)) != thinks.get(eid):
            lay([StateDelta("set", eid, RELATIONSHIP, rel)])
        settled = [m for p, (c, m) in world.of_player.items() if c == eid and p in world.paid_back]
        if settled:
            rows = [
                {**m, "repaid": True} if m in settled else m for m in deeds.memories(state, eid)
            ]
            lay([StateDelta("set", eid, deeds.REMEMBERS, rows)])
    left = {c: world.all[c] for c in unknown if c not in world.fates}
    for eid, row in left.items():
        if eid in world.thinks:  # waits for the day they meet
            row[RELATIONSHIP] = world.thinks[eid]
    if left != unknown:
        lay([StateDelta("set", ROSTER, "", {"kind": CAPTAINS, **left})])
    after = {**record, "day": day, "count": world.count, DEEDS: world.deeds[-DEEDS_KEPT:]}
    after[ENTRANCES] = [n for n in world.entrances if n["id"] not in world.fates]
    after[LOST] = len(_lost(state, pcs))
    signs = [*record.get(SIGNS, []), *sorted(world.signs, key=lambda n: n["day"])]
    after[SIGNS] = [n for n in signs if day - n["day"] <= NEWS_DAYS][-SIGNS_KEPT:]
    after["turn"] = state.turn
    after[CALLS] = record.get(CALLS, 0) + 1
    for key in ("tried", "failed"):
        after.pop(key, None)
    lay([keep_delta(state, after)])
    for who, place, wid, silver in world.pays:
        lay(paid_in(state, place, wid, who, silver, day)[0])
    return out


def entrance_deltas(
    state: GameState, pcs: Collection[str], day: int, day_size: int, line: str
) -> tuple[list[StateDelta], str]:
    """A captain who set out to meet the heroes walks in, once the party is where they went:
    code brings them into the scene, and the narrator gets why they come and the old deed. It
    is settled after this. Those who can't come any more are forgotten."""
    record = record_of(state)
    waiting = record.get(ENTRANCES) or []
    if not waiting or state.fight:
        return [], ""
    alive = {*captains(state), *light(state)} - _with(state, pcs)
    around = {p.id for p in state.place_chain(state.scene.location)}
    able = alive - busy_captains(state, ())
    found = next((n for n in waiting if n["id"] in able and n["place"] in around), None)
    rest = [n for n in waiting if n is not found and n["id"] in alive and not stale(state, n, day)]
    after = {**record, ENTRANCES: rest} | ({"entered": day} if found else {})
    out = [keep_delta(state, after)] if after != record else []
    if found is None:
        return out, ""
    came, text = come_deltas(state, found, day_size, line)
    return [*out, *came, StateDelta("add", SCENE_TARGET, "present", found["id"])], f"\n{text}"


def stale(state: GameState, found: JSON, day: int) -> bool:
    """Whether somebody has waited at sea too long, or has no ship left to wait in."""
    if found["place"] != AT_SEA:
        return False
    captain = captains(state).get(found["id"]) or light(state).get(found["id"]) or {}
    return not captain.get("ship") or day - found["day"] > NEWS_DAYS


def come_deltas(
    state: GameState, found: JSON, day_size: int, line: str
) -> tuple[list[StateDelta], str]:
    """One who comes to the heroes becomes a person, if they were none, and the old deed they
    come for is settled; and what the narrator is told."""
    eid = found["id"]
    known = eid in state.entities
    name = captains_name(state, eid) if known else light(state)[eid]["name"]
    out = [] if known else person_deltas(state, eid)
    old, open_deeds = "", [m for m in _open(state, eid) if m in found[DEEDS]] if known else []
    for m in open_deeds:
        ago = (state.clock - m["at"]) // day_size
        how = "a good turn" if m.get("good") else "a wrong"
        old += f' {deeds.hero_name(state, m)} once did them {how}, {ago} days ago: "{m["what"]}".'
    if open_deeds:
        rows = deeds.memories(state, eid)
        kept = [{**m, "repaid": True} if m in open_deeds else m for m in rows]
        out.append(StateDelta("set", eid, deeds.REMEMBERS, kept))
    told = Template(line).safe_substitute(
        name=name, id=eid, how=found["how"], why=f"{found['why'].rstrip('.')}.", deeds=old
    )
    return out, told
