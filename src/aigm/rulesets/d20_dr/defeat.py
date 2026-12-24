"""What foes do once every hero is down but alive (D-278, #997). Code picks it, with seeded
dice, from what the foes came for and what they are; the narrator tells it."""

from __future__ import annotations

import re
from collections.abc import Sequence

from aigm import goods
from aigm.core.delta import SCENE_TARGET
from aigm.dice import BACKGROUND, Dice
from aigm.ruleset import ALLY, FIGHTS_AS, FOE_PURPOSE, JSON, START_FOE, StateDelta
from aigm.rulesets.d20_dr import features, prizes, sheet
from aigm.rulesets.d20_dr.ground import Ground
from aigm.rulesets.d20_dr.pack import RulesPack
from aigm.rulesets.d20_dr.sheet import Changes

CAPTIVE = "captive"
"""On a hero: who holds them (``by``) and where (``at``)."""
ROBBED, PRISONER, RANSOMED, LEFT = "robbed", "taken prisoner", "ransomed", "left for dead"
WEIGHTS = {ROBBED: 3, PRISONER: 1, RANSOMED: 1, LEFT: 1}
WANTED = 6
"""What the foes' purpose adds to an outcome it names."""
RANSOM = 20
"""Silver for each of the 1d6 days the foes keep them."""

MENDED = "_mended"
"""The last day at whose dawn someone hurt was looked at (D-343)."""

_AIMS = {
    ROBBED: r"rob|steal|loot|plunder|toll|coins?|silver|gold|money|treasure|cargo|purses?|maps?",
    PRISONER: r"captur\w*|prisoners?|captives?|arrest|kidnap|seize|enslave|alive|bring \w+ back",
    RANSOMED: r"ransom|hostages?",
    LEFT: r"kill|murder|slay|revenge|avenge|vengeance|dead|death|drive \w+ (off|out|away)",
}
_DEAD = re.compile(
    r"\b(undead|skeletons?|skeletal|zombies?|ghosts?|ghouls?|wraiths?|spect(er|re)s?|revenants?"
    r"|corpses?|mumm(y|ies)|drowned)\b",
    re.IGNORECASE,
)


def _takes_prisoners(char: JSON) -> bool:
    """People do; beasts and the dead don't. A foe the pack doesn't know goes by its words."""
    return char.get("creature", "humanoid") == "humanoid" and not undead(char)


def undead(char: JSON) -> bool:
    """Whether it was dead before the fight, as far as its words tell."""
    keys = ("name", "label", "role", "foe_kind", FIGHTS_AS, START_FOE)
    words = " ".join(str(char.get(k) or "") for k in keys)
    return _DEAD.search(words) is not None


def lost(changes: Changes, state: JSON, here: Sequence[str], pack: RulesPack) -> bool:
    """Every hero is down, one at least alive, and no companion fights on."""
    if any(sheet.awake(changes[pc], changes.clock) for pc in here):
        return False
    friends = (
        changes[eid]
        for eid in (state.get("scene") or {}).get("present") or ()
        if eid in changes
        and (changes[eid].get("companion") is True or changes[eid].get(ALLY) is True)
    )
    if any(sheet.hp(f) is not None and sheet.can_fight(f, changes.clock) for f in friends):
        return False
    return any(not sheet.is_dead(changes[pc]) for pc in here)


def _pick(changes: Changes, foes: Sequence[str], dice: Dice) -> tuple[str, str]:
    """The foe who decides, a leader first, and what they do."""
    people = [f for f in foes if _takes_prisoners(changes[f])]
    if not people:
        return foes[0], LEFT
    boss = next((f for f in people if changes[f].get("leader") is True), people[0])
    purpose = " ".join(str(changes[f].get(FOE_PURPOSE) or "") for f in people)
    weights = {
        what: weight + WANTED * bool(re.search(rf"\b({_AIMS[what]})\b", purpose, re.IGNORECASE))
        for what, weight in WEIGHTS.items()
    }
    label = f"{BACKGROUND}what {changes.name(boss)} does with the beaten"
    (rolled,) = dice.roll(1, sum(weights.values()), label=label)
    row = [what for what, weight in weights.items() for _ in range(weight)]
    return boss, row[rolled - 1]


def _take(changes: Changes, pc: str, foe: str, *, silver: int, pack: bool) -> str:
    """Move up to ``silver`` and, with ``pack``, what ``pc`` carries but doesn't wear or hold
    to ``foe``. Returns what went, in words."""
    taken = min(silver, (changes[pc].get("coins") or {}).get("silver", 0))
    if taken:
        for eid, change in ((pc, -taken), (foe, taken)):
            held = (changes[eid].get("coins") or {}).get("silver", 0)
            changes.set(eid, "coins", {"silver": held + change})
    carried = goods.carried(changes[pc]) if pack else {}
    if carried:  # with its wear and the name the story gave it
        ours, theirs = goods.goods(changes[pc]), goods.goods(changes[foe])
        for item, count in carried.items():
            goods.hand_over(ours, theirs, item, count)
        for eid, now in ((pc, ours), (foe, theirs)):
            for field, value in goods.changed(changes[eid], now).items():
                changes.set(eid, field, value)
    things = [f"{taken} silver"] * bool(taken) + [
        k if n == 1 else f"{n} {k}" for k, n in carried.items()
    ]
    return ", ".join(things) or "nothing"


def settle(
    changes: Changes,
    state: JSON,
    actor: str,
    pack: RulesPack,
    here: Sequence[str],
    foes: Sequence[str],
    dice: Dice,
    ground: Ground | None = None,
) -> str:
    """What the standing ``foes`` do with the heroes ``here``. Ends with one of them awake."""
    boss, what = _pick(changes, foes, dice)
    name = changes.name(boss)
    alive = [pc for pc in here if not sheet.is_dead(changes[pc])]
    lines = [f"Nobody on the party's side can fight on. {_TOLD[what].format(name=name)}"]
    if what == RANSOMED:
        (days,) = dice.roll(1, 6, label=f"{BACKGROUND}days held for ransom")
        price = due = days * RANSOM
        for pc in alive:
            before = (changes[pc].get("coins") or {}).get("silver", 0)
            _take(changes, pc, boss, silver=due, pack=False)
            due -= min(due, before)
        lines.append(f"They are held for {days} days and {price} silver is asked.")
        if due:
            lines.append(f"They are {due} silver short, so their packs are kept.")
            for pc in alive:
                lines.append(
                    f"{changes.name(pc)} loses {_take(changes, pc, boss, silver=0, pack=True)}."
                )
        changes.tick(days * sheet.DAY)
    elif what != LEFT:
        for pc in alive:
            purse = (changes[pc].get("coins") or {}).get("silver", 0)
            gone = _take(changes, pc, boss, silver=purse, pack=True)
            lines.append(f"{changes.name(pc)} loses {gone}.")
    if what in (PRISONER, RANSOMED):  # worth nothing dead
        for pc in alive:
            if changes[pc].get("bleeding"):
                changes.set(pc, "bleeding", None)
    if what == PRISONER:
        over = ground and prizes.end_aboard(changes, state, actor, pack, ground)
        at = over or (state.get("scene") or {}).get("location")
        for pc in alive:
            changes.set(pc, CAPTIVE, {"by": boss, "at": at})
    else:
        for foe in foes:
            changes.deltas.append(StateDelta("remove", SCENE_TARGET, "present", foe))
        prizes.adrift(changes, state, actor, pack)
    wakes = min(changes[pc].get("out_until") or 0 for pc in alive)
    changes.tick(wakes - changes.clock)
    up = [changes.name(pc) for pc in alive if sheet.awake(changes[pc], changes.clock)]
    lines.append(f"{' and '.join(up)} {'wakes' if len(up) == 1 else 'wake'} first.")
    changes.notes.extend(lines)
    return what


_TOLD = {
    ROBBED: "{name} and the others rob them of all but what they wear and hold, and leave.",
    PRISONER: "{name} takes them prisoner, stays with them and keeps what was in their packs.",
    RANSOMED: "{name} holds them for ransom, then lets them go and is gone.",
    LEFT: "{name} leaves them for dead.",
}


def freed(changes: Changes, state: JSON, heroes: Sequence[str]) -> None:
    """A hero is a captive no more once who holds them is down or has been left behind."""
    scene = state.get("scene") or {}
    for pc in heroes:
        held = changes[pc].get(CAPTIVE) if pc in changes else None
        if not isinstance(held, dict):
            continue
        by = held.get("by")
        guard = changes[by] if by in changes else {"dead": True}
        beaten = not sheet.can_fight(guard, changes.clock) or guard.get("surrendered") is True
        away = scene.get("location") != held.get("at") and by not in (scene.get("present") or ())
        if beaten or guard.get("fled") is True or away:
            changes.set(pc, CAPTIVE, None)
            changes.notes.append(f"{changes.name(pc)} is nobody's prisoner any more.")


def mend(
    changes: Changes, pack: RulesPack, heroes: Sequence[str], present: Sequence[str], dice: Dice
) -> None:
    """At each dawn, whoever is hurt but no hero regains HP as a long rest gives it, so the
    beaten who were not killed get up again (D-343). The undead don't."""
    today = changes.clock // sheet.DAY
    gone = {d.target for d in changes.deltas if d.op == "remove" and not d.path}
    for eid in changes.ids():
        char = changes[eid]
        if char.get("kind") != "character" or eid in gone or eid in heroes:
            continue
        now, most, last = sheet.hp(char), sheet.max_hp(char), char.get(MENDED)
        hurt = now is not None and most is not None and now < most
        if not hurt or sheet.is_dead(char) or undead(char) or char.get("bleeding"):
            if last is not None:
                changes.set(eid, MENDED, None)
            continue
        if last != today:
            changes.set(eid, MENDED, today)
        if type(last) is not int or features.no_rest_heal(pack.features, char):
            continue
        label = f"{BACKGROUND}{changes.name(eid)} heals"
        for _ in range(today - last):
            if sheet.hp(changes[eid]) == most:
                break
            sheet.heal(changes, eid, sheet.roll(dice, pack.rest.long_heal, label))
        if not now and sheet.hp(changes[eid]) and eid in present:
            changes.notes.append(f"{changes.name(eid)} is back on their feet.")
