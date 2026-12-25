"""What nations settle: prices on heads, letters of marque, war and peace (D-376, issue #1218).

Each nation keeps its own record, by ``aigm.core.standing``: whom it wants and for how much, who
holds its letter and whom it is at war with. The rules put up the price on the party's head. For
captains the game master model answers a deed with a price or a letter, and starts and ends wars
(``developments``); code refuses what can't be so.

In a nation's port the party can see a notice of one wanted captain at a time, who then can be
looked for, take the nation's letter against an enemy, and collect what it owes them. The intent
model only names which, and code moves the silver.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from string import Template

from aigm.coins import COINS, purse
from aigm.core import GameState, apply_delta
from aigm.core.delta import SCENE_TARGET
from aigm.core.standing import (
    HEROES,
    LETTERS,
    NEUTRAL,
    PORTS,
    RELATIONSHIP,
    STANDING,
    WANTED,
    WARS,
    group_score,
    holder,
    kept,
    moved,
    nations,
    price,
)
from aigm.pipeline.deaths import dead
from aigm.pipeline.extraction import HOME
from aigm.pipeline.relations import relationship, start
from aigm.ruleset import JSON, StateDelta
from aigm.rulesets.d20_dr.prompts import load_fragment
from aigm.rulesets.d20_dr.world.captains import (
    CAPTAIN,
    at_hand,
    captains,
    captains_name,
    light,
    news_delta,
    person_deltas,
)

CROWN = "crown"
"""The intent's field, and a development's."""
SIGN, COLLECT, HAND_OVER, RETURN = "take_letter", "collect", "hand_over", "give_up_letter"
PRICE, LETTER, EARNED = "price", "letter", "collects"
"""What a nation does about a captain's deed: a price on their head, its letter of marque, or
silver for a head they brought."""
WAR, PEACE = "war", "peace"
LETTER_DAYS = 60
"""How long a letter of marque holds."""
WAR_DAYS = 10
"""The least days a war lasts before the nations make peace."""
WARS_MOST = 2
"""The most wars at a time."""
PRICE_RANGE = (50, 1500)
"""The silver one deed puts on a captain's head."""
NOTICE_DAYS = 4
"""Days between two notices the party comes across, and how long one is at hand."""
COLD = -15
"""How a captain who sails for nobody takes it that the party takes a nation's letter."""
THANKS = 8
"""How far a nation's standing with the party rises for a head."""


def crown_lines() -> dict[str, str]:
    """What the narrator is told, a line each."""
    lines = load_fragment("crowns", 1).splitlines()
    return dict(line.split(": ", 1) for line in lines if line)


def realms(state: GameState) -> dict[str, JSON]:
    return nations({e.id: e.attrs for e in state.entities.values()})


def _port(state: GameState) -> str | None:
    """The nation that holds the place the party is at."""
    entities = {e.id: e.attrs for e in state.entities.values()}
    return holder(entities, state.scene.location)


def _without(nation: JSON, key: str, who: str) -> JSON:
    return {k: v for k, v in kept(nation, key).items() if k != who}


# ---- What the game master decides offstage


def realm_lines(state: GameState) -> str:
    """For the developments: who is at war, whom each nation wants and who sails for it."""
    held, lines = realms(state), []
    for nid, nation in held.items():
        for other, war in kept(nation, WARS).items():
            if nid < other:
                lines.append(f"- {nid} and {other} are at war: {war['why']}")
        for who, row in kept(nation, WANTED).items():
            name, why = ("the heroes", "ships of theirs") if who == HEROES else (who, row["why"])
            if not row.get("taken"):
                ref = price_ref(nid, who)
                lines.append(f"- {ref}: {nid} pays {row['silver']} silver for {name}, for {why}")
        for who, letter in kept(nation, LETTERS).items():
            if letter.get("over"):
                continue
            name = "the heroes hold" if who == HEROES else f"{who} holds"
            lines.append(f"- {name} a letter of marque from {nid} against {letter['against']}")
    return "\n".join(lines)


def price_ref(nation: str, who: str) -> str:
    """The ID by which a captain's reason names a price, which everybody knows of."""
    return f"price:{nation}:{'heroes' if who == HEROES else who}"


def price_refs(held: Mapping[str, JSON]) -> dict[str, str]:
    """Every price a captain can go after, and on whose head it is."""
    return {
        price_ref(nid, who): who
        for nid, nation in held.items()
        for who, row in kept(nation, WANTED).items()
        if not row.get("taken")
    }


def answer(
    held: dict[str, JSON], row: object, deed: JSON, all_: Mapping[str, JSON],
    fates: Mapping[str, tuple[str, str]], day: int,
) -> str | None:  # fmt: skip
    """What a nation does about ``deed``, laid on ``held``; or why it can't."""
    info = row if isinstance(row, dict) else {}
    nid, does, who = info.get("nation"), info.get("does"), deed["who"]
    if nid not in held:
        return f"{nid!r} is no nation"
    nation = held[nid]
    if does == EARNED:
        heads = [o for o in deed["others"] if fates.get(o, ("",))[0] == "dead" and price(nation, o)]
        if len(heads) != 1:
            return f"{nid} pays only for one it wants who dies in this deed"
        all_[who]["silver"] += price(nation, heads[0])
        nation[WANTED] = _without(nation, WANTED, heads[0])
        return None
    if who in fates:
        return f"{who} is dead or gone by then"
    if deed.get("secret"):
        return "a nation can't answer a deed nobody knows of"
    if does == PRICE:
        silver, (least, top) = info.get("silver"), PRICE_RANGE
        if type(silver) is not int or not least <= silver <= top:
            return f"a deed puts {least} to {top} silver on a head"
        old = kept(nation, WANTED).get(who, {})
        new = {"silver": old.get("silver", 0) + silver, "why": deed["what"], "day": day}
        nation[WANTED] = {**kept(nation, WANTED), who: new}
        nation[LETTERS] = _without(nation, LETTERS, who)  # nobody is both
        return None
    if does == LETTER:
        enemy = info.get("against")
        if enemy not in kept(nation, WARS):
            return f"{nid} gives letters only against a nation it is at war with"
        if price(nation, who):
            return f"{nid} wants {who}, and gives them no letter"
        until = {"against": enemy, "until": day + LETTER_DAYS}
        nation[LETTERS] = {**kept(nation, LETTERS), who: until}
        return None
    return f"a nation does {PRICE}, {LETTER} or {EARNED}"


def war_or_peace(
    held: dict[str, JSON], row: object, day: int, strangers: Collection[str]
) -> str | None:
    """A war begun or ended, laid on ``held``; or why it can't be."""
    info = row if isinstance(row, dict) else {}
    pair, does = info.get("nations"), info.get("does")
    why = " ".join(str(info.get("why") or "").split())
    if not isinstance(pair, list) or len(pair) != 2 or pair[0] == pair[1]:
        return "a war or a peace is between two nations"
    if any(not isinstance(n, str) or n not in held for n in pair):
        return "a war or a peace is between listed nations"
    if not 1 <= len(why.split()) <= 25:
        return "a war or a peace needs a why of at most 25 words"
    if told := next((n for n in strangers if n.casefold() in why.casefold()), None):
        return f"everybody hears why, so it must not name {told}"
    a, b = pair
    war = kept(held[a], WARS).get(b)
    if does == WAR:
        if war is not None:
            return f"{a} and {b} are at war already"
        if sum(len(kept(n, WARS)) for n in held.values()) >= 2 * WARS_MOST:
            return "there are wars enough"
        for one, other in ((a, b), (b, a)):
            fresh = {other: {"since": day, "why": why}}
            held[one][WARS] = {**kept(held[one], WARS), **fresh}
        return None
    if does != PEACE:
        return f"nations make {WAR} or {PEACE}"
    if war is None:
        return f"{a} and {b} are not at war"
    if day - war["since"] < WAR_DAYS:
        return f"a war lasts {WAR_DAYS} days at least"
    for one, other in ((a, b), (b, a)):
        held[one][WARS] = _without(held[one], WARS, other)
    return None


def realm_deltas(
    state: GameState, held: Mapping[str, JSON], gone: Collection[str], day: int,
    lines: Mapping[str, str],
) -> list[StateDelta]:  # fmt: skip
    """The nations as the developments left them, without prices on the heads of the ``gone``;
    and wars begun and ended are news in every port."""
    out: list[StateDelta] = []
    before = realms(state)

    def lay(delta: StateDelta) -> None:
        nonlocal state
        state = apply_delta(state, delta)
        out.append(delta)

    for nid, nation in held.items():
        for key in (WANTED, LETTERS, WARS):
            rows = {who: row for who, row in kept(nation, key).items() if who not in gone}
            if rows != kept(before[nid], key):
                lay(StateDelta("set", nid, key, rows))
        was, now = kept(before[nid], WARS), kept(nation, WARS)
        for other in sorted({*was} ^ {*now}):
            if nid < other:
                text = Template(lines[WAR if other in now else PEACE]).safe_substitute(
                    a=captains_name(state, nid),
                    b=captains_name(state, other),
                    why=now.get(other, {}).get("why", ""),
                )
                lay(news_delta(state, day, text, []))
    return out


# ---- What code keeps in order


def crown_upkeep(state: GameState, day: int) -> list[StateDelta]:
    """Letters end with their day or their war, and with whoever held them. A wanted captain who
    died where the party was is theirs to claim. The party's own letter waits, ended, until
    somebody tells them, or for as long as silver is owed."""
    out = []
    for nid, nation in realms(state).items():
        wars, letters = kept(nation, WARS), {}
        for who, letter in kept(nation, LETTERS).items():
            over = letter["until"] <= day or letter["against"] not in wars
            if who == HEROES:
                letters[who] = {**letter, "over": True} if over else letter
            elif not over and _about(state, who):
                letters[who] = letter
        if letters != kept(nation, LETTERS):
            out.append(StateDelta("set", nid, LETTERS, letters))
        wanted = {
            who: {**row, "taken": True} if dead(state, who) else row
            for who, row in kept(nation, WANTED).items()
            if who == HEROES or dead(state, who) or _about(state, who)
        }
        if wanted != kept(nation, WANTED):
            out.append(StateDelta("set", nid, WANTED, wanted))
    return out


def _about(state: GameState, who: str) -> bool:
    return who in captains(state) or who in light(state)


# ---- What the party does in a nation's port


def _enemies(state: GameState, nid: str, ship: bool) -> list[str]:
    """Against whom the nation would give the party its letter."""
    held = realms(state)
    nation = held[nid]
    taken = any(HEROES in kept(n, LETTERS) for n in held.values())
    if not ship or taken or price(nation) or group_score(nation) < NEUTRAL:
        return []
    return [n for n in kept(nation, WARS) if n in held]


def _heads(state: GameState, nid: str, helpless: Collection[str]) -> tuple[list[str], list[str]]:
    """The wanted the party can be paid for: the dead, and the helpless who are here."""
    rows = kept(realms(state)[nid], WANTED)
    fallen = [who for who, row in rows.items() if row.get("taken")]
    alive = captains(state)
    return fallen, [w for w in rows if w in alive and w in helpless and w in state.scene.present]


def _holds(nation: JSON) -> bool:
    letter = kept(nation, LETTERS).get(HEROES)
    return letter is not None and not letter.get("over")


def _owed(nation: JSON) -> int:
    return int(kept(nation, LETTERS).get(HEROES, {}).get("owed", 0))


def crown_schema(state: GameState, ship: bool, helpless: Collection[str]) -> JSON:
    """The intent's ``crown`` field where the nation that holds this port has business with the
    party, else nothing."""
    nid = _port(state)
    if nid is None or state.fight:
        return {}
    enemies = _enemies(state, nid, ship)
    fallen, here = _heads(state, nid, helpless)
    nation = realms(state)[nid]
    does = [SIGN] * bool(enemies) + [COLLECT] * bool(fallen or _owed(nation))
    does += [HAND_OVER] * bool(here) + [RETURN] * _holds(nation)
    if not does:
        return {}
    fields: JSON = {"does": {"enum": does}}
    if enemies:
        fields["against"] = {"enum": enemies, "description": f"For {SIGN}: the enemy."}
    if here:
        fields["who"] = {"enum": here, "description": f"For {HAND_OVER}: the captain."}
    about = "Only when the player does this with the officials of this port this turn."
    return {
        CROWN: {
            "type": "object", "required": ["does"], "properties": fields, "description": about
        }
    }  # fmt: skip


def crown_deltas(
    data: object, state: GameState, actor: str, pcs: Collection[str], units: Mapping[str, int],
    day: int, ship: bool, helpless: Collection[str], lines: Mapping[str, str],
) -> tuple[list[StateDelta], str]:  # fmt: skip
    """What the player settles with a nation's officials this turn, with the brief's line."""
    row = data.get(CROWN) if isinstance(data, dict) else None
    fields = crown_schema(state, ship, helpless).get(CROWN, {}).get("properties")
    if not isinstance(row, dict) or not fields or row.get("does") not in fields["does"]["enum"]:
        return [], ""
    nid, does = str(_port(state)), row["does"]
    nation, letters = realms(state)[nid], kept(realms(state)[nid], LETTERS)
    words: dict[str, object] = {"nation": captains_name(state, nid)}
    out: list[StateDelta] = []
    if does == SIGN:
        enemy = row.get("against", next(iter(fields["against"]["enum"])))
        if enemy not in fields["against"]["enum"]:
            return [], ""
        letter = {"against": enemy, "until": day + LETTER_DAYS, "owed": 0}
        out.append(StateDelta("set", nid, LETTERS, {**letters, HEROES: letter}))
        words |= {"enemy": captains_name(state, enemy), "days": LETTER_DAYS}
        out += _cold(state, nid, nation)
    elif does == RETURN:
        out.append(StateDelta("set", nid, LETTERS, _without(nation, LETTERS, HEROES)))
    else:
        fallen, _ = _heads(state, nid, helpless)
        heads, silver = fallen, _owed(nation)
        if does == HAND_OVER:
            heads, silver = [row.get("who", fields["who"]["enum"][0])], 0
            if heads[0] not in fields["who"]["enum"]:
                return [], ""
            captain = {**state.entities[heads[0]].attrs[CAPTAIN], "gone": f"handed to {nid}"}
            out += [
                StateDelta("set", heads[0], CAPTAIN, captain),
                StateDelta("remove", SCENE_TARGET, "present", heads[0]),
            ]
        elif HEROES in letters:
            letter = {**letters[HEROES], "owed": 0}
            out.append(StateDelta("set", nid, LETTERS, {**letters, HEROES: letter}))
        silver += sum(price(nation, h) for h in heads)
        if "silver" not in units:
            return [], ""
        payee = actor if actor in pcs else next(iter(pcs))
        held = purse(state.entities[payee].attrs, units)
        held["silver"] = held.get("silver", 0) + silver
        out.append(StateDelta("set", payee, COINS, held))
        if heads:
            rows = {k: v for k, v in kept(nation, WANTED).items() if k not in heads}
            out.append(StateDelta("set", nid, WANTED, rows))
            out.append(StateDelta("set", nid, STANDING, moved(nation, THANKS * len(heads))))
        words |= {"silver": silver, "who": ", ".join(captains_name(state, h) for h in heads)}
    return out, "\n" + Template(lines[does]).safe_substitute(words)


def _cold(state: GameState, nid: str, nation: JSON) -> list[StateDelta]:
    """Captains who know the party and don't sail for the nation think less of its privateers."""
    out = []
    for eid in captains(state):
        person = state.entities[eid].attrs
        ours = eid in kept(nation, LETTERS) or person.get(HOME) in nation[PORTS]
        if ours or not person.get("knows_player"):
            continue
        rel = relationship(state, eid) or start("curious") or {}
        out.append(StateDelta("set", eid, RELATIONSHIP, moved({"r": rel}, COLD, "r")))
    return out


# ---- What the narrator is told


def crown_brief(
    state: GameState, day: int, here: Collection[str], ship: bool, helpless: Collection[str],
    lines: Mapping[str, str],
) -> tuple[str, list[StateDelta]]:  # fmt: skip
    """The party's own papers, what the officials of this port would settle with them, and one
    notice of a wanted captain, who can be looked for from then on."""
    if state.fight:
        return "", []
    text, out, port = "", [], _port(state)

    def tell(line: str, **words: object) -> None:
        nonlocal text
        text += "\n" + Template(lines[line]).safe_substitute(words)

    for nid, nation in realms(state).items():
        letter = kept(nation, LETTERS).get(HEROES)
        if letter is None or not letter.get("over"):
            continue
        name, enemy = captains_name(state, nid), captains_name(state, letter["against"])
        if not letter.get("told"):
            tell("ended", nation=name, enemy=enemy)
        left = _without(nation, LETTERS, HEROES)
        if letter["owed"]:
            left[HEROES] = {**letter, "told": True}
        if left != kept(nation, LETTERS):
            out.append(StateDelta("set", nid, LETTERS, left))
    if port is None:
        return text, out
    nation, name = realms(state)[port], captains_name(state, port)
    if silver := price(nation):
        tell("wanted_here", nation=name, silver=silver)
    if enemies := _enemies(state, port, ship):
        against = " or ".join(captains_name(state, n) for n in enemies)
        tell("offers", nation=name, enemy=against, days=LETTER_DAYS)
    fallen, helpless_here = _heads(state, port, helpless)
    owed = _owed(nation) + sum(price(nation, who) for who in fallen)
    if owed:
        tell("owes", nation=name, silver=owed)
    for who in helpless_here:
        tell("would_pay", nation=name, silver=price(nation, who), who=captains_name(state, who))
    found = _notice(state, nation, day, here)
    if found is not None:
        who, row = found
        known = captains(state).get(who) or light(state)[who]
        home = state.entities[who].attrs.get(HOME) if who in state.entities else known[HOME]
        called = captains_name(state, who) if who in state.entities else known["name"]
        tell("notice", nation=name, who=called, id=who, silver=row["silver"], why=row["why"],
             home=captains_name(state, str(home)))  # fmt: skip
        if "shown" not in row:
            rows = {**kept(nation, WANTED), who: {**row, "shown": day, "shown_turn": state.turn}}
            out.append(StateDelta("set", port, WANTED, rows))
        if who not in state.entities:
            out += person_deltas(state, who)
    return text, out


def _notice(
    state: GameState, nation: JSON, day: int, here: Collection[str]
) -> tuple[str, JSON] | None:
    """The notice at hand here, else the next: the highest price nobody has shown them yet."""
    rows: Sequence[tuple[str, JSON]] = [
        (who, row)
        for who, row in kept(nation, WANTED).items()
        if who not in here and _about(state, who)
    ]
    for who, row in rows:
        if at_hand(state, row, day, NOTICE_DAYS):
            return who, row
    fresh = [found for found in rows if "shown" not in found[1]]
    return max(fresh, key=lambda found: found[1]["silver"], default=None)
