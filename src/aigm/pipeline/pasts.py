"""Where a thing came from: who gave it to a hero, or who it was taken from (issue #1210).

Code sees a single thing go from one hand to another, whatever moved it: the story, a button
or a trade. Its past goes along with it, through a drop, a chest or a friend's pack, and is
gone when the thing is. A thing that was paid for has no story, and neither have coins.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Mapping, Sequence

from aigm.coins import purse, worth
from aigm.core import Entity, GameState
from aigm.core.names import entity_name, entity_title
from aigm.goods import carried
from aigm.pipeline.deaths import dead
from aigm.pipeline.returns import ago
from aigm.ruleset import JSON, ClockUnit, Coins, Loot, Ruleset, StateDelta, WornItems

PASTS = "item_pasts"
"""On whoever or whatever holds things with a past: each one's name in lower case, and its
rows, the oldest first: ``{"from", "to", "taken", "what", "place", "at", "turn"}``."""
SHOWN = 6
"""The most things with a past the narrator gets."""


def pasts(attrs: JSON) -> dict[str, list[JSON]]:
    kept = attrs.get(PASTS)
    return dict(kept) if isinstance(kept, dict) else {}


def _held(ruleset: Ruleset, state: GameState, eid: str, plain: JSON) -> Counter[str]:
    """What somebody carries, wears and holds, or what lies at a place."""
    attrs = state.entities[eid].attrs
    held = Counter({name.lower(): count for name, count in carried(attrs).items()})
    if state.entities[eid].kind == "character":
        worn = set(ruleset.worn_gear(eid, plain)) if isinstance(ruleset, Loot) else set()
        if isinstance(ruleset, WornItems):
            worn |= set(ruleset.worn_items(attrs))
        held.update(name.lower() for name in worn)
    return held


def _told(report: object, refused: Sequence[object]) -> dict[tuple[str, str], tuple[str, bool]]:
    """Who each thing came from and whether it was taken, by who got it and its name, from the
    extractor's item rows that code didn't refuse."""
    rows = report.get("items") if isinstance(report, dict) else None
    told = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or any(row is no for no in refused):
            continue
        source, target = row.get("from"), row.get("id")
        if row.get("change") in ("given", "lent", "returned"):
            source, target = row.get("id"), row.get("to")
        if all(isinstance(v, str) for v in (source, target, row.get("item"))):
            told[target, " ".join(row["item"].split()).lower()] = (
                source,
                row["change"] == "taken",
            )
    return told


def past_deltas(
    ruleset: Ruleset,
    before: GameState,
    state: GameState,
    pcs: Collection[str],
    report: object = None,
    refused: Sequence[object] = (),
    happened: str | None = None,
) -> list[StateDelta]:
    """The pasts of the things that changed hands between ``before`` and ``state``. ``report``
    is what the extractor answered, ``refused`` its item rows that code didn't apply, and
    ``happened`` the turn's own line, if it was told."""
    moved = [
        eid
        for eid, entity in state.entities.items()
        if (old := before.entities.get(eid)) is None or old.attrs != entity.attrs
    ]
    if not moved:
        return []
    raw, now = before.to_json(), state.to_json()
    had = {
        eid: _held(ruleset, before, eid, raw) if eid in before.entities else Counter[str]()
        for eid in moved
    }
    has = {eid: _held(ruleset, state, eid, now) for eid in moved}
    told = _told(report, refused)

    def person(eid: object) -> Entity | None:
        entity = state.entities.get(eid) if isinstance(eid, str) else None
        named = entity is not None and entity.kind == "character" and entity_name(entity.attrs)
        return entity if named else None

    def paid(eid: str) -> bool:
        units = ruleset.coin_units() if isinstance(ruleset, Coins) else {}
        if eid not in before.entities:
            return False
        purses = [purse(s.entities[eid].attrs, units) for s in (before, state)]
        return worth(purses[0], units) > worth(purses[1], units)

    def beaten(eid: str) -> bool:
        if isinstance(ruleset, Loot):
            return ruleset.loot_refusal(eid, now) is None
        return dead(state, eid)

    def old_pasts(eid: str | None) -> dict[str, list[JSON]]:
        return pasts(before.entities[eid].attrs) if eid in before.entities else {}

    def lost(eid: str, name: str) -> bool:
        return eid in moved and had[eid][name] > has[eid][name]

    def only_source(name: str) -> str | None:
        """Who or what it came from when nobody told: the only one who has less of it now, if
        that accounts for every gain."""
        less = {eid: had[eid][name] - has[eid][name] for eid in moved}
        losers = [eid for eid, n in less.items() if n > 0]
        return losers[0] if len(losers) == 1 and sum(less.values()) >= 0 else None

    deltas = []
    for eid in moved:
        old = old_pasts(eid)
        kept = {name: rows for name, rows in old.items() if has[eid][name] > 0}
        for name in (has[eid] - had[eid]).keys():
            if name in kept or has[eid][name] > 1:
                continue  # one more of what they had
            # The hands it went through this turn, the first one first.
            hands = [(told.get((eid, name)) or (only_source(name), None), eid)]
            while (more := told.get((hands[0][0][0], name))) and len(hands) < len(told):
                hands.insert(0, (more, hands[0][0][0]))
            first = hands[0][0][0]
            rows = old_pasts(first).get(name, []) if first and lost(first, name) else []
            for (source, taken), to in hands:
                giver = person(source)
                if not giver or not person(to) or (giver.id in pcs) == (to in pcs):
                    continue
                taken = beaten(giver.id) if taken is None else taken
                if taken or not (paid(to) or paid(giver.id)):
                    row: JSON = {"from": giver.id, "to": to, "at": state.clock}
                    row |= {"turn": state.turn} | ({"taken": True} if taken else {})
                    row |= {"what": happened} if happened else {}
                    if state.scene.location in state.entities:
                        row["place"] = state.scene.location
                    rows = [*rows, row]
            if rows:
                kept[name] = rows
        if kept != old:
            deltas.append(StateDelta("set", eid, PASTS, kept))
    return deltas


def pasts_brief(state: GameState, pcs: Sequence[str], units: Sequence[ClockUnit]) -> str:
    """What the heroes carry with a past, and what people here have from them: at most
    :data:`SHOWN`, first those of somebody who is here, then the newest."""
    here = {*state.scene.present} - {*pcs}
    found: list[tuple[bool, int, str]] = []
    for eid in dict.fromkeys([*pcs, *state.scene.present]):
        entity = state.entities.get(eid)
        for name, rows in pasts(entity.attrs).items() if entity is not None else ():
            last = rows[-1]
            near = last["from"] in here or last["to"] in here
            told = "; before that ".join(_line(state, row, units) for row in rows[:-3:-1])
            line = f"- {entity_title(entity.attrs)} has {name}, {told}"
            found.append((near, last["at"], line))
    if not found:
        return ""
    lines = [line for _, _, line in sorted(found, key=lambda f: f[:2], reverse=True)[:SHOWN]]
    return "\nWhere things came from (bring it up only when it matters to somebody):\n" + (
        "\n".join(lines)
    )


def _line(state: GameState, row: Mapping[str, object], units: Sequence[ClockUnit]) -> str:
    def title(eid: object) -> str:
        entity = state.entities.get(eid) if isinstance(eid, str) else None
        return (entity_title(entity.attrs) if entity is not None else None) or "somebody"

    line = f"{'taken' if row.get('taken') else 'got'} from {title(row['from'])}"
    if row["from"] in state.entities and dead(state, str(row["from"])):
        line += " (dead now)"
    if row.get("place"):
        line += f" at {title(row['place'])}"
    if units:
        line += f", {ago((state.clock - int(str(row['at']))) // units[-1].size)}"
    return line + (f': "{row["what"]}"' if row.get("what") else "")
