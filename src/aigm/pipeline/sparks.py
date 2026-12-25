"""Sparks for new people, rumors, jobs and quests where the pack wrote none (D-225).

In a place the pack gives no rumors for, such as a port beyond the book's adventure, the AI
makes up the people the party meets, the rumors it hears, the jobs it is offered and the
quests at sea. An AI left alone keeps picking the same few ideas, so code hands it a seed
from the live world, picked with seeded dice (golden rule 3): a kind of quest to lean
towards, ashore or at sea, a real place on the map, someone the party has met, something
that happened lately, and the last few quests made, to steer away from repeats. The pack
may name tables the AI reads as examples of the setting's range and tone; code samples a
few rows each time and never rolls a result from them. The AI may use or ignore any piece.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from string import Template

from aigm.core import GameState, entity_title
from aigm.core.worldmap import Atlas
from aigm.dice import BACKGROUND, Dice
from aigm.pipeline.charts import LEAD, NEAR_NAME, VAGUE
from aigm.pipeline.extraction import retired
from aigm.pipeline.prepared import Rumor
from aigm.pipeline.tables import Table

KINDS = (
    "find someone or something",
    "fetch and bring back",
    "rescue a captive",
    "escort a ship or a person",
    "hunt a ship or a beast",
    "dive to a wreck",
    "smuggle a cargo",
    "deliver a message or a parcel",
    "spy on a rival",
    "steal something",
    "guard a place until a deadline",
    "settle a feud",
)
"""Shapes of a quest; code picks one to lean towards, so the mix stays even."""
WHERE = ("at sea", "ashore", "on another island")
EXAMPLE_ROWS = 8
"""Rows sampled from the pack's example tables each time, to keep the brief short."""
RECENT = 3
"""How many of the last quests made are listed, to avoid repeats."""


def _region(state: GameState, place_id: str | None) -> str | None:
    """The nearest region a place lies in: the island or stretch of sea around it."""
    return next((p.id for p in state.place_chain(place_id) if p.scale == "region"), None)


def pack_covers(state: GameState, rumors: Sequence[Rumor]) -> bool:
    """Whether the pack wrote rumors for the region the party is in."""
    here = _region(state, state.scene.location)
    return here is not None and any(_region(state, r.site) == here for r in rumors)


def _pick(items: Sequence[str], dice: Dice, label: str) -> str | None:
    if not items:
        return None
    (n,) = dice.roll(1, len(items), label=BACKGROUND + label)
    return items[n - 1]


def _recent_quests(state: GameState) -> list[str]:
    """The last few quests made in play: sites told of and jobs offered, newest last."""
    out = []
    for e in state.entities.values():
        if e.kind == "place" and e.attrs.get(LEAD):
            near = e.attrs.get(NEAR_NAME) if e.attrs[LEAD] == VAGUE else None
            kind = e.attrs.get("type") or "place"
            out.append(
                f"a {kind} ({entity_title(e.attrs) or e.id}{f', near {near}' if near else ''})"
            )
        elif e.kind == "job" and isinstance(goal := e.attrs.get("goal"), str):
            out.append(f"a job: {goal}")
    return out[-RECENT:]


def spark_brief(
    state: GameState,
    rumors: Sequence[Rumor],
    atlas: Atlas | None,
    tables: Mapping[str, Table],
    examples: Sequence[str],
    lately: Sequence[str],
    pcs: Sequence[str],
    dice: Dice,
    guide: str,
    examples_guide: str,
) -> str:
    """The narrator's spark lines after ``guide``, when someone present could tell a rumor
    or offer work in a place the pack wrote no rumors for; otherwise nothing."""
    tellers = [
        eid
        for eid in state.scene.present
        if eid not in pcs and (e := state.entities.get(eid)) is not None and e.kind == "character"
    ]
    if state.fight or not tellers or pack_covers(state, rumors):
        return ""
    chain = {p.id for p in state.place_chain(state.scene.location)}
    places = sorted(
        {f.name for world in (atlas.maps.values() if atlas else ()) for f in world.features}
        | {
            entity_title(e.attrs) or e.id
            for e in state.entities.values()
            if e.kind == "place" and e.id not in chain and e.scale in ("location", "area")
        }
    )
    met = sorted(
        entity_title(e.attrs) or e.id
        for e in state.entities.values()
        if e.kind == "character"
        and e.id not in pcs
        and e.id not in state.scene.present
        and e.attrs.get("knows_player")
        and not e.attrs.get("dead")
        and not retired(e.attrs)
    )
    lines = [
        f"- Lean towards: {_pick(KINDS, dice, 'spark kind')}, {_pick(WHERE, dice, 'spark where')}."
    ]
    for label, items in (
        ("A place on the map", places),
        ("Someone the party has met", met),
        ("Lately", list(lately)),
    ):
        if (item := _pick(items, dice, f"spark {label.lower()}")) is not None:
            lines.append(f"- {label}: {item}.")
    if recent := _recent_quests(state):
        lines.append(f"- The last quests were {'; '.join(recent)}. Make this one different.")
    rows = [row.text for tid in examples if (t := tables.get(tid)) for row in t.rows]
    sample = []
    for _ in range(min(EXAMPLE_ROWS, len(rows))):
        (n,) = dice.roll(1, len(rows), label=BACKGROUND + "spark example")
        sample.append(rows.pop(n - 1))
    text = "\n\n" + Template(guide.strip()).safe_substitute(pieces="\n".join(lines))
    if sample:
        rows_text = "\n".join(f"- {row}" for row in sample)
        text += "\n" + Template(examples_guide.strip()).safe_substitute(rows=rows_text)
    return text
