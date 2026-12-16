"""State of mind and who knows what (D-070, issue #251)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts, replay
from aigm.pipeline.extraction import check_extracted
from aigm.pipeline.minds import (
    KNOWS_PLAYER,
    knowledge_deltas,
    logged_minds,
    parse_minds,
    people_brief,
    people_sheets,
)
from aigm.pipeline.people import PUBLIC, SHEET
from aigm.ruleset import StateDelta
from aigm.session import CampaignSession

USAGE = Usage(0, 0, 0.0)
QUIET = {"deltas": [], "scene": {"came_along": []}}


def create(target: str, value: dict) -> dict:
    return {"op": "create", "target": target, "path": "", "value": value}


def mind(eid: str, line: str, stance: str = "wary") -> dict:
    return {"id": eid, "mind": line, "stance": stance}


ENTER = {
    "deltas": [
        create("forge", {"kind": "place", "name": "The Forge", "scale": "location"}),
        create("brannoc", {"kind": "character", "name": "Brannoc", "label": "the smith"}),
        create("tova", {"kind": "character", "name": "Tova", "label": "the miller"}),
        create("boy", {"kind": "character", "label": "a boy"}),
    ],
    "scene": {"location": "forge", "came_along": [], "arrived": ["brannoc", "tova", "boy"]},
    "knows": [{"id": "brannoc", "how": "met"}, {"id": "tova", "how": "met"}],
}


class Script:
    """Player input → (intent minds, narration, extractor output)."""

    def __init__(self, turns: dict[str, tuple[list, str, dict]]) -> None:
        self.turns = turns
        self.used: list[Providers] = []

    def __call__(self, text: str) -> Providers:
        minds, narration, extracted = self.turns.get(text, ([], "Rain falls.", QUIET))
        intent = json.dumps({"kind": "freeform", "foes": [], "minds": minds})
        providers = Providers(
            FakeProvider([Completion(intent, USAGE)]),
            FakeProvider([Completion(narration, USAGE)]),
            FakeProvider([Completion(json.dumps(extracted), USAGE)]),
        )
        self.used.append(providers)
        return providers

    def prompt(self, role: str) -> str:
        return getattr(self.used[-1], role).calls[0].messages[-1]["content"]


TURNS = {
    "I walk into the forge": ([], "Brannoc and Tova look up. A boy pumps the bellows.", ENTER),
    "I ask for work": (
        [
            mind(
                "brannoc", "curious, wary (a stranger asks for work); eyes Tova; behind on orders"
            ),
            mind("tova", "bored, calm (nothing new); watches the boy; flour to sell", "calm"),
            mind("boy", "excited, friendly (a traveller!); stares; wants a coin", "friendly"),
            mind("ghost", "nobody", "calm"),
        ],
        "Brannoc grunts. Tova yawns.",
        {**QUIET, "knows": [{"id": "brannoc", "how": "introduced"}]},
    ),
    "I wait": (
        [mind("brannoc", "pleased, giddy (paid); hums; the order", "giddy")],
        "Brannoc counts coins.",
        QUIET,
    ),
}


def game(tmp_path: Path) -> tuple[CampaignSession, Script]:
    script = Script(TURNS)
    session = CampaignSession.create(
        tmp_path / "c.sqlite3", "simple_d6", "Ash", 3, providers_factory=script
    )
    return session, script


def test_named_people_get_mind_lines_and_bad_ones_are_dropped(tmp_path: Path) -> None:
    session, script = game(tmp_path)
    session.play_turn("I walk into the forge")
    view = session.play_turn("I ask for work")
    narrator = script.prompt("narrator")
    assert "- mind: curious, wary (a stranger asks for work)" in narrator
    assert "- mind: bored, calm" in narrator
    assert "wants a coin" not in narrator  # the unnamed boy gets no line
    assert (
        sum("a mind line is only for a named person present" in r.reason for r in view.rejected)
        == 2
    )
    view = session.play_turn("I wait")
    assert "pleased" not in script.prompt("narrator")  # "giddy" is not a stance
    assert any("stance must be one of" in r.reason for r in view.rejected)


def test_the_intent_call_gets_last_turns_mind_lines(tmp_path: Path) -> None:
    session, script = game(tmp_path)
    session.play_turn("I walk into the forge")
    session.play_turn("I ask for work")
    session.play_turn("I wait")
    intent = script.prompt("intent")
    assert "- mind: curious, wary (a stranger asks for work)" in intent.split("## People here")[1]


def test_a_stranger_knows_nothing_until_introduced(tmp_path: Path) -> None:
    session, script = game(tmp_path)
    session.play_turn("I walk into the forge")
    state = session._state
    assert state.entities["brannoc"].attrs[KNOWS_PLAYER] == "sight"
    assert KNOWS_PLAYER not in state.entities["boy"].attrs
    session.play_turn("I ask for work")
    assert session._state.entities["brannoc"].attrs[KNOWS_PLAYER] == "name"
    brief = script.prompt("narrator").split("## People here")[1]
    assert "Brannoc (brannoc)\n  - mind:" in brief
    assert "knows the player: name" not in brief  # learned after this turn's narration
    session.play_turn("I wait")
    brief = script.prompt("narrator").split("## People here")[1]
    assert "knows the player: name" in brief and "knows the player: sight" in brief


def _state() -> GameState:
    state = GameState(scene=Scene("forge", ["brannoc", "tova"]))
    state.add(Entity("forge", "place", {"name": "The Forge", "scale": "location"}))
    state.add(Entity("mill", "place", {"name": "The Mill", "scale": "location"}))
    sheet = {"secret": "He owes the reeve.", "past": "A bad pour.", "step": 1}
    state.add(Entity("brannoc", "character", {"name": "Brannoc", SHEET: sheet}))
    state.add(Entity("tova", "character", {"name": "Tova", "last_place": "forge"}))
    return state


def test_a_secret_shows_only_under_those_who_hold_it() -> None:
    state = _state()
    brief = people_brief(state, ["pc"], {})
    tova = brief.split("Tova (tova)")[1]
    assert "He owes the reeve." in brief.split("Tova (tova)")[0]  # Brannoc's own
    assert "owes the reeve" not in tova and "A bad pour" not in tova
    deltas, bad = knowledge_deltas({"told": [{"secret_of": "brannoc", "to": "tova"}]}, state, [])
    assert bad == [] and deltas == [StateDelta("set", "brannoc", "sheet.known_by", ["tova"])]
    state.entities["brannoc"].attrs[SHEET]["known_by"] = ["tova"]
    assert "secret (Brannoc's): He owes the reeve." in people_brief(state, ["pc"], {})


def test_a_secret_common_in_a_place_is_held_by_those_who_live_there() -> None:
    state = _state()
    report = {"told": [{"secret_of": "brannoc", "to": "common in mill"}]}
    deltas, _ = knowledge_deltas(report, state, [])
    state.entities["brannoc"].attrs[SHEET]["known_by"] = deltas[0].value
    assert "owes the reeve" not in people_brief(state, ["pc"], {}).split("Tova (tova)")[1]
    state.entities["tova"].attrs["last_place"] = "mill"
    assert "owes the reeve" in people_brief(state, ["pc"], {}).split("Tova (tova)")[1]


def test_bad_reports_are_dropped_and_knowledge_only_rises() -> None:
    state = _state()
    state.entities["tova"].attrs[KNOWS_PLAYER] = "name"
    report = {
        "knows": [{"id": "tova", "how": "met"}, {"id": "nobody", "how": "met"}],
        "told": [{"secret_of": "tova", "to": "brannoc"}, {"secret_of": "brannoc", "to": "x"}],
    }
    deltas, bad = knowledge_deltas(report, state, [])
    assert deltas == [] and len(bad) == 3
    assert len(knowledge_deltas({"knows": "tova", "told": None}, state, [])[1]) == 2
    for delta in (
        StateDelta("set", "tova", KNOWS_PLAYER, "name"),
        StateDelta("create", "tova", KNOWS_PLAYER, "name"),
    ):
        assert check_extracted(delta, state, ["pc"], "") is not None


def test_parse_minds_checks_each_line() -> None:
    state = _state()
    rows = [
        mind("brannoc", "word " * 26),
        mind("tova", "fine, calm (quiet); the fire; the mill", "calm"),
        mind("tova", "again, calm (x); y; z", "calm"),
    ]
    minds, bad = parse_minds({"minds": rows}, state, ["pc"])
    assert list(minds) == ["tova"] and len(bad) == 2


def test_replay_gives_the_same_mind_lines(tmp_path: Path) -> None:
    session, _ = game(tmp_path)
    session.play_turn("I walk into the forge")
    before = session._state.copy()
    shutil.copy(session.path, tmp_path / "scratch.sqlite3")
    session.play_turn("I ask for work")
    with MemoryStore(session.path) as store:
        event = list(store.iter_events())[-1]
    with MemoryStore(tmp_path / "scratch.sqlite3") as scratch:
        result = replay(
            event,
            before,
            ruleset=session.ruleset,
            memory=scratch,
            prompts=TurnPrompts.load(),
            player_id=session._player_id,
        )
    pcs = before.pcs(session._player_id)
    assert logged_minds(result.event, before, pcs) == logged_minds(event, before, pcs)
    assert set(logged_minds(event, before, pcs)) == {"brannoc", "tova"}


def test_people_sheets_lists_each_sheet_once_without_secrets_or_public_fields() -> None:
    state = _state()
    state.entities["brannoc"].attrs[SHEET].update(looks="Broad.", known_by=["tova"])
    # At step 1 the description is one short line, so the narrator gets the looks (D-152).
    sheets = people_sheets(state, ["pc"])
    assert sheets == '- Brannoc (brannoc): {"looks": "Broad.", "past": "A bad pour."}'
    state.entities["brannoc"].attrs[SHEET]["step"] = 2  # a sheet missing public fields
    assert '"looks": "Broad."' in people_sheets(state, ["pc"])  # formed no description
    state.entities["brannoc"].attrs[SHEET].update(dict.fromkeys(PUBLIC, "Broad."))
    sheets = people_sheets(state, ["pc"])
    assert sheets == '- Brannoc (brannoc): {"past": "A bad pour."}'
    brief = people_brief(state, ["pc"], {}, sheets=False)
    assert "A bad pour" not in brief and "secret (their own): He owes the reeve." in brief
    assert people_sheets(GameState(scene=Scene("forge", [])), ["pc"]) == ""


def test_narrator_v12_gets_the_sheets_in_its_own_first_message(tmp_path: Path) -> None:
    state = _state()
    providers = Script({})("look")
    with MemoryStore(tmp_path / "c.sqlite3") as store:
        TurnPipeline(
            registry.load("simple_d6"), providers, store, TurnPrompts.load(narrator=12), "pc"
        ).run("I look at Brannoc", state, 1)
    system, sheets, rest = providers.narrator.calls[0].messages
    assert system["role"] == "system" and sheets["role"] == rest["role"] == "user"
    assert sheets["content"] == (
        '## People\'s sheets\n- Brannoc (brannoc): {"past": "A bad pour."}'
    )
    assert "A bad pour" not in rest["content"] and "He owes the reeve." in rest["content"]
