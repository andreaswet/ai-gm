"""Captains who live their own lives (D-364, issue #1187).

A captain is an ordinary person with a record code keeps under ``captain``: ship, crew,
silver, temper, ambition, what they want their home to become, and what they think of each
other. About once a month of the plans' days each does one thing for their own reasons, on the
turn's dice; no model is asked. What is worth hearing becomes news, which people may pass on.

When few are left the game master invents a new one, who then is a person like any other
(D-068). Code decides when, and sets the ship, the crew and the silver.
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from string import Template

from aigm.core import CAMPAIGN_TARGET, Entity, GameState
from aigm.core.names import entity_title
from aigm.dice import BACKGROUND, Dice
from aigm.llm import load_fragment
from aigm.pipeline.deaths import dead, died_deltas, failed_jobs
from aigm.pipeline.errands import ERRAND
from aigm.pipeline.extraction import HOME
from aigm.pipeline.returns import local
from aigm.ruleset import JSON, StateDelta

CAPTAIN = "captain"
"""The person's record, and the prompt that invents one."""
CAPTAINS = "captains"
"""The campaign record's key: the ``month`` last lived, the ``news`` not yet too old, the day
some was last ``told``, and the month a newcomer last ``rose``."""
MONTH = 30
MONTHS_A_TURN = 12
"""Most months lived in one turn; the rest wait for the next."""
NEWS_KEPT = 8
NEWS_DAYS = 120
FEW = 3
"""With this many captains or fewer, a newcomer may step up."""
RISE_CHANCE, RISE_REST, RISE_FIRST = 12, 7, 24
"""The chance in a hundred each month that one does, the months between two, and the months
before the first, so that the setting's own captains have their time."""

TEMPERS: Mapping[str, tuple[int, int, int, int]] = {
    "bold": (5, 3, 3, 2),
    "careful": (2, 3, 3, 4),
    "greedy": (3, 5, 2, 3),
    "honourable": (3, 2, 5, 3),
    "sly": (2, 4, 2, 5),
    "cruel": (5, 4, 1, 3),
}
"""Each temper's boldness, greed, honour and cunning, 1 to 5."""
AMBITIONS: Mapping[str, str] = {
    "first": "to be the one all others answer to",
    "rich": "to get rich and get out",
    "rule": "to rule this place",
    "free": "to obey nobody",
    "fame": "to be remembered",
    "cause": "to fight for something worth it",
}
CLASHES = ({"first"}, {"rule"}, {"first", "rule"}, {"rule", "free"})
"""Ambitions that don't go together, so that their company is more often a quarrel."""
SHIPS = ("no ship", "a small ship", "a middling ship", "a great ship")
CREW = (0, 80, 130, 200)
PRICE = (0, 500, 1800, 4500)
FORTUNE = 7000
"""Silver at which a captain who wants to get rich leaves for good."""
WORDS = {"name": 6, "description": 40, "vision": 20, "arrival": 30}
WHY_WORDS = 20

_TEXT = {"type": "string"}
CAPTAIN_SCHEMA: JSON = {
    "type": "object",
    "required": [*WORDS, "temper", "ambition", "ship", "tie"],
    "properties": {
        **{k: {**_TEXT, "description": f"At most {n} words."} for k, n in WORDS.items()},
        "temper": {"enum": list(TEMPERS)},
        "ambition": {"enum": list(AMBITIONS)},
        "ship": {"enum": [1, 2]},
        "tie": {
            "type": "object",
            "required": ["id", "kind", "why"],
            "properties": {"id": _TEXT, "kind": {"enum": ["friend", "enemy"]}, "why": _TEXT},
        },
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
    if not isinstance(row.get("vision"), str) or not row["vision"].strip():
        return {}, "captain needs a vision"
    if not isinstance(feels, dict) or any(
        type(n) is not int or abs(n) > 100 for n in feels.values()
    ):
        return {}, "captain feels gives other captains' IDs a number from -100 to 100"
    record = {"ship": ship, "crew": crew, "silver": silver, "spirit": 60, "feels": dict(feels)}
    return {**record, **{k: row[k] for k in ("temper", "ambition", "vision")}}, None


def captains(state: GameState) -> dict[str, JSON]:
    """The living captains who are still about, by ID."""
    return {
        eid: e.attrs[CAPTAIN]
        for eid, e in sorted(state.entities.items())
        if isinstance(e.attrs.get(CAPTAIN), dict)
        and not e.attrs[CAPTAIN].get("gone")
        and not dead(state, eid)
    }


def _record(state: GameState) -> JSON:
    record = (state.campaign or {}).get(CAPTAINS)
    return record if isinstance(record, dict) else {}


def _keep(state: GameState, record: JSON) -> StateDelta:
    return StateDelta("set", CAMPAIGN_TARGET, "", {**(state.campaign or {}), CAPTAINS: record})


def captains_name(state: GameState, eid: str) -> str:
    return entity_title(state.entities[eid].attrs) or eid


def news_delta(state: GameState, day: int, text: str, about: Sequence[str]) -> StateDelta:
    """One more thing worth hearing, which people may pass on."""
    record = {"month": day // MONTH, **_record(state)}
    news = [*record.get("news", []), {"day": day, "text": text, "about": [*about]}]
    return _keep(state, {**record, "news": news[-NEWS_KEPT:]})


@dataclass
class _Life:
    """The captains while months pass: records changed in place, then told as deltas."""

    all: dict[str, JSON]
    names: dict[str, str]
    lines: Mapping[str, str]
    dice: Dice
    day: int = 0
    news: list[JSON] = field(default_factory=list)
    died: dict[str, str] = field(default_factory=dict)

    # The dice. Labels are background ones, so the player never sees these rolls.
    def d(self, sides: int, label: str) -> int:
        return self.dice.roll(1, sides, f"{BACKGROUND}captains: {label}")[0]

    def pick(self, weights: Mapping[str, int], label: str) -> str:
        left = self.d(sum(weights.values()), label)
        for name, weight in weights.items():
            left -= weight
            if left <= 0:
                return name
        raise AssertionError("weights add up to the die")

    def say(self, line: str, who: str, other: str = "", silver: int = 0) -> None:
        words = {"who": self.names[who], "other": self.names.get(other, ""), "silver": silver}
        text = Template(self.lines[line]).safe_substitute(words, they="they", them="them")
        self.news.append({"day": self.day, "text": text, "about": [who, *filter(None, [other])]})

    def about(self) -> list[str]:
        return [c for c, r in self.all.items() if not r.get("gone") and c not in self.died]

    def feel(self, who: str, other: str, by: int) -> int:
        feels = self.all[who]["feels"]
        feels[other] = max(-100, min(100, feels.get(other, 0) + by))
        return feels[other]

    def lose(self, who: str, line: str, by: str = "") -> None:
        """``who`` is dead, and their friends know whom to blame."""
        self.died[who] = Template(self.lines[line]).safe_substitute(
            who=self.names[by or who], other=self.names[who], they="they", them="them"
        )
        for friend in self.about():
            if by and friend != by and self.all[friend]["feels"].get(who, 0) > 40:
                self.feel(friend, by, -75)

    def sink(self, who: str) -> None:
        captain = self.all[who]
        captain["ship"] = max(0, captain["ship"] - 1)
        captain["crew"] = min(captain["crew"], CREW[captain["ship"]])

    # A month
    def month(self) -> None:
        for who in list(self.all):
            if who in self.about():
                self.act(who)

    def act(self, who: str) -> None:
        captain = self.all[who]
        bold, greed, honour, cunning = TEMPERS[captain["temper"]]
        others = [c for c in self.about() if c != who]
        if captain["ship"] == 0:
            return self.ashore(who, others)
        captain["spirit"] -= 2
        captain["silver"] = captain["silver"] * 95 // 100
        if captain["spirit"] < 20 and self.d(2, "a vote") == 1:
            captain.update(ship=0, crew=0, spirit=50)
            return self.say("voted_out", who)
        ship, silver = captain["ship"], captain["silver"]
        weights = {"raid": 6 + 2 * bold, "rest": 6}
        if ship < 3 and silver > PRICE[ship + 1] * 5 // 4:
            weights["bigger"] = 10
        if others:
            weights["court"] = 3 + honour + (4 if captain["ambition"] in ("first", "cause") else 0)
        feels = captain["feels"]
        foe = min(others, key=lambda c: feels.get(c, 0), default="")
        if foe and feels.get(foe, 0) <= -35:
            weights["score"] = -feels[foe] * (1 + bold) // 25
        what = self.pick(weights, "a month")
        if what == "raid":
            self.raid(who, bold, cunning)
        elif what == "rest":
            captain["spirit"] = min(100, captain["spirit"] + 8)
            captain["crew"] = min(CREW[ship], captain["crew"] + self.d(20, "new hands"))
        elif what == "bigger":
            captain.update(ship=ship + 1, silver=silver - PRICE[ship + 1])
            self.say("bigger", who)
        elif what == "court":
            self.court(who, others[self.d(len(others), "whom to court") - 1])
        else:
            self.score(who, foe, greed, honour)
        if captain["ambition"] == "rich" and captain["silver"] > FORTUNE:
            captain["gone"] = "retired"
            self.say("retired", who)

    def raid(self, who: str, bold: int, cunning: int) -> None:
        captain, luck = self.all[who], self.d(100, "a raid")
        good = 35 + 4 * cunning + 4 * captain["ship"]
        if luck <= good:
            prize = captain["ship"] * (100 + self.d(400, "a prize"))
            captain["silver"] += prize
            captain["spirit"] = min(100, captain["spirit"] + 8)
            if luck <= 6:
                captain["silver"] += prize * 2
                self.say("prize", who, silver=round(prize * 3, -2))
            elif luck <= 22:
                self.cheat(who, prize)
        elif luck > 98 - bold:  # a warship; the bold don't turn in time
            if self.d(8, "a warship") == 1:
                self.say("sunk", who)
                return self.lose(who, "sunk")
            self.sink(who)
            captain["crew"] //= 2
            captain["spirit"] -= 12
            self.say("beaten", who)
        else:
            captain["spirit"] -= 6

    def cheat(self, who: str, prize: int) -> None:
        """The prize was taken together with a friend, and greed may be the stronger."""
        captain = self.all[who]
        _, greed, honour, _ = TEMPERS[captain["temper"]]
        feels = captain["feels"]
        trusts = [
            c
            for c in self.about()
            if c != who and min(feels.get(c, 0), self.all[c]["feels"].get(who, 0)) >= 30
        ]
        friend = max(trusts, key=lambda c: feels[c], default="")
        if friend and self.d(10, "a shared prize") <= greed - honour + 3:
            captain["silver"] += prize
            self.feel(friend, who, -90)
            self.feel(who, friend, -40)
            self.say("cheated", who, friend)

    def court(self, who: str, other: str) -> None:
        warm = 10 + self.d(10, "good company")
        mine, theirs = self.all[who], self.all[other]
        apart = abs(TEMPERS[mine["temper"]][2] - TEMPERS[theirs["temper"]][2])
        clash = {mine["ambition"], theirs["ambition"]} in CLASHES
        if self.d(6, "a quarrel") <= apart + 2 * clash:
            warm = -warm
        before = self.all[who]["feels"].get(other, 0)
        after = self.feel(who, other, warm)
        self.feel(other, who, warm)
        if before < 45 <= after:
            self.say("friends", who, other)

    def score(self, who: str, foe: str, greed: int, honour: int) -> None:
        captain, enemy = self.all[who], self.all[foe]
        weights = {"duel": 2 + honour}
        if enemy["silver"] > 300:
            weights["rob"] = 2 + greed
        if enemy["ship"]:
            weights["burn"] = 6 - honour
        how = self.pick(weights, "a score")
        if how == "rob":
            silver = enemy["silver"] * (2 + self.d(3, "a store")) // 10
            enemy["silver"] -= silver
            captain["silver"] += silver
            self.say("robbed", who, foe, round(silver, -1))
            self.feel(foe, who, -40)
        elif how == "burn":
            self.sink(foe)
            self.say("burned", who, foe)
            self.feel(foe, who, -40)
        else:
            mine, theirs = TEMPERS[captain["temper"]][0], TEMPERS[enemy["temper"]][0]
            won = self.d(6, "a duel") + mine >= self.d(6, "a duel") + theirs
            winner, loser = (who, foe) if won else (foe, who)
            if self.d(6, "a duel's end") == 1:
                self.say("killed", winner, loser)
                return self.lose(loser, "killed", winner)
            self.say("duel", winner, loser)
        # Blood and silver cool it for a while.
        captain["feels"][foe] = -20

    def ashore(self, who: str, others: Sequence[str]) -> None:
        captain = self.all[who]
        captain["silver"] += self.d(40, "odd jobs")
        price, line = 300, "back"
        friend = next(
            (c for c in others if self.all[c]["feels"].get(who, 0) >= 45
             and self.all[c]["silver"] > 1000), None
        )  # fmt: skip
        if captain["silver"] < price and friend is not None:
            self.all[friend]["silver"] -= price
            captain["silver"] += price
            self.say("lent", friend, who)
            self.feel(who, friend, 20)
            line = ""
        if captain["silver"] >= price and self.d(3, "a ship for sale") == 1 or not line:
            crew = 20 + self.d(20, "a first crew")
            captain.update(ship=1, crew=crew, silver=captain["silver"] - price, spirit=60)
            if line:
                self.say(line, who)


def months_due(state: GameState, day: int) -> int:
    """How many months the captains have still to live, at most a turn's worth. The first turn
    only starts their count."""
    record = _record(state)
    if not record:
        return 0
    return max(0, min(MONTHS_A_TURN, day // MONTH - record["month"]))


def busy_captains(state: GameState, with_party: Collection[str]) -> set[str]:
    """The captains with no month of their own: with the player, on an errand or held on one."""
    return {c for c in captains(state) if c in with_party or ERRAND in state.entities[c].attrs}


def live(
    state: GameState, day: int, with_party: Collection[str], dice: Dice, lines: Mapping[str, str]
) -> tuple[list[StateDelta], bool]:
    """The months that have passed, and whether a newcomer steps up. ``with_party`` are busy with
    the player: they neither act nor are acted on. So is anyone sent on an errand. Once the count
    has started, newcomers can come even when every captain is gone."""
    everyone, record = captains(state), _record(state)
    if not everyone and not record:
        return [], False
    if not record:
        start = {"month": day // MONTH, "news": [], "rose": day // MONTH + RISE_FIRST - RISE_REST}
        return [_keep(state, start)], False
    due = months_due(state, day)
    if not due:
        return [], False
    busy = busy_captains(state, with_party)
    free = {c: copy.deepcopy(r) for c, r in everyone.items() if c not in busy}
    life = _Life(free, {c: captains_name(state, c) for c in everyone}, lines, dice)
    rose, wanted = record.get("rose", record["month"] - RISE_REST), False
    for month in range(record["month"] + 1, record["month"] + due + 1):
        life.day = month * MONTH
        life.month()
        if len(life.about()) + len(busy) <= FEW and month - rose >= RISE_REST and not wanted:
            wanted = life.d(100, "somebody new") <= RISE_CHANCE
    deltas = [
        StateDelta("set", c, CAPTAIN, r)
        for c, r in free.items()
        if r != state.entities[c].attrs[CAPTAIN]
    ]
    for who, captain in free.items():
        if captain.get("gone"):
            deltas += failed_jobs(state, who, "The giver left for good")
    for who, cause in life.died.items():
        deltas += died_deltas(state, who, cause, None)
    news = [n for n in [*record["news"], *life.news] if day - n["day"] <= NEWS_DAYS]
    after = {**record, "month": record["month"] + due, "news": news[-NEWS_KEPT:], "rose": rose}
    return [*deltas, _keep(state, after)], wanted


# ---- Somebody new


def _describe(state: GameState, eid: str) -> str:
    entity = state.entities[eid]
    record = entity.attrs[CAPTAIN]
    wants = AMBITIONS[record["ambition"]]
    text = f"- {eid}: {captains_name(state, eid)}, {record['temper']}, wants {wants}"
    return f"{text}. {entity.attrs.get('description', '')}".rstrip()


def captain_slots(state: GameState, story: str) -> dict[str, str]:
    living = captains(state)
    gone = [
        eid for eid, e in sorted(state.entities.items())
        if isinstance(e.attrs.get(CAPTAIN), dict) and eid not in living
    ]  # fmt: skip
    home = _home(state)
    place = state.entities.get(home or "")
    return {
        "home": f"{captains_name(state, home)}. {place.place_description}"
        if home and place
        else "(unknown)",
        "living": "\n".join(_describe(state, c) for c in living) or "(none)",
        "gone": "\n".join(_describe(state, c) for c in gone) or "(none)",
        "news": "\n".join(f"- {n['text']}" for n in _record(state).get("news", [])) or "(nothing)",
        "story": story or "(just begun)",
    }


def _home(state: GameState) -> str | None:
    """Where the captains live: the first one's home, living or gone."""
    for _, entity in sorted(state.entities.items()):
        home = entity.attrs.get(HOME)
        if isinstance(entity.attrs.get(CAPTAIN), dict) and home in state.entities:
            return home
    return None


def risen_deltas(
    text: str, state: GameState, day: int, dice: Dice
) -> tuple[list[StateDelta], str | None]:
    """The newcomer the game master invented, as a person of the game, or why not."""
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        return [], "a captain must be an object"
    for key, limit in WORDS.items():
        value = data.get(key)
        if not isinstance(value, str) or not 1 <= len(value.split()) <= limit:
            return [], f"a captain needs a {key} of at most {limit} words"
    said = {key: " ".join(data[key].split()) for key in WORDS}
    if data.get("temper") not in [*TEMPERS] or data.get("ambition") not in [*AMBITIONS]:
        return [], "a captain needs a listed temper and ambition"
    taken = {str(e.attrs.get("name", "")).casefold() for e in state.entities.values()}
    if said["name"].casefold() in taken:
        return [], "somebody has that name already"
    stem = re.sub(r"[^a-z0-9]+", "_", said["name"].lower()).strip("_")[:40] or CAPTAIN
    eid = next(
        i for i in (stem, *(f"{stem}_{n}" for n in range(2, 999))) if i not in state.entities
    )
    ship = 2 if data.get("ship") == 2 else 1
    label = f"{BACKGROUND}captains: a newcomer's"
    (hands,), (silver,) = dice.roll(1, 30, f"{label} crew"), dice.roll(1, 600, f"{label} silver")
    record, why = new_captain(
        {"ship": ship, "crew": (25 + hands) * ship, "silver": silver}
        | {"temper": data["temper"], "ambition": data["ambition"], "vision": said["vision"]}
    )
    if why:
        return [], why
    deltas, notes, about = [], f"Wants this place to become: {said['vision']}", [eid]
    tie = data.get("tie") if isinstance(data.get("tie"), dict) else {}
    living = captains(state)
    reason = " ".join(str(tie.get("why") or "").split()[:WHY_WORDS])
    if tie.get("id") in [*living] and tie.get("kind") in ("friend", "enemy") and reason:
        other = tie["id"]
        by = 50 if tie["kind"] == "friend" else -50
        record["feels"][other] = by
        theirs = {**living[other], "feels": {**living[other]["feels"], eid: by}}
        deltas.append(StateDelta("set", other, CAPTAIN, theirs))
        notes += f". {tie['kind'].title()} of {captains_name(state, other)}: {reason}"
    attrs = {"name": said["name"], "description": said["description"], "notes": notes}
    attrs |= {CAPTAIN: record}
    if (home := _home(state)) is not None:
        attrs[HOME] = home
    kept = _record(state)
    news = [*kept.get("news", []), {"day": day, "text": said["arrival"], "about": about}]
    after = {**kept, "news": news[-NEWS_KEPT:], "rose": kept["month"]}
    person = Entity(eid, "character", attrs)
    return [
        StateDelta("create", eid, "", {"kind": person.kind, **attrs}),
        *deltas,
        _keep(state, after),
    ], None


# ---- What the player meets


def _hears(state: GameState, here: Collection[str]) -> bool:
    """Whether somebody here would know: in the captains' home waters, or in any port."""
    home = _home(state)
    if home is None or not here or state.fight:
        return False
    if local(state, home) & local(state, state.scene.location):
        return True
    return any("market" in p.attrs for p in state.place_chain(state.scene.location))


def captains_brief(
    state: GameState, here: Collection[str], day: int, lines: Mapping[str, str]
) -> tuple[str, list[StateDelta]]:
    """One piece of news a day where people would know it, each once, and what the narrator needs
    to play a captain who is here."""
    text, deltas, record = "", [], _record(state)
    if record.get("told") != day and _hears(state, here):
        fresh = [n for n in record.get("news", []) if not n.get("told")]
        # Nobody here has to be told what they did themselves.
        item = next((n for n in fresh if not set(n["about"]) & set(here)), None)
        if item is not None:
            text += "\n" + Template(lines["heard"]).safe_substitute(news=item["text"])
            news = [{**n, "told": True} if n is item else n for n in record["news"]]
            deltas.append(_keep(state, {**record, "news": news, "told": day}))
    living = captains(state)
    for eid in here:
        if eid not in living:
            continue
        captain = living[eid]
        facts = [f"{captain['temper']}, has {SHIPS[captain['ship']]}"]
        facts += [
            f"wants {AMBITIONS[captain['ambition']]}",
            f"sees this place as {captain['vision']}",
        ]
        feels = [(n, c) for c, n in sorted(captain["feels"].items()) if c in living]
        facts += [f"trusts {captains_name(state, c)}" for n, c in feels if n >= 45]
        facts += [f"hates {captains_name(state, c)}" for n, c in feels if n <= -35]
        text += "\n" + Template(lines["here"]).safe_substitute(
            name=captains_name(state, eid), facts="; ".join(facts), they="they", their="their"
        )
    return text, deltas
