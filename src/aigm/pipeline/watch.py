"""The watch helps someone attacked where the law keeps order (D-279, #998).

Code decides whether they come and when; the ruleset plays their blows as those of anyone
who fights on the party's side (:data:`~aigm.ruleset.ALLY`). They leave when the fight ends.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from string import Template

from aigm.core import CAMPAIGN_TARGET, GameState
from aigm.core.acts import HURT
from aigm.core.delta import SCENE_TARGET
from aigm.dice import BACKGROUND, Dice
from aigm.pipeline.law import LAW, fight_round, helped, keeper, wanted
from aigm.ruleset import (
    ALLY,
    FOE_PURPOSE,
    JSON,
    START_FOE,
    FightHelp,
    Resolution,
    Ruleset,
    StateDelta,
)

WATCH = "watch"
"""The campaign record's key while a fight runs: who ``struck`` first, and the last ``round``
the watch was rolled for."""
COMES = 3
"""They come on this or less on a d6, rolled after the first round and after the second."""
LAST_ROUND = 2
_LAWFUL = re.compile(
    r"\b(watch(m[ae]n)?|guards?|soldiers?|marines?|militia|constables?|garrison|patrol)\b", re.I
)


def struck_first(before: GameState, foes: Iterable[str], results: Sequence[Resolution]) -> bool:
    """Whether the party began it: someone on its side struck, at nobody who was there as an
    enemy already."""
    struck = any("attack" in r.details or r.details.get(HURT) for r in results)
    enemies = any(
        START_FOE in e.attrs or e.attrs.get(FOE_PURPOSE)
        for f in foes
        if (e := before.entities.get(f)) is not None
    )
    return struck and not enemies


def _lawful(state: GameState, eid: str, law: str) -> bool:
    """A foe who is the law here: one of them, or called what the law is called."""
    entity = state.entities.get(eid)
    words = " ".join(
        str(entity.attrs.get(k) or "") for k in ("name", "label", "role") if entity is not None
    ).lower()
    return bool(_LAWFUL.search(words)) or any(w in words for w in re.findall(r"\w{5,}", law))


def _record(state: GameState, value: JSON | None) -> StateDelta:
    kept = {k: v for k, v in (state.campaign or {}).items() if k != WATCH}
    return StateDelta("set", CAMPAIGN_TARGET, "", kept | ({WATCH: value} if value else {}))


def watch_leaves(state: GameState) -> list[StateDelta]:
    """The watch going back to their duties once no fight runs."""
    deltas = [_record(state, None)] if (state.campaign or {}).get(WATCH) else []
    for eid in helped(state):
        deltas.append(StateDelta("set", eid, ALLY, False))
        if eid in state.scene.present:
            deltas.append(StateDelta("remove", SCENE_TARGET, "present", eid))
    return deltas


def watch_deltas(
    before: GameState,
    state: GameState,
    foes: Sequence[str],
    results: Sequence[Resolution],
    ruleset: Ruleset,
    dice: Dice,
    come: str,
    leave: str,
) -> tuple[list[StateDelta], str]:
    """The watch coming to a fight or leaving one that is over, and what the narrator is
    told of it."""
    if not isinstance(ruleset, FightHelp):
        return [], ""
    kept = (state.campaign or {}).get(WATCH)
    kept = kept if isinstance(kept, dict) else None
    here = helped(state)
    if not state.fight:
        return watch_leaves(state), "\n" + leave if here else ""
    # Everyone in the fight, named this turn or not.
    foes = [*dict.fromkeys([*foes, *(state.fight.get("foes") or ())])]
    if kept is None:
        if before.fight:  # begun before the game kept this
            return [], ""
        kept = {"struck": struck_first(before, foes, results), "round": 0}
        began = [_record(state, kept)]
    else:
        began = []
    at, done = keeper(state, state.scene.location), fight_round(state) - 1
    if at is None or here or kept["struck"] or not kept["round"] < done <= LAST_ROUND:
        return began, ""
    law = str(state.entities[at].attrs[LAW])
    if wanted(state, at) or any(_lawful(state, f, law.lower()) for f in foes):
        return began, ""
    deltas = [_record(state, {**kept, "round": done})]
    (rolled,) = dice.roll(1, 6, label=f"{BACKGROUND}the watch comes")
    if rolled > COMES:
        return deltas, ""
    eid = f"watch_of_{at}"
    if eid not in state.entities:
        attrs = {"name": "The watch", "role": "the watch", "description": f"They serve {law}."}
        deltas.append(StateDelta("create", eid, "", {"kind": "character", **attrs}))
    deltas.append(StateDelta("set", eid, ALLY, True))
    deltas.append(StateDelta("add", SCENE_TARGET, "present", eid))
    return deltas, "\n" + Template(come).safe_substitute(law=law)
