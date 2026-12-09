"""Factions the player founds (D-059, issue #214): only when the player's input names one,
members only from characters present, and the dead or departed removed."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPrompts, replay
from aigm.pipeline.extraction import FACTION_LIMIT, check_extracted, faction_upkeep
from aigm.ruleset import StateDelta
from aigm.session import CampaignSession

FREE = '{"kind":"freeform"}'
USAGE = Usage(0, 0, 0.0)


def create(target: str, value: dict) -> dict:
    return {"op": "create", "target": target, "path": "", "value": value}


def members(ids: list[str]) -> dict:
    return {"op": "set", "target": "lantern", "path": "members", "value": ids}


LANTERN = create(
    "lantern",
    {
        "kind": "faction",
        "name": "Lantern Company",
        "description": "Lights the old roads.",
        "founded": True,
    },
)
QUIET = ("The wind turns.", {"deltas": [], "scene": {"came_along": []}})
SCRIPT: dict[str, tuple[str, dict]] = {
    "I meet Tova at the inn": (
        "Tova, a lamplighter, sits by the fire. Rook the stablehand dozes nearby.",
        {
            "deltas": [
                create("inn", {"kind": "place", "name": "The Inn", "scale": "location"}),
                create("tova", {"kind": "character", "name": "Tova", "label": "a lamplighter"}),
                create("rook", {"kind": "character", "name": "Rook", "label": "a stablehand"}),
                create("hale", {"kind": "character", "name": "Hale", "label": "a far rider"}),
            ],
            "scene": {"location": "inn", "came_along": [], "arrived": ["tova", "rook"]},
        },
    ),
    "I found the Lantern Company with Tova": (
        "Tova grins and raises her lamp: she's in.",
        {"deltas": [{**LANTERN, "value": {**LANTERN["value"], "members": ["tova"]}}]},
    ),
    "I wave at the Lantern Company's banner": (
        "The Order of the Torch marches past.",
        {"deltas": [create("torch", {"kind": "faction", "name": "Order of the Torch"})]},
    ),
    "Rook, join us": ("Rook nods.", {"deltas": [members(["tova", "rook"])]}),
    "Hale, join us": ("Nobody answers.", {"deltas": [members(["tova", "rook", "hale"])]}),
    "Tova walks out on us": ("Tova leaves for good.", {"deltas": [members(["rook"])]}),
}


class Script:
    def __init__(self) -> None:
        self.narrators: list[FakeProvider] = []

    def __call__(self, text: str) -> Providers:
        narration, extracted = SCRIPT.get(text, QUIET)
        narrator = FakeProvider([Completion(narration, USAGE)])
        self.narrators.append(narrator)
        return Providers(
            FakeProvider([Completion(FREE, USAGE)]),
            narrator,
            FakeProvider([Completion(json.dumps(extracted), USAGE)]),
        )


def game(tmp_path: Path) -> CampaignSession:
    session = CampaignSession.create(
        tmp_path / "c.sqlite3", "simple_d6", "Ash", 3, providers_factory=Script()
    )
    session.play_turn("I meet Tova at the inn")
    return session


def test_the_player_founds_a_named_faction(tmp_path: Path) -> None:
    session = game(tmp_path)
    session.play_turn("I found the Lantern Company with Tova")
    lantern = session._state.entities["lantern"]
    assert lantern.kind == "faction"
    assert lantern.attrs["members"] == ["tova"]
    assert lantern.attrs["founder"] == session._player_id


def test_a_faction_not_named_by_the_player_is_rejected(tmp_path: Path) -> None:
    session = game(tmp_path)
    session.play_turn("I wave at the Lantern Company's banner")
    assert "torch" not in session._state.entities


def test_only_present_characters_join_and_leavers_are_removed(tmp_path: Path) -> None:
    session = game(tmp_path)
    session.play_turn("I found the Lantern Company with Tova")
    session.play_turn("Rook, join us")
    assert session._state.entities["lantern"].attrs["members"] == ["tova", "rook"]
    session.play_turn("Hale, join us")  # Hale isn't here: the whole change is rejected
    assert session._state.entities["lantern"].attrs["members"] == ["tova", "rook"]
    session.play_turn("Tova walks out on us")
    assert session._state.entities["lantern"].attrs["members"] == ["rook"]


def _state() -> GameState:
    return GameState(
        entities={
            "pc": Entity("pc", "character", {"name": "Ash"}),
            "tova": Entity("tova", "character", {"name": "Tova"}),
            "gone": Entity("gone", "character", {"name": "Gone", "dead": True}),
            "lantern": Entity(
                "lantern",
                "faction",
                {"name": "Lantern Company", "founder": "pc", "members": ["tova", "gone"]},
            ),
            "old": Entity("old", "faction", {"name": "Old Guild", "members": ["gone"]}),
        },
        scene=Scene(location=None, present=["pc", "tova"]),
    )


def test_a_member_who_dies_is_removed_by_code() -> None:
    (delta,) = faction_upkeep(_state())
    assert (delta.target, delta.path, delta.value) == ("lantern", "members", ["tova"])


def test_code_limits_what_changes_on_a_faction() -> None:
    state = _state()

    def why(op: str, path: str, value: object, target: str = "lantern") -> str | None:
        return check_extracted(StateDelta(op, target, path, value), state, ["pc"], "")

    assert why("set", "description", "Lights the old roads.") is None
    long = " ".join(["word"] * (FACTION_LIMIT + 1))
    assert "word limit" in (why("set", "description", long) or "")
    assert why("set", "name", "Torch Company") is not None
    assert why("create", "founder", "tova") is not None
    assert why("set", "members", ["tova", "nobody"]) is not None
    assert why("set", "members", ["tova", "tova"]) is not None
    new = {"kind": "faction", "name": "Red Hand", "founder": "pc"}
    assert why("create", "", new, "hand") is not None  # code sets the founder


def test_old_faction_entries_still_load(tmp_path: Path) -> None:
    state = _state()
    assert GameState.from_json(state.to_json()).entities["old"].kind == "faction"
    assert faction_upkeep(state) == faction_upkeep(GameState.from_json(state.to_json()))
    # An old entry has no founder: code leaves it as it is.
    assert all(d.target != "old" for d in faction_upkeep(state))


def test_the_narrator_hears_the_players_factions(tmp_path: Path) -> None:
    script = Script()
    session = CampaignSession.create(
        tmp_path / "c.sqlite3", "simple_d6", "Ash", 3, providers_factory=script
    )
    session.play_turn("I meet Tova at the inn")
    session.play_turn("I found the Lantern Company with Tova")
    session.play_turn("I look around")
    sent = json.dumps(script.narrators[-1].calls[0].messages)
    assert "The player's factions, for the story only" in sent
    assert "Lantern Company (members: Tova): Lights the old roads." in sent


def test_replay_reproduces_the_faction(tmp_path: Path) -> None:
    session = game(tmp_path)
    before = session._state.copy()
    shutil.copy(session.path, tmp_path / "replay.sqlite3")
    session.play_turn("I found the Lantern Company with Tova")
    with MemoryStore(session.path) as store:
        event = list(store.iter_events())[-1]
    with MemoryStore(tmp_path / "replay.sqlite3") as scratch:
        again = replay(
            event,
            before,
            ruleset=session.ruleset,
            memory=scratch,
            prompts=TurnPrompts.load(),
            player_id=session._player_id,
        )
    assert again.state.entities["lantern"] == session._state.entities["lantern"]


def test_founding_matches_the_name_through_punctuation() -> None:
    state = _state()
    new = {"kind": "faction", "name": "Lantern Company", "founded": True}

    def why(text: str) -> str | None:
        return check_extracted(StateDelta("create", "co", "", new), state, ["pc"], text)

    assert why("I found the Lantern Company.") is None
    assert why('I found the "lantern company"!') is None
    assert why("I found the Lantern Companyship") is not None  # not inside a longer word
    assert why("I found a company") is not None


def test_null_members_or_description_are_rejected() -> None:
    state = _state()
    for value in ({"kind": "faction", "name": "Red Hand", "members": None, "founded": True},):
        delta = StateDelta("create", "hand", "", value)
        assert check_extracted(delta, state, ["pc"], "I found the Red Hand") is not None
    for path in ("members", "description"):
        delta = StateDelta("set", "lantern", path, None)
        assert check_extracted(delta, state, ["pc"], "") is not None


def test_the_extractor_sees_the_players_input(tmp_path: Path) -> None:
    extractors: list[FakeProvider] = []

    def providers(text: str) -> Providers:
        narration, extracted = SCRIPT.get(text, QUIET)
        extractor = FakeProvider([Completion(json.dumps(extracted), USAGE)])
        extractors.append(extractor)
        return Providers(
            FakeProvider([Completion(FREE, USAGE)]),
            FakeProvider([Completion(narration, USAGE)]),
            extractor,
        )

    session = CampaignSession.create(
        tmp_path / "c.sqlite3", "simple_d6", "Ash", 3, providers_factory=providers
    )
    session.play_turn("I found the Lantern Company with Tova")
    sent = json.dumps(extractors[-1].calls[0].messages)
    assert "## Player input\\nI found the Lantern Company with Tova" in sent


def test_the_extractor_always_sees_the_players_factions_in_full() -> None:
    from aigm.pipeline.extraction import extractor_entities

    shown = extractor_entities(_state(), found=[])
    assert shown["lantern"]["members"] == ["tova", "gone"]
    assert shown["old"] == "faction: Old Guild"  # not the player's: one line


def test_someone_arriving_this_turn_may_join() -> None:
    state = _state()
    state.add(Entity("hale", "character", {"name": "Hale"}))
    delta = StateDelta("set", "lantern", "members", ["tova", "gone", "hale"])
    assert check_extracted(delta, state, ["pc"], "") is not None
    assert check_extracted(delta, state, ["pc"], "", arriving=["hale"]) is None


def test_an_arrival_joins_in_the_same_turn(tmp_path: Path) -> None:
    SCRIPT["Hale rides in and joins us"] = (
        "Hale reins in and swears to the Company.",
        {
            "deltas": [members(["tova", "hale"])],
            "scene": {"came_along": [], "arrived": ["hale"]},
        },
    )
    session = game(tmp_path)
    session.play_turn("I found the Lantern Company with Tova")
    session.play_turn("Hale rides in and joins us")
    assert session._state.entities["lantern"].attrs["members"] == ["tova", "hale"]
    assert "hale" in session._state.scene.present


def test_old_faction_entries_are_not_rewritten() -> None:
    state = _state()
    for path, value in (("description", "Now ours."), ("members", ["tova"])):
        delta = StateDelta("set", "old", path, value)
        assert "left as it is" in (check_extracted(delta, state, ["pc"], "") or "")


def test_an_arrival_that_wont_apply_cannot_join(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    SCRIPT["Hale rides in while I lie stunned"] = (
        "Hale reins in and swears to the Company.",
        {
            "deltas": [members(["tova", "hale"])],
            "scene": {"came_along": [], "arrived": ["hale"]},
        },
    )
    session = game(tmp_path)
    session.play_turn("I found the Lantern Company with Tova")
    # The acting character can't act, so the scene report (and Hale's arrival) is dropped.
    monkeypatch.setattr(session.ruleset, "cannot_act", lambda *_: "stunned")
    session.play_turn("Hale rides in while I lie stunned")
    assert session._state.entities["lantern"].attrs["members"] == ["tova"]
    assert "hale" not in session._state.scene.present


def test_a_whole_set_on_a_missing_faction_is_rejected() -> None:
    delta = StateDelta("set", "ghost", "", {"kind": "faction", "name": "Lantern Company"})
    assert check_extracted(delta, _state(), ["pc"], "") == "there is no such faction"
