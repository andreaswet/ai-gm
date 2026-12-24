"""One correction a turn for the narrator's worst habit (D-269, #987, #832).

Code reads the last tellings of the scene, with no model call, and looks for habits in
order of how much they hurt play: words put in the player's mouth, gestures and phrases
used again, tellings that open alike, a crowd of speakers, and dashes. Only the first one
found goes into the next brief, so the narrator gets one thing to fix, not a list. A habit
is named only while the latest telling still shows it.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from string import Template

from aigm.core import SCENE_TARGET, Event, GameState
from aigm.core.names import entity_title

WINDOW = 8
"""Most earlier turns read back for the scene's tellings."""
PHRASES_NAMED = 3
"""Most used-up phrases named at once."""
PHRASE_WORDS = range(8, 3, -1)
"""Lengths of a repeated phrase, longest first."""
CONTENT_WORDS = 3
"""Words other than small ones and names that a repeated phrase needs. Shorter ones are
place words a scene must repeat, such as "the far bank" (#875)."""
ALIKE = 3
"""Tellings in a row that open with the same two words before it is a habit."""
SPEAKERS = 3
"""People who may speak in one telling: the one addressed, and one or two more (D-071)."""

WORD = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*")
SENTENCE_BREAK = re.compile(r"""[.!?]+["”’')\]]*(?:\s+|$)|\n+""")
QUOTED_TEXT = re.compile(
    r""""[^"]*"|“[^”]*”|(?<!\w)'(?:[^']|'(?=\w))*'(?!\w)|‘(?:[^’]|’(?=\w))*’(?!\w)"""
)
BANNED = re.compile(r"[\u2014\u2013]")
"""Dashes a telling must not contain (D-071; the word list was dropped in D-189)."""
STOP = frozenset(
    "a an the and or but of to in on at by for with from as is are was were be it its"
    " you your he she they him his her their this that these those i we our".split()
)
_LINE = re.compile(
    r"""^(?P<speaker>[^\n:"“]{1,60}?)(?:[ \t]+\([^()\n]+\))?:[ \t]*"""
    r"""(?:"(?P<straight>.+)"|“(?P<curly>.+)”)[ \t]*$""",
    re.MULTILINE,
)
"""A spoken line in the narrator's format: ``Speaker (manner): "Words."``"""


def scene_tellings(events: Sequence[Event]) -> list[str]:
    """What the narrator told since the party came to this place, oldest first, from the
    latest ``events``, newest first. The turn they arrived on counts."""
    tellings: list[str] = []
    for event in events:
        if event.sailed:  # the party moved on after this turn
            break
        if any(call.role == "narrator" for call in event.llm_calls) and event.narration:
            tellings.append(event.narration)
        ruled = event.resolution.deltas if event.resolution else []
        if any(
            d.target == SCENE_TARGET and d.path == "location" for d in [*ruled, *event.extracted]
        ):
            break
    return tellings[::-1]


def habit_brief(
    events: Sequence[Event], state: GameState, pcs: Collection[str], moved: bool, template: str
) -> str:
    """The narrator's line about its worst habit, or nothing. ``events`` are the latest
    turns, newest first; ``moved`` is whether this turn has already left their scene."""
    last = next((e for e in events if e.narration), None)
    if last is None or not any(call.role == "narrator" for call in last.llm_calls):
        return ""
    scene = [] if moved else scene_tellings(events)
    fix = (
        _mouth(last, state, pcs)
        or _phrases(scene, state)
        or _openings(scene)
        or _crowd(last.narration, state, pcs)
        or _dashes(last.narration)
    )
    return "\n" + Template(template).safe_substitute(fix=fix) if fix else ""


def _plain(text: str) -> list[str]:
    return [w.casefold().replace("’", "'") for w in WORD.findall(text)]


def _pc_names(state: GameState, pcs: Collection[str]) -> set[str]:
    """What a player character may be called before a spoken line: "you", the whole name or
    the first one, unless someone else present goes by it."""
    names = {"you"}
    for eid in pcs:
        title = " ".join(_plain(_title(state, eid)))
        names |= {title, title.split(" ")[0]}
    others = {" ".join(_plain(_title(state, e))) for e in state.scene.present if e not in pcs}
    return names - others - {""}


def _title(state: GameState, eid: str) -> str:
    entity = state.entities.get(eid)
    return (entity_title(entity.attrs) if entity else None) or ""


def _mouth(last: Event, state: GameState, pcs: Collection[str]) -> str:
    names, written = _pc_names(state, pcs), f" {' '.join(_plain(last.player_input))} "
    for line in _LINE.finditer(last.narration):
        words = line["straight"] or line["curly"]
        if " ".join(_plain(line["speaker"])) in names:
            if f" {' '.join(_plain(words))} " not in written:
                return (
                    "it gave the player's character words the player never wrote. Their "
                    "character says only what the player wrote; sum up anything else"
                )
    return ""


def _phrases(tellings: Sequence[str], state: GameState) -> str:
    here = [state.scene.location, *state.scene.present]
    names = {w for eid in here if eid for w in _plain(_title(state, eid))}
    used = used_phrases(tellings, names)
    if not used:
        return ""
    listed = "; ".join(f'"{phrase}"' for phrase in used)
    return f"it used these again: {listed}. They are used up here: show something else, or nothing"


def used_phrases(tellings: Sequence[str], names: Collection[str] = ()) -> list[str]:
    """Up to ``PHRASES_NAMED`` phrases of the latest telling that an earlier one used too,
    outside spoken lines: the longest first, and none that mostly repeats another."""
    if len(tellings) < 2:
        return []
    small = STOP | set(names)
    *earlier, latest = (_sentences(t) for t in tellings)
    before = {
        tuple(s[i : i + n])
        for sentences in earlier
        for s in sentences
        for n in PHRASE_WORDS
        for i in range(len(s) - n + 1)
    }
    found: list[tuple[str, ...]] = []
    for n in PHRASE_WORDS:
        for s in latest:
            for i in range(len(s) - n + 1):
                phrase = tuple(s[i : i + n])
                content = {w for w in phrase if w not in small}
                if (
                    phrase in before
                    and len(content) >= CONTENT_WORDS
                    and not any(len(content & set(other)) > 1 for other in found)
                ):
                    found.append(phrase)
    return [" ".join(p) for p in found[:PHRASES_NAMED]]


def _sentences(telling: str) -> list[list[str]]:
    prose = QUOTED_TEXT.sub(" ", _LINE.sub("", telling))
    return [_plain(s) for s in SENTENCE_BREAK.split(prose)]


def _openings(tellings: Sequence[str]) -> str:
    starts = [tuple(_plain(t)[:2]) for t in tellings[-ALIKE:]]
    if len(starts) < ALIKE or len(set(starts)) > 1 or len(starts[0]) < 2:
        return ""
    return f'the last {ALIKE} tellings all opened with "{" ".join(starts[0])}". Open another way'


def _crowd(telling: str, state: GameState, pcs: Collection[str]) -> str:
    speakers = {" ".join(_plain(m["speaker"])) for m in _LINE.finditer(telling)}
    if len(speakers - _pc_names(state, pcs)) <= SPEAKERS:
        return ""
    return "too many people spoke. Let the one the player deals with speak, and one more at most"


def _dashes(telling: str) -> str:
    return "it used dashes. Use commas, full stops or brackets" if BANNED.search(telling) else ""
