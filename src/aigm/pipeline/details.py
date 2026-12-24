"""Now and then the GM asks the player to add a detail (D-201).

Code decides when a question is due and what it is about: the acting player character
or the place here, by turns. The narrator asks it in the story, as the last paragraph of
its turn. It stays open for the next turn only; the intent step may then report the
player's answer as one plain line, which code keeps on the subject's ``player_facts``.
The campaign record's ``detail_ask`` holds the last question asked.
"""

from __future__ import annotations

from string import Template

from aigm.core import CAMPAIGN_TARGET, GameState, entity_title
from aigm.ruleset import JSON, StateDelta

ASKED = "detail_ask"
"""The campaign record's key: the turn, subject and place of the last question."""
FACTS = "player_facts"
"""An entity's details the player added; only code writes them."""
DETAIL = "detail"
FIRST_TURN = 4
"""No question before this turn: let the game start first."""
GAP = 10
"""Turns at least between two questions; to be tuned in play."""
SAME_PLACE_GAP = 25
"""Turns at least between two questions at the same place, so one visit gets one."""
FACT_WORDS = 30
MAX_FACTS = 20
"""Details kept per entity; the oldest goes first past this."""

KINDS = ("character", "place")
ABOUT = {
    "character": "$name: their past, people they knew, what they believe or carry",
    "place": "$name, the place the party is in: its customs, its history, what it is known "
    "for, someone who once lived there",
}

DETAIL_SCHEMA: JSON = {
    DETAIL: {
        "type": "string",
        "description": "The last narration ended with a question inviting the player to "
        "add a detail. When the player's input answers it, the detail they added as one "
        "plain sentence in the third person, at most 30 words, keeping their own facts and "
        "adding none. Empty when the input doesn't answer it.",
    }
}


def last_asked(state: GameState) -> JSON:
    value = (state.campaign or {}).get(ASKED)
    return value if isinstance(value, dict) else {}


def question_due(state: GameState, turn: int, calm: bool) -> bool:
    """Whether this turn may end with a question. ``calm`` is a turn with no fight, no
    roll the player saw and no stall move due."""
    if not calm or turn < FIRST_TURN or state.scene.location not in state.entities:
        return False
    last = last_asked(state)
    if type(last.get("turn")) is not int:
        return True
    since = turn - last["turn"]
    same = last.get("place") == state.scene.location
    return since >= (SAME_PLACE_GAP if same else GAP)


def subject(state: GameState, acting: str) -> tuple[str, str] | None:
    """What this question is about, as ``(entity ID, kind)``: by turns, the acting
    character or the place here."""
    count = last_asked(state).get("count")
    start = count if type(count) is int else 0
    options = {"character": acting, "place": state.scene.location}
    for step in range(len(KINDS)):
        kind = KINDS[(start + step) % len(KINDS)]
        eid = options[kind]
        if eid is not None and eid in state.entities:
            return eid, kind
    return None


def ask_brief(state: GameState, about: tuple[str, str], fragment: str) -> str:
    eid, kind = about
    name = entity_title(state.entities[eid].attrs) or eid
    if kind == "character":  # a name in the brief ends up in the question (#833)
        name = f"the player's character{f' {name}' if len(state.party) > 1 else ''}"
    return "\n" + Template(fragment).safe_substitute(
        about=Template(ABOUT[kind]).safe_substitute(name=name)
    )


def asks(narration: str) -> bool:
    """Whether the narration's last paragraph is a question."""
    paragraphs = [p.strip() for p in narration.replace("\r\n", "\n").split("\n\n") if p.strip()]
    return bool(paragraphs) and "?" in paragraphs[-1]


def asked_deltas(
    state: GameState, turn: int, about: tuple[str, str], narration: str
) -> list[StateDelta]:
    """The question kept as asked, only when the narration ended with one: otherwise the
    last record stands, so the next calm turn may ask again."""
    if not asks(narration):
        return []
    count = last_asked(state).get("count")
    record = {
        "turn": turn,
        "about": about[0],
        "place": state.scene.location,
        "open": True,
        "count": (count if type(count) is int else 0) + 1,
    }
    return [StateDelta("set", CAMPAIGN_TARGET, "", {**(state.campaign or {}), ASKED: record})]


def open_about(state: GameState, turn: int) -> str | None:
    """The subject of the question asked last turn, while it is open and still exists."""
    last = last_asked(state)
    about = last.get("about")
    if last.get("open") is True and last.get("turn") == turn - 1 and about in state.entities:
        return str(about)
    return None


def answer_deltas(
    data: object, state: GameState, about: str
) -> tuple[list[StateDelta], str | None]:
    """The player's answer kept on the subject, and the question closed; or why not kept."""
    closed = {**last_asked(state), "open": False}
    deltas = [StateDelta("set", CAMPAIGN_TARGET, "", {**(state.campaign or {}), ASKED: closed})]
    text = data.get(DETAIL) if isinstance(data, dict) else None
    if not isinstance(text, str) or not text.strip():
        return deltas, None
    text = " ".join(text.split())
    if len(text.split()) > FACT_WORDS:
        return deltas, f"detail over {FACT_WORDS} words"
    facts = state.entities[about].attrs.get(FACTS)
    kept = [f for f in facts if isinstance(f, str)] if isinstance(facts, list) else []
    kept = [*kept, text][-MAX_FACTS:]
    return [*deltas, StateDelta("set", about, FACTS, kept)], None


def answer_brief(state: GameState, deltas: list[StateDelta]) -> str:
    """The narrator's line for a detail the player just added, so a short answer is read
    as the answer to last turn's question."""
    kept = [d for d in deltas if d.path == FACTS and isinstance(d.value, list) and d.value]
    if not kept:
        return ""
    name = entity_title(state.entities[kept[0].target].attrs) or kept[0].target
    return (
        f"\nThe player answered last turn's question with a detail about {name}; it is now "
        f"true and is kept: {kept[0].value[-1]}"
    )


def facts_text(state: GameState) -> str:
    """Every detail the player added, by entity, for the prep step."""
    lines = []
    for entity in sorted(state.entities.values(), key=lambda e: e.id):
        facts = entity.attrs.get(FACTS)
        if isinstance(facts, list):
            name = entity_title(entity.attrs) or entity.id
            lines += [f"- {entity.id} ({name}): {f}" for f in facts if isinstance(f, str)]
    return "\n".join(lines)
