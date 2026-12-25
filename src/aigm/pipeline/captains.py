"""Captains who live their own lives (D-364, issue #1187).

A captain is an ordinary person with a record code keeps under ``captain``: ship, crew,
silver, temper, ambition, what they want their home to become, and what they think of each
other. Every few of the plans' days each does one thing for their own reasons, on the turn's
dice; no model is asked. They remember what was done to them and by whom, once they know of it,
and act on it days or weeks later, also toward the player (D-369; see ``captain_memory``).

There are many of them, and most stay light (D-371): a line in the ``ROSTER`` entity with a
name, a home port and the record, which no model is shown. What happens to them is their story.
When the player is in a port, code makes one who lives there a person like any other, who gets a
sheet when they are met (D-068). News is only ever about captains the player has dealt with; the
rest stay in the background. The game master thinks up names, homes, tempers and wishes.
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from string import Template

from aigm.coins import purse, worth
from aigm.core import CAMPAIGN_TARGET, GameState
from aigm.core.delta import apply_recorded_delta
from aigm.core.names import entity_title
from aigm.core.standing import ADJECTIVE, HIGH, LOW, PORTS, RELATIONSHIP, nations
from aigm.dice import BACKGROUND, Dice
from aigm.llm import load_fragment
from aigm.pipeline import deeds
from aigm.pipeline.captain_memory import (
    CLOSE,
    HATED,
    RIPE_DAYS,
    TALK,
    life_story,
    lived,
    open_memory,
    reason,
    remember,
    renown,
    still_told,
    weight,
)
from aigm.pipeline.deaths import dead, died_deltas, failed_jobs
from aigm.pipeline.errands import ERRAND
from aigm.pipeline.extraction import HOME
from aigm.pipeline.relations import relationship, start
from aigm.pipeline.returns import local
from aigm.ruleset import JSON, Coins, Reckoned, Ruleset, StateDelta

CAPTAIN = "captain"
"""The person's record, and the prompt that invents one."""
CAPTAINS = "captains"
"""The campaign record's key: the ``lived`` rounds of days, the ``news`` not yet too old, the day
some was last ``told``, the day new captains were last ``asked`` for, and the ``talk`` of deeds
that some captains have still to hear of."""
ROSTER = "captains_at_sea"
"""The one entity, of kind ``captains``, that holds the light ones by ID."""
ROUND = 3
"""Days in which each captain does one thing."""
ROUNDS_A_TURN = 31
"""Most rounds lived in one turn, about a season; the rest wait for the next."""
NEWS_KEPT = 8
NEWS_DAYS = 20
MANY = 40
"""How many captains sail these waters (D-371)."""
MISSING = 6
"""How many must be missing before new ones are thought up, all at once."""
BEFORE = 40
"""The rounds the first ones have already lived among themselves when the game begins."""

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
NAME_WORDS = 5
WORD_OF_MOUTH = 8
"""How much one captain's word about the player moves another who trusts them."""
MUCH = "a lot of"
"""What stands for an amount of silver in a memory, as nobody quotes the figure years later."""
WRONGS = ("robbed", "robbed_unseen", "burned", "cheated")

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
    record = {"ship": ship, "crew": crew, "silver": silver, "spirit": 60, "feels": dict(feels)}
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


def _record(state: GameState) -> JSON:
    record = (state.campaign or {}).get(CAPTAINS)
    return record if isinstance(record, dict) else {}


def _keep(state: GameState, record: JSON) -> StateDelta:
    return StateDelta("set", CAMPAIGN_TARGET, "", {**(state.campaign or {}), CAPTAINS: record})


def captains_name(state: GameState, eid: str) -> str:
    return entity_title(state.entities[eid].attrs) or eid


def news_delta(state: GameState, day: int, text: str, about: Sequence[str]) -> StateDelta:
    """One more thing worth hearing, which people may pass on."""
    record = {"lived": day // ROUND, **_record(state)}
    news = [*record.get("news", []), {"day": day, "text": text, "about": [*about]}]
    return _keep(state, {**record, "news": news[-NEWS_KEPT:]})


@dataclass
class _Life:
    """The captains while days pass: records changed in place, then told as deltas."""

    all: dict[str, JSON]
    names: dict[str, str]
    lines: Mapping[str, str]
    dice: Dice
    party: int = 0
    """What the player's party counts for among them."""
    owed: dict[str, list[JSON]] = field(default_factory=dict)
    """What each remembers the player for, with the ``day`` it happened."""
    thinks: dict[str, JSON] = field(default_factory=dict)
    """Each one's relationship with the player."""
    talk: list[JSON] = field(default_factory=list)
    homes: dict[str, object] = field(default_factory=dict)
    met: Collection[str] = ()
    """Those the player has dealt with: nobody else is ever news."""
    day: int = 0
    news: list[JSON] = field(default_factory=list)
    died: dict[str, str] = field(default_factory=dict)

    # The dice. Labels are background ones, so the player never sees these rolls.
    def d(self, sides: int, label: str) -> int:
        return self.dice.roll(1, sides, f"{BACKGROUND}captains: {label}")[0]

    def pick(self, weights: Mapping[str, int], label: str) -> str:
        left = self.d(sum(weights.values()), label)
        for name, share in weights.items():
            left -= share
            if left <= 0:
                return name
        raise AssertionError("weights add up to the die")

    def words(self, line: str, who: str, other: str = "", silver: object = MUCH) -> str:
        return Template(self.lines[line]).safe_substitute(
            who=self.names[who],
            other=self.names.get(other, ""),
            silver=silver,
            they="they",
            them="them",
        )

    def say(self, line: str, who: str, other: str = "", silver: int = 0, why: str = "") -> str:
        """An event in both lives, and news if the player knows either. Returns the deed as it
        is remembered."""
        text, deed = self.words(line, who, other, silver), self.words(line, who, other)
        if why:
            text = Template(self.lines["over"]).safe_substitute(news=text, why=why)
        unseen = line == "robbed_unseen"
        self.report(text, [c for c in (who, other) if c and not (unseen and c == who)])
        if f"was_{line}" in self.lines:
            lived(self.all[who], line, deed, self.day)
        if other and line in (*WRONGS, "duel"):
            lived(self.all[other], "duel" if line == "duel" else "wronged", deed, self.day)
        return deed

    def report(self, text: str, about: Sequence[str]) -> None:
        if not any(c in self.met for c in about):
            return
        for eid, name in self.names.items():
            if eid not in self.met:
                text = re.sub(rf"\b{re.escape(name)}\b", "another captain", text)
        self.news.append({"day": self.day, "text": text, "about": [*about]})

    def about(self) -> list[str]:
        return [c for c, r in self.all.items() if not r.get("gone") and c not in self.died]

    def feel(self, who: str, other: str, by: int) -> int:
        feels = self.all[who]["feels"]
        feels[other] = max(-100, min(100, feels.get(other, 0) + by))
        return feels[other]

    def lose(self, who: str, line: str, by: str = "") -> None:
        """``who`` is dead. Their friends blame the one who did it once they hear of it, and the
        closest takes up the oldest wrong ``who`` never settled."""
        self.died[who] = self.words(line, by or who, who)
        if by:
            self.tell(self.died[who], by, who, killed=True)
        left = open_memory(self.all[who], self.about(), self.day, good=False)
        if left is None:
            return
        friends = [
            c for c in self.about() if c != left["by"] and self.all[c]["feels"].get(who, 0) >= CLOSE
        ]
        if friends:
            heir = max(friends, key=lambda c: self.all[c]["feels"][who])
            remember(self.all[heir], left["what"], left["by"], False, left["day"])
            self.feel(heir, left["by"], -40)

    # Who knows
    def tell(self, what: str, by: str, to: str, good: bool = False, killed: bool = False) -> None:
        """A deed those there know of, and the others will hear of over the weeks."""
        row = {"what": what, "by": by, "to": to, "good": good, "day": self.day}
        self.talk.append({**row, "knows": [by, to], **({"killed": True} if killed else {})})

    def spread(self) -> None:
        here = self.about()
        for row in [*self.talk]:
            by = row["by"]
            if by not in self.names or by in self.died or self.all.get(by, {}).get("gone"):
                self.talk.remove(row)  # nothing is left to settle
            elif row.get("secret"):
                # Whoever shares a secret keeps it for as long as the friendship lasts.
                told = [
                    c
                    for c in row["knows"]
                    if c in here and c != by and self.all[c]["feels"].get(by, 0) <= HATED
                ]
                if told:
                    del row["secret"]
                    row["day"] = self.day
                    if by in here:
                        self.say("out", by, row["to"])
            else:
                for who in here:
                    feels = self.all[who]["feels"]
                    if not (feels.get(by) or feels.get(row["to"])) and who != row["to"]:
                        continue  # it is nothing to them
                    if who not in row["knows"] and self.d(3, "word gets round") == 1:
                        row["knows"] = [*row["knows"], who]
                        self.learn(who, row)
        self.talk = still_told(self.talk, self.day)

    def learn(self, who: str, row: JSON) -> None:
        """``who`` hears of a deed between two others, or at last who it was that wronged them."""
        captain, by, good = self.all[who], row["by"], row["good"]
        if who == row["to"]:
            self.feel(who, by, -40)
            return remember(captain, row["what"], by, good, self.day)
        felt = captain["feels"].get(row["to"], 0)
        if felt >= CLOSE:
            self.feel(who, by, 10 if good else -75 if row.get("killed") else -20)
            if row.get("killed"):
                remember(captain, row["what"], by, False, self.day)
        elif felt <= HATED:
            self.feel(who, by, -5 if good else 10)
        elif not good and TEMPERS[captain["temper"]][2] >= 5:
            self.feel(who, by, -10)

    def weigh(self, who: str) -> int:
        return captain_weight(self.all[who])

    def sink(self, who: str) -> None:
        captain = self.all[who]
        captain["ship"] = max(0, captain["ship"] - 1)
        captain["crew"] = min(captain["crew"], CREW[captain["ship"]])

    # A few days
    def turn(self) -> None:
        self.spread()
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
        # An old wrong first; without one, whoever they can't stand.
        wrong = open_memory(captain, others, self.day, good=False)
        foe = wrong["by"] if wrong else min(others, key=lambda c: feels.get(c, 0), default="")
        if wrong or feels.get(foe, 0) <= HATED:
            weights["score"] = max(2, -feels.get(foe, 0) * (1 + bold) // 25)
        debt = open_memory(captain, others, self.day, good=True)
        if debt and silver >= 200:
            weights["repay"] = 1 + honour
        mine = self.of_player(who)
        if mine:
            weights["player"] = 3
        what = self.pick(weights, "a few days")
        if what == "raid":
            self.raid(who, bold, cunning)
        elif what == "rest":
            captain["spirit"] = min(100, captain["spirit"] + 8)
            captain["crew"] = min(CREW[ship], captain["crew"] + self.d(20, "new hands"))
        elif what == "bigger":
            captain.update(ship=ship + 1, silver=silver - PRICE[ship + 1])
            self.say("bigger", who)
        elif what == "court":
            # Mostly those of the same port and those they know, now and then a stranger.
            near = [c for c in others if feels.get(c) or self.homes.get(c) == self.homes.get(who)]
            if not near or self.d(6, "a stranger") == 1:
                near = others
            self.court(who, near[self.d(len(near), "whom to court") - 1])
        elif what == "repay":
            assert debt is not None
            self.repay(who, debt)
        elif what == "player":
            assert mine is not None
            self.talk_of_player(who, mine)
        else:
            self.score(who, foe, wrong)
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
            self.rescue(who)
        else:
            captain["spirit"] -= 6

    def rescue(self, who: str) -> None:
        """A friend may help a beaten captain home, and that is a debt."""
        friends = [c for c in self.about() if self.all[c]["feels"].get(who, 0) >= CLOSE]
        if friends and self.d(2, "help at sea") == 1:
            friend = friends[self.d(len(friends), "who helps") - 1]
            deed = self.say("helped", friend, who)
            self.feel(who, friend, 20)
            remember(self.all[who], deed, friend, True, self.day)
            self.tell(deed, friend, who, good=True)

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
            deed = self.say("cheated", who, friend)
            remember(self.all[friend], deed, who, False, self.day)
            self.tell(deed, who, friend)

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
        if before < 45 <= after or before > HATED >= after:
            good = after > 0
            deed = self.say("friends" if good else "fell_out", who, other)
            for one, two in ((who, other), (other, who)):  # why they feel so, with nothing owed
                remember(self.all[one], deed, two, good, self.day, repaid=True)

    def repay(self, who: str, debt: JSON) -> None:
        captain, friend = self.all[who], debt["by"]
        silver = min(300, captain["silver"] // 4)
        captain["silver"] -= silver
        self.all[friend]["silver"] += silver
        debt["repaid"] = True
        deed = self.say("repaid", who, friend, round(silver, -1), why=debt["what"])
        self.feel(friend, who, 15)
        self.tell(deed, who, friend, good=True)

    def score(self, who: str, foe: str, wrong: JSON | None) -> None:
        """Settle it with ``foe``, over ``wrong`` if there is one. Blood is the rarest way."""
        captain, enemy = self.all[who], self.all[foe]
        _, greed, honour, cunning = TEMPERS[captain["temper"]]
        why = wrong["what"] if wrong else reason(captain, foe, False)
        stronger = self.weigh(foe) > self.weigh(who) * 3 // 2
        weights = {"duel": max(1, honour - 2 * stronger), "slander": cunning + 3 * stronger}
        if enemy["silver"] > 300:
            weights["rob"] = 2 + greed
            if not stronger:  # a stronger one doesn't pay for peace
                weights["bargain"] = 2 + honour
        if enemy["ship"]:
            weights["burn"] = (6 - honour) // 2
        how = self.pick(weights, "a score")
        if wrong:
            wrong["repaid"] = True
        # Blood and silver cool it for a while.
        captain["feels"][foe] = -20
        if how == "rob":
            silver = enemy["silver"] * (2 + self.d(3, "a store")) // 10
            enemy["silver"] -= silver
            captain["silver"] += silver
            if self.d(12, "a dark night") <= cunning:
                return self.unseen(who, foe, round(silver, -1))
            self.wrong(who, foe, "robbed", round(silver, -1), why)
        elif how == "burn":
            self.sink(foe)
            self.wrong(who, foe, "burned", 0, why)
        elif how == "slander":
            self.say("slander", who, foe, why=why)
            for other in self.about():
                if other != foe and self.all[other]["feels"].get(who, 0) >= CLOSE:
                    self.feel(other, foe, -15)
            self.feel(foe, who, -10)
        elif how == "bargain":
            silver = min(500, enemy["silver"] // 3)
            enemy["silver"] -= silver
            captain["silver"] += silver
            self.say("bargain", who, foe, round(silver, -1), why)
            captain["feels"][foe] = 0
            enemy["feels"][who] = max(0, enemy["feels"].get(who, 0))
        else:
            mine, theirs = TEMPERS[captain["temper"]][0], TEMPERS[enemy["temper"]][0]
            won = self.d(6, "a duel") + mine >= self.d(6, "a duel") + theirs
            winner, loser = (who, foe) if won else (foe, who)
            if self.d(6, "a duel's end") == 1:
                self.say("killed", winner, loser, why=why)
                return self.lose(loser, "killed", winner)
            self.say("duel", winner, loser, why=why)

    def wrong(self, who: str, foe: str, line: str, silver: int, why: str) -> None:
        deed = self.say(line, who, foe, silver, why)
        self.feel(foe, who, -40)
        remember(self.all[foe], deed, who, False, self.day)
        self.tell(deed, who, foe)

    def unseen(self, who: str, foe: str, silver: int) -> None:
        """Nobody knows who it was but ``who`` and their closest friend."""
        self.say("robbed_unseen", who, foe, silver)
        feels = self.all[who]["feels"]
        friends = [c for c in self.about() if c != foe and feels.get(c, 0) >= CLOSE]
        knows = [who, *([max(friends, key=lambda c: feels[c])] if friends else [])]
        row = {"what": self.words("secret", who, foe), "by": who, "to": foe, "good": False}
        self.talk.append({**row, "day": self.day, "knows": knows, "secret": True})

    # The player among them
    def of_player(self, who: str) -> JSON | None:
        """The oldest deed of the player's that ``who`` would talk of now. A captain who counts
        for more than the party keeps a wrong for the day they meet (D-147)."""
        for row in self.owed.get(who, []):
            if row.get("repaid") or self.day - row["day"] < RIPE_DAYS:
                continue
            if row.get("good") or self.weigh(who) <= self.party:
                return row
        return None

    def talk_of_player(self, who: str, row: JSON) -> None:
        row["repaid"] = True
        good = bool(row.get("good"))
        line = Template(self.lines["player_good" if good else "player_bad"])
        text = line.safe_substitute(who=self.names[who], what=row["what"], hero=row["name"])
        self.report(text, [who])
        for other in self.about():
            if other != who and self.all[other]["feels"].get(who, 0) >= CLOSE:
                rel = self.thinks.get(other) or start("curious") or {}
                by = WORD_OF_MOUTH if good else -WORD_OF_MOUTH
                self.thinks[other] = {**rel, "score": max(LOW, min(HIGH, rel["score"] + by))}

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
            deed = self.say("lent", friend, who)
            self.feel(who, friend, 20)
            remember(captain, deed, friend, True, self.day)
            self.tell(deed, friend, who, good=True)
            line = ""
        if captain["silver"] >= price and self.d(3, "a ship for sale") == 1 or not line:
            crew = 20 + self.d(20, "a first crew")
            captain.update(ship=1, crew=crew, silver=captain["silver"] - price, spirit=60)
            if line:
                self.say(line, who)


def captain_weight(captain: JSON) -> int:
    ship = captain["ship"]
    manned = captain["crew"] / CREW[ship] if ship else 0
    return weight(ship, manned, captain["silver"], renown(captain))


def party_weight(state: GameState, ruleset: Ruleset, pcs: Collection[str]) -> int:
    """What the player's party counts for among captains: ship, crew, silver and name."""
    ship, manned, name = (
        ruleset.reckoned(state.to_json()) if isinstance(ruleset, Reckoned) else (0, 0.0, 0)
    )
    units = ruleset.coin_units() if isinstance(ruleset, Coins) else {}
    held = sum(worth(purse(state.entities[pc].attrs, units), units) for pc in pcs)
    silver = held // units.get("silver", min(units.values())) if units else 0
    return weight(ship, manned, silver, name)


def rounds_due(state: GameState, day: int) -> int:
    """How many rounds the captains have still to live, at most a turn's worth. The first turn
    only starts their count."""
    lived = _record(state).get("lived")
    return 0 if lived is None else max(0, min(ROUNDS_A_TURN, day // ROUND - lived))


def busy_captains(state: GameState, with_party: Collection[str]) -> set[str]:
    """The captains with no days of their own: with the player, on an errand or held on one."""
    return {c for c in captains(state) if c in with_party or ERRAND in state.entities[c].attrs}


def live(
    state: GameState,
    day: int,
    with_party: Collection[str],
    dice: Dice,
    lines: Mapping[str, str],
    party: int = 0,
    day_size: int = 1,
) -> tuple[list[StateDelta], bool]:
    """The days that have passed, and whether new captains are wanted, at most once a day.
    ``with_party`` are busy with the player: they neither act nor are acted on. So is anyone sent
    on an errand. ``party`` is what the party counts for, and ``day_size`` a day on the clock."""
    known, unknown, record = captains(state), light(state), _record(state)
    if not known and not record:
        return [], False
    due = rounds_due(state, day)
    if "lived" not in record:  # nothing yet, or counted in months, as before D-371
        record = {}
    after = {"lived": day // ROUND, "news": [], **record}
    deltas: list[StateDelta] = []
    if due:
        deltas = _rounds(state, day, due, with_party, dice, lines, party, day_size, after)
        for delta in deltas:
            state = apply_recorded_delta(state, delta)
        known, unknown = captains(state), light(state)
    wanted = MANY - len(known) - len(unknown) >= MISSING and record.get("asked") != day
    if wanted:
        after["asked"] = day
    return ([*deltas, _keep(state, after)] if after != record else deltas), wanted


def _rounds(
    state: GameState,
    day: int,
    due: int,
    with_party: Collection[str],
    dice: Dice,
    lines: Mapping[str, str],
    party: int,
    day_size: int,
    after: JSON,
) -> list[StateDelta]:
    """``due`` rounds of everybody who is free, and ``after``, the record, brought up to date."""
    known, unknown = captains(state), light(state)
    busy = busy_captains(state, with_party)
    free = {c: copy.deepcopy(r) for c, r in [*known.items(), *unknown.items()] if c not in busy}
    owed = {  # the plans' days may run behind the clock's
        c: [
            {
                **m,
                "name": deeds.hero_name(state, m),
                "day": day - (state.clock - m["at"]) // day_size,
            }
            for m in deeds.memories(state, c)
            if type(m.get("at")) is int
        ]
        for c in known
        if c not in busy
    }
    thinks = {c: rel for c in owed if (rel := relationship(state, c)) is not None}
    thinks |= {c: r[RELATIONSHIP] for c, r in unknown.items() if RELATIONSHIP in r}
    names = {c: captains_name(state, c) for c in known}
    names |= {c: r["name"] for c, r in unknown.items()}
    homes = {c: state.entities[c].attrs.get(HOME) for c in known}
    homes |= {c: r["home"] for c, r in unknown.items()}
    # One roll in the turn's log stands for all of theirs, which would fill it.
    (seed,) = dice.roll(1, 2**31 - 1, f"{BACKGROUND}captains: the days that pass")
    talk = copy.deepcopy(after.get(TALK, []))
    met = {c for c in known if state.entities[c].attrs.get("knows_player")}
    life = _Life(free, names, lines, Dice(seed), party, owed, {**thinks}, talk, homes, met)
    for count in range(after["lived"] + 1, after["lived"] + due + 1):
        life.day = count * ROUND
        life.turn()
    for c, rel in life.thinks.items():
        if c in unknown:  # what a light one has heard of the player waits for when they meet
            free[c][RELATIONSHIP] = rel
    left = {
        c: free.get(c, r)
        for c, r in unknown.items()
        if c not in life.died and not free.get(c, r).get("gone")
    }
    for record in free.values():  # nobody keeps count of light ones who are no more
        record["feels"] = {
            c: n for c, n in record["feels"].items() if c in left or c in state.entities
        }
    deltas = [
        StateDelta("set", c, CAPTAIN, free[c])
        for c in owed
        if free[c] != state.entities[c].attrs[CAPTAIN]
    ]
    if left != unknown:
        deltas.append(StateDelta("set", ROSTER, "", {"kind": CAPTAINS, **left}))
    for who, rows in owed.items():
        settled = [(r["what"], r["at"]) for r in rows if r.get("repaid")]
        old = deeds.memories(state, who)
        new = [{**m, "repaid": True} if (m["what"], m.get("at")) in settled else m for m in old]
        if new != old:
            deltas.append(StateDelta("set", who, deeds.REMEMBERS, new))
    deltas += [
        StateDelta("set", c, RELATIONSHIP, rel)
        for c, rel in life.thinks.items()
        if c in owed and rel != thinks.get(c)
    ]
    for who in owed:
        if free[who].get("gone"):
            deltas += failed_jobs(state, who, "The giver left for good")
        if who in life.died:
            deltas += died_deltas(state, who, life.died[who], None)
    news = [n for n in [*after["news"], *life.news] if day - n["day"] <= NEWS_DAYS]
    after |= {"lived": after["lived"] + due, "news": news[-NEWS_KEPT:]}
    if life.talk or TALK in after:
        after[TALK] = life.talk
    return deltas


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
    text: str, state: GameState, day: int, dice: Dice, lines: Mapping[str, str]
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """The captains the game master thought up, added to the roster, and the rows code refused.
    The first ones have lived a while among themselves, so that they have a past."""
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
    if not first:
        return deltas, bad
    # The past of the first ones, lived by the same rules, without the captains of the setting.
    record = _record(state)
    past = {"lived": day // ROUND - BEFORE, "news": []}
    then = apply_recorded_delta(state, deltas[0])
    deltas += _rounds(then, day, BEFORE, [*captains(state)], dice, lines, 0, 1, past)
    talk = still_told([*record.get(TALK, []), *past.get(TALK, [])], day)
    return [*deltas, _keep(state, {**record, TALK: talk})], bad


# ---- What the player meets


def in_port_deltas(state: GameState) -> list[StateDelta]:
    """A light captain of the port the player is in becomes a person who usually is there, so
    that they can be met: one at a time, and whoever has most to do with those already met."""
    here, known = state.scene.location, captains(state)
    sea = {c: r for c, r in light(state).items() if r[HOME] == here}
    unmet = [
        c
        for c in known
        if "vision" not in known[c]  # the setting's own wait for nobody
        and not state.entities[c].attrs.get("knows_player")
        and state.entities[c].attrs.get(HOME) == here
    ]
    if not sea or unmet or state.fight:
        return []

    def ties(eid: str) -> int:
        return sum(abs(n) for c, n in sea[eid]["feels"].items() if c in known)

    eid = max(sea, key=lambda c: (ties(c), captain_weight(sea[c])))
    kept = {k: v for k, v in sea[eid].items() if k not in ("name", HOME, RELATIONSHIP)}
    person = {"name": sea[eid]["name"], "label": "a ship's captain", HOME: here, CAPTAIN: kept}
    if RELATIONSHIP in sea[eid]:
        person[RELATIONSHIP] = sea[eid][RELATIONSHIP]
    return [
        StateDelta("remove", ROSTER, eid),
        StateDelta("create", eid, "", {"kind": "character", **person}),
    ]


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


def _seen(party: int, captain: int) -> str:
    if party * 2 < captain:
        return "nobody much"
    if party * 5 < captain * 4:
        return "somebody small, but worth watching"
    return "an equal" if party * 4 <= captain * 5 else "stronger than they are"


def captains_brief(
    state: GameState,
    here: Collection[str],
    day: int,
    lines: Mapping[str, str],
    party: int | None = None,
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
        facts.append(f"wants {AMBITIONS[captain['ambition']]}")
        if captain.get("vision"):
            facts.append(f"sees this place as {captain['vision']}")
        feels = [(n, c) for c, n in sorted(captain["feels"].items()) if c in living]
        for n, c in feels:
            if n >= 45 or n <= HATED:
                why = reason(captain, c, n > 0)
                verb = "trusts" if n > 0 else "hates"
                facts.append(f"{verb} {captains_name(state, c)}" + (f" ({why})" if why else ""))
        facts += [
            f"keeps secret that {t['what']}"
            for t in record.get(TALK, [])
            if t.get("secret") and eid in t["knows"]
        ]
        if story := life_story(captain, lines):
            facts.append(f"has lived through this: {story}")
        if party is not None:
            facts.append(f"takes the player for {_seen(party, captain_weight(captain))}")
        text += "\n" + Template(lines["here"]).safe_substitute(
            name=captains_name(state, eid),
            facts="; ".join(facts),
            they="they",
            them="them",
            their="their",
        )
    return text, deltas
