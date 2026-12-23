"""People sheets (D-068, issue #248): a sheet when a person is first named, built from
seeded picks and the setting, checked by code, and a second step when they matter."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPrompts, replay
from aigm.pipeline.extraction import check_extracted
from aigm.pipeline.minds import people_brief
from aigm.pipeline.people import (
    FIRST,
    LATER,
    MORE,
    MORE_TRIES,
    PUBLIC,
    SHEET,
    check_more,
    check_sheet,
    local_kin,
    more_deltas,
    need_more,
    pick_personality,
    sheet_deltas,
)
from aigm.ruleset import PeopleSeeds, StateDelta
from aigm.session import CampaignSession
from aigm.session.campaign import _for_player
from aigm.session.settings import load_setting_pack

FREE = '{"kind":"freeform"}'
USAGE = Usage(0, 0, 0.0)
SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
QUIET = ("Rain drums on the road.", {"deltas": [], "scene": {"came_along": []}})

SHEET_ONE = {
    "looks": "A broad one-eyed smith in a scorched apron.",
    "public_life": "Keeps the forge by the gate; everyone brings him their hinges.",
    "voice": "Short words, long silences.",
    "fighting": "Swings a hammer like he means it.",
    "temperament": "stubborn",
    "wants": "To make one blade worth a song.",
    "manner": "Gruff with strangers, gentle with apprentices, stammers when sincere.",
    "secret": "He still owes the reeve for the forge.",
    "roots": ["forge"],
}
SHEET_TWO = {
    "past": "He lost an eye to a bad pour. He trusts nothing he hasn't tested.",
    "core": "Up before dawn, humming off key.",
    "moment_of_truth": "He bars the door and hands out every blade he has.",
    "offers": "Repairs and an introduction to the reeve.",
    "romance": "guarded after an old hurt",
    "trusted": "Lets you use the forge at night.",
    "teaches": "Smithing, for a week of hauling coal.",
    "likes": "Honest work.",
    "dislikes": "Waste.",
    "link": "tova",
}


def create(target: str, value: dict) -> dict:
    return {"op": "create", "target": target, "path": "", "value": value}


SMITH = create("brannoc", {"kind": "character", "name": "Brannoc", "label": "the smith"})
TOVA = create("tova", {"kind": "character", "name": "Tova", "label": "the miller"})
FORGE = create("forge", {"kind": "place", "name": "The Forge", "scale": "location"})
MARSH = create("marsh", {"kind": "place", "name": "The Marsh", "scale": "location"})
TURNS = {
    "I walk into the forge": (
        "Brannoc the smith looks up. Tova the miller waits by the door.",
        {
            "deltas": [FORGE, SMITH, TOVA],
            "scene": {"location": "forge", "came_along": [], "arrived": ["brannoc", "tova"]},
        },
    ),
    "I go to the marsh": (
        "Reeds hiss.",
        {"deltas": [MARSH], "scene": {"location": "marsh", "came_along": []}},
    ),
    "I go back to the forge": (
        "Brannoc nods.",
        {"deltas": [], "scene": {"location": "forge", "came_along": [], "arrived": ["brannoc"]}},
    ),
    "A stranger waves": (
        "A stranger in grey waves from the road.",
        {
            "deltas": [create("stranger", {"kind": "character", "label": "a stranger"})],
            "scene": {"came_along": [], "arrived": ["stranger"]},
        },
    ),
}


class Script:
    """Player input → narration and extractor output; sheets come from a queue."""

    def __init__(self, sheets: list[dict]) -> None:
        self.sheets = [json.dumps(s) for s in sheets]
        self.writers: list[FakeProvider] = []

    def __call__(self, text: str) -> Providers:
        narration, extracted = TURNS.get(text, QUIET)
        writer = FakeProvider([Completion(s, USAGE) for s in self.sheets])
        self.writers.append(writer)
        return Providers(
            FakeProvider([Completion(FREE, USAGE)]),
            FakeProvider([Completion(narration, USAGE)]),
            FakeProvider([Completion(json.dumps(extracted), USAGE)]),
            writer,
        )

    def used(self) -> list[str]:
        """The schema's first required field of each sheet call this turn."""
        return [call.json_schema["required"][0] for call in self.writers[-1].calls]


def game(tmp_path: Path, script: Script, ruleset: str = "simple_d6", seed: int = 3):
    if ruleset == "d20":
        shutil.copytree(SAMPLE, tmp_path / "rules" / "sample", dirs_exist_ok=True)
        return CampaignSession.create(
            tmp_path / "c.sqlite3",
            "d20",
            "Ash",
            seed,
            providers_factory=script,
            rules_pack="sample",
            data_dir=tmp_path,
        )
    return CampaignSession.create(
        tmp_path / "c.sqlite3", ruleset, "Ash", seed, providers_factory=script
    )


def test_naming_a_character_writes_a_hidden_sheet(tmp_path: Path) -> None:
    script = Script([SHEET_ONE, {**SHEET_ONE, "roots": ["forge", "tova"]}])
    session = game(tmp_path, script)
    view = session.play_turn("I walk into the forge")
    assert script.used() == ["looks", "looks"]  # two named people, two sheets
    assert view.rolls == ()  # the hidden personality picks stay off the dice panel
    smith = session._state.entities["brannoc"].attrs
    sheet = smith[SHEET]
    assert sheet["step"] == 1 and sheet["turn"] == 1 and sheet["roots"] == ["forge"]
    assert sheet["personality"]["name"] and sheet["personality"]["wins_over"]
    # One short line until they matter (D-152): the looks, as he had no description yet.
    assert smith["description"] == SHEET_ONE["looks"]
    assert SHEET not in _for_player(smith)
    # Tova's sheet named herself as a root, which code rejects; she is tried again later.
    assert SHEET not in session._state.entities["tova"].attrs
    prompt = script.writers[-1].calls[0].messages[-1]["content"]
    assert '"forge"' in prompt and "The Forge" in prompt  # the setting goes in first


def test_unnamed_people_get_no_sheet(tmp_path: Path) -> None:
    script = Script([])
    session = game(tmp_path, script)
    session.play_turn("A stranger waves")
    assert script.used() == []
    assert SHEET not in session._state.entities["stranger"].attrs


def test_the_same_seed_gives_the_same_type_kin_and_profession(tmp_path: Path) -> None:
    picks = []
    for run in ("a", "b"):
        script = Script([SHEET_ONE, SHEET_ONE])
        session = game(tmp_path / run, script, "d20")
        session.play_turn("I walk into the forge")
        sheet = session._state.entities["brannoc"].attrs[SHEET]
        picks.append({k: sheet[k] for k in ("personality", "kin", "age")})
    assert picks[0] == picks[1]
    assert picks[0]["kin"] in ("marsh-folk", "hill-folk", "river-folk")
    assert picks[0]["age"] in ("young", "adult", "old")


def test_the_d20_ruleset_seeds_people_from_its_pack() -> None:
    rs = registry.load("d20", SAMPLE)
    assert isinstance(rs, PeopleSeeds)
    assert rs.person_seed(Dice(5), {}) == rs.person_seed(Dice(5), {})
    assert not isinstance(registry.load("simple_d6"), PeopleSeeds)
    # A mostly-river town: the place's own weights come first; 0 rules a kin out.
    local = {"river-folk": 9, "marsh-folk": 0}
    kin = {rs.person_seed(Dice(n), local)["kin"] for n in range(60)}
    assert kin == {"river-folk", "hill-folk"}


def test_personality_rarity_follows_the_tiers() -> None:
    seen = {pick_personality(Dice(seed)).name for seed in range(300)}
    assert {"Worker", "Climber", "Boss"} <= seen


def _state() -> GameState:
    state = GameState(scene=Scene("forge", ["brannoc"]))
    state.add(Entity("forge", "place", {"name": "The Forge", "scale": "location"}))
    state.add(Entity("brannoc", "character", {"name": "Brannoc"}))
    state.add(Entity("tova", "character", {"name": "Tova"}))
    return state


def test_code_checks_every_field_and_root() -> None:
    state = _state()
    assert check_sheet(SHEET_ONE, state, "brannoc") is None
    for key in (*FIRST, "roots"):
        missing = {k: v for k, v in SHEET_ONE.items() if k != key}
        assert check_sheet(missing, state, "brannoc") is not None, key
    assert "root" in (check_sheet({**SHEET_ONE, "roots": ["nowhere"]}, state, "brannoc") or "")
    assert check_sheet({**SHEET_ONE, "roots": []}, state, "brannoc")
    assert check_sheet({**SHEET_ONE, "looks": "x " * 31}, state, "brannoc")
    assert check_sheet({**SHEET_ONE, "secret": "x " * 31}, state, "brannoc")
    no_secret = {k: v for k, v in SHEET_ONE.items() if k != "secret"}
    assert check_sheet(no_secret, state, "brannoc") is None
    assert check_more(SHEET_TWO, state, "brannoc") is None
    assert check_more({**SHEET_TWO, "link": "brannoc"}, state, "brannoc")
    for key in (*LATER, "likes"):  # step 2 writes the rest of the sheet (D-154)
        assert check_more({k: v for k, v in SHEET_TWO.items() if k != key}, state, "brannoc")
    assert check_more({**SHEET_TWO, "romance": "smitten"}, state, "brannoc")
    assert check_more({**SHEET_TWO, "offers": "x " * 31}, state, "brannoc")
    optional = ("teaches", "link", "offers", "romance")
    bare = {k: v for k, v in SHEET_TWO.items() if k not in optional}
    assert check_more(bare, state, "brannoc") is None  # all optional (#263)
    assert check_more({**SHEET_TWO, "teaches": "x " * 31}, state, "brannoc")
    (saved,) = more_deltas("brannoc", {}, bare)
    assert "teaches" not in saved.value and "link" not in saved.value


def test_step_one_is_short_and_step_two_fills_in_the_rest() -> None:  # D-154
    (sheet,) = sheet_deltas("brannoc", {**SHEET_ONE, **SHEET_TWO}, {}, 1, "The smith.")
    assert set(LATER).isdisjoint(sheet.value) and "offers" not in sheet.value
    old = {**sheet.value, "past": "Written before D-154."}
    grown, _ = more_deltas("brannoc", old, SHEET_TWO)
    assert grown.value["past"] == "Written before D-154."  # what was written stays
    assert grown.value["core"] == SHEET_TWO["core"] and grown.value["step"] == 2


def test_the_extractor_cannot_write_a_sheet() -> None:
    state = _state()
    for delta in (
        StateDelta("set", "brannoc", SHEET, {"past": "New."}),
        StateDelta("create", "brannoc", "sheet.past", "New."),
        StateDelta("create", "x", "", {"kind": "character", "name": "X", SHEET: {}}),
    ):
        assert check_extracted(delta, state, ["pc"], "") is not None


def test_a_name_already_taken_is_rejected() -> None:
    state = _state()
    again = StateDelta("create", "smith2", "", {"kind": "character", "name": "brannoc"})
    assert "already taken by 'brannoc'" in (check_extracted(again, state, ["pc"], "") or "")
    state.add(Entity("stranger", "character", {"label": "a stranger"}))
    named = StateDelta("create", "stranger", "name", "Tova")
    assert "already taken" in (check_extracted(named, state, ["pc"], "") or "")
    fresh = StateDelta("create", "stranger", "name", "Orla")
    assert check_extracted(fresh, state, ["pc"], "") is None


def test_a_setting_place_weights_kin() -> None:
    state = _state()
    state.entities["forge"].attrs["kin"] = {"river-folk": 9}
    assert local_kin(state, "brannoc") == {"river-folk": 9}
    state.entities["forge"].attrs["kin"] = {"river-folk": "lots", "hill-folk": -1}
    assert local_kin(state, "brannoc") == {}  # junk from anywhere else is ignored


def test_meeting_them_again_adds_step_two_once(tmp_path: Path) -> None:
    script = Script([SHEET_ONE, SHEET_ONE])
    session = game(tmp_path, script)
    session.play_turn("I walk into the forge")
    script.sheets = [json.dumps(SHEET_TWO)]
    session.play_turn("Hello")  # still the same scene: nothing more
    assert script.used() == []
    session.play_turn("I go to the marsh")
    session.play_turn("I go back to the forge")
    assert script.used() == ["past"]
    sheet = session._state.entities["brannoc"].attrs[SHEET]
    assert sheet["step"] == 2 and sheet["link"] == "tova"
    assert sheet["wants"] == SHEET_ONE["wants"]  # step 1 stays as written
    assert sheet["past"] == SHEET_TWO["past"]  # the rest comes now (D-154)
    # Now he matters: his short line, then voice, fighting and temperament (D-152).
    text = session._state.entities["brannoc"].attrs["description"]
    assert text.startswith(SHEET_ONE["looks"]) and text.endswith("Temperament: stubborn.")
    assert SHEET_ONE["voice"] in text and SHEET_ONE["public_life"] not in text
    session.play_turn("I go to the marsh")
    session.play_turn("I go back to the forge")
    assert script.used() == []  # step 2 is written once


def test_other_triggers_add_step_two() -> None:
    before = _state()
    after = before.copy()
    after.turn = 1
    after.entities["brannoc"].attrs[SHEET] = {"step": 1, "turn": 1}
    assert need_more(before, after, ["pc"]) == []
    assert need_more(before, after, ["pc"], also=["brannoc"]) == ["brannoc"]
    after.entities["brannoc"].attrs[SHEET] = {"step": 2, "turn": 1, **dict.fromkeys(MORE)}
    assert need_more(before, after, ["pc"], also=["brannoc"]) == []


def test_replay_reproduces_the_sheet(tmp_path: Path) -> None:
    script = Script([SHEET_ONE, SHEET_ONE])
    session = game(tmp_path, script)
    before = session._state.copy()
    shutil.copy(session.path, tmp_path / "scratch.sqlite3")
    session.play_turn("I walk into the forge")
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
    assert result.state.entities["brannoc"].attrs == session._state.entities["brannoc"].attrs


def test_a_setting_pack_may_bring_its_own_types(tmp_path: Path) -> None:
    folder = tmp_path / "vale"
    folder.mkdir()
    (folder / "setting.toml").write_text(
        """name = "Vale"
[[places]]
id = "vale"
name = "The Vale"
scale = "region"
description = "Green and wet."
kin = { river-folk = 9, marsh-folk = 0 }

[[personalities]]
name = "Shepherd"
wants = "a quiet flock"
wins_over = "help at lambing"
rarity = "common"
""",
        encoding="utf-8",
    )
    pack = load_setting_pack(folder)
    assert pack.places[0].attrs["kin"] == {"river-folk": 9, "marsh-folk": 0}
    assert pack.personalities is not None
    (only,) = pack.personalities["common"]
    assert only.name == "Shepherd"
    assert pick_personality(Dice(1), pack.personalities).name == "Shepherd"


def test_the_brief_shows_manner_and_offers() -> None:  # issue #263
    state = _state()
    for delta in sheet_deltas("brannoc", SHEET_ONE, {}, 1):
        state.entities["brannoc"].attrs[delta.path] = delta.value
    sheet = state.entities["brannoc"].attrs[SHEET]
    for delta in more_deltas("brannoc", sheet, SHEET_TWO, "The smith."):
        state.entities["brannoc"].attrs[delta.path] = delta.value
    brief = people_brief(state, ["pc"], {})
    assert SHEET_ONE["manner"] in brief and SHEET_TWO["offers"] in brief


def test_a_sheet_that_keeps_failing_stops_after_two_tries(tmp_path: Path) -> None:
    bad = {**SHEET_ONE, "roots": ["nowhere"]}  # code refuses a root that isn't saved
    script = Script([bad, bad])
    session = game(tmp_path, script)
    session.play_turn("I walk into the forge")
    assert script.used() == ["looks", "looks"]
    session.play_turn("I wait")
    assert script.used() == ["looks", "looks"]  # second and last try for each
    session.play_turn("I wait")
    assert script.used() == []  # no more calls, so no more cost
    smith = session._state.entities["brannoc"].attrs
    assert SHEET not in smith and smith["sheet_tries"] == 2
    assert "sheet_tries" not in _for_player(smith)


def test_a_first_meeting_in_the_same_scene_writes_no_second_sheet(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Issue #534: a relationship's first record is no step moved, so no step 2 yet.
    monkeypatch.setitem(
        TURNS,
        "I meet the smith",
        (
            "Brannoc the smith looks up.",
            {
                "deltas": [FORGE, SMITH],
                "scene": {"location": "forge", "came_along": [], "arrived": ["brannoc"]},
            },
        ),
    )
    monkeypatch.setitem(
        TURNS,
        "I greet Brannoc",
        (
            "Brannoc grins back.",
            {
                "deltas": [],
                "knows": [{"id": "brannoc", "first_meeting": "welcoming"}],
                "scene": {"came_along": []},
            },
        ),
    )
    script = Script([SHEET_ONE, SHEET_TWO, SHEET_TWO])
    session = game(tmp_path, script)
    calls = 0
    for text in ("I meet the smith", "I greet Brannoc", "Hello"):
        session.play_turn(text)
        calls += len(script.used())
    assert session._state.entities["brannoc"].attrs.get("relationship")
    assert calls == 1


def test_step_one_keeps_a_description_the_person_already_has() -> None:  # D-152
    deltas = sheet_deltas("brannoc", SHEET_ONE, {}, 1, "The smith, gruff.")
    assert [d.path for d in deltas] == [SHEET]


def test_the_people_tab_cuts_an_old_long_text_until_they_matter(tmp_path: Path) -> None:
    session = game(tmp_path, Script([SHEET_ONE, SHEET_ONE]))
    session.play_turn("I walk into the forge")
    attrs = session._state.entities["brannoc"].attrs
    long = "A broad smith at the forge. " + "He told the player a long story. " * 6
    attrs["description"] = long  # saved before D-152
    assert {p.id: p.description for p in session.people()}["brannoc"] == (
        "A broad smith at the forge. " + "He told the player a long story. " * 3
    ).strip()
    attrs[SHEET] = {**attrs[SHEET], "step": 2}
    assert {p.id: p.description for p in session.people()}["brannoc"] == long


def test_step_two_keeps_a_lasting_change_in_the_short_line() -> None:  # D-152
    old = {**{k: SHEET_ONE[k] for k in PUBLIC}, "step": 1}
    _, grown = more_deltas("brannoc", old, SHEET_TWO, "The one-armed smith.")
    assert grown.value.startswith("The one-armed smith. " + SHEET_ONE["voice"])
    _, full = more_deltas("brannoc", old, SHEET_TWO)
    assert full.value.startswith(SHEET_ONE["looks"])
    # A save from before D-152 already holds every public field: nothing is added twice.
    _, again = more_deltas("brannoc", old, SHEET_TWO, full.value)
    assert again.value == full.value
    _, capped = more_deltas("brannoc", old, SHEET_TWO, "Old text. " * 60)
    assert len(capped.value.split()) <= 100


def test_step_two_needs_no_field_an_older_sheet_has_and_stops_after_two_tries() -> None:
    state = _state()
    state.entities["brannoc"].attrs[SHEET] = {"step": 1, "turn": 0, "past": "Old."}
    no_past = {k: v for k, v in SHEET_TWO.items() if k != "past"}
    assert check_more(no_past, state, "brannoc") is None  # D-154
    before = state.copy()
    state.turn = 1
    assert need_more(before, state, ["pc"], also=["brannoc"]) == ["brannoc"]
    state.entities["brannoc"].attrs[MORE_TRIES] = 2
    assert need_more(before, state, ["pc"], also=["brannoc"]) == []
