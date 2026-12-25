"""A prepared campaign in a setting pack (D-127): hidden GM notes, background, rumors, and
hidden pieces with gated places."""

from __future__ import annotations

import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import (
    CAMPAIGN_TARGET,
    SCENE_TARGET,
    DeltaError,
    Entity,
    GameState,
    Scene,
    apply_delta,
)
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage, load_fragment
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.extraction import check_extracted
from aigm.pipeline.items import carried
from aigm.pipeline.prepared import (
    Goal,
    Rumor,
    found_delta,
    gate_refusal,
    goal_brief,
    notes_brief,
    offered_rumor,
    piece_rows,
    rumor_deltas,
    rumors_brief,
    start_goal,
    start_rumors,
)
from aigm.ruleset import Resolution, StateDelta
from aigm.session import CampaignSession, fake_providers
from aigm.session.settings import SettingPackError, load_setting_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "settings" / "brackenreach"
USAGE = Usage(0, 0, 0.0)
RS = registry.load("simple_d6")
NOTES = {
    "mereward": "Marsh lights lure travellers off the paths.",
    "alderbank": "The reeve hides smuggled salt.",
    "east_landing": "A drowned ring lies under the dock.",
    "reedcross": "The market cellar holds the stolen bell.",
}


def _pack(tmp_path: Path, head: str = "", notes: dict[str, str] = NOTES) -> Path:
    """The sample pack with a background line at the top and notes on its places."""
    pack = tmp_path / "data" / "settings" / "brackenreach"
    shutil.copytree(SAMPLE, pack)
    text = (pack / "setting.toml").read_text()
    for place, note in notes.items():
        marker = f'id = "{place}"\n'
        text = text.replace(marker, marker + f"notes = {json.dumps(note)}\n", 1)
    (pack / "setting.toml").write_text(head + text)
    return pack


def test_the_pack_keeps_place_notes_and_background_apart_from_the_places(
    tmp_path: Path,
) -> None:
    pack = load_setting_pack(_pack(tmp_path, 'background = "A crown was broken."\n'))
    assert pack.background == "A crown was broken."
    assert pack.place_notes["reedcross"] == NOTES["reedcross"]
    assert all("notes" not in place.attrs for place in pack.places)


@pytest.mark.parametrize(
    ("head", "notes", "problem"),
    [
        ("", {"reedcross": "w " * 201}, "reedcross notes must be at most 200 words"),
        ("", {"reedcross": " "}, "reedcross notes must be non-empty text"),
        ('background = "' + "w " * 301 + '"\n', {}, "background must be at most 300 words"),
        ("background = 3\n", {}, "background must be non-empty text"),
    ],
)
def test_bad_notes_and_backgrounds_are_refused(
    tmp_path: Path, head: str, notes: dict[str, str], problem: str
) -> None:
    with pytest.raises(SettingPackError, match=problem):
        load_setting_pack(_pack(tmp_path, head, notes))


def _state(location: str) -> GameState:
    places = {
        "mereward": Entity("mereward", "place", {"name": "Mereward", "scale": "region"}),
        "alderbank": Entity(
            "alderbank", "place", {"name": "Alderbank", "scale": "location", "inside": "mereward"}
        ),
        "east_landing": Entity(
            "east_landing",
            "place",
            {"name": "East Landing", "scale": "area", "inside": "alderbank"},
        ),
        "reedcross": Entity(
            "reedcross", "place", {"name": "Reedcross", "scale": "location", "inside": "mereward"}
        ),
    }
    return GameState(entities=places, scene=Scene(location=location))


def test_the_brief_gives_the_notes_of_the_place_and_what_it_is_inside_only() -> None:
    brief = notes_brief(_state("east_landing"), NOTES, "A crown was broken.", "Hidden GM notes")
    assert "Campaign background: A crown was broken." in brief
    for place in ("mereward", "alderbank", "east_landing"):
        assert NOTES[place] in brief
    assert NOTES["reedcross"] not in brief  # a sibling site is never spoiled
    assert brief.index("Mereward") < brief.index("Alderbank") < brief.index("East Landing")


def test_no_notes_and_no_background_give_no_brief() -> None:
    assert notes_brief(_state("reedcross"), {}, None, "g") == ""
    assert notes_brief(GameState(), NOTES, None, "g") == ""


def test_the_narrator_reads_the_notes_and_the_player_never_sees_them(tmp_path: Path) -> None:
    narrators: list[FakeProvider] = []

    def providers(text: str) -> Providers:
        narrator = FakeProvider([Completion("The river slides by.", USAGE)])
        narrators.append(narrator)
        extracted = {"deltas": [], "scene": {"location": "east_landing", "came_along": []}}
        return Providers(
            FakeProvider([Completion('{"kind":"freeform"}', USAGE)]),
            narrator,
            FakeProvider([Completion(json.dumps(extracted), USAGE)]),
        )

    _pack(tmp_path, 'background = "A crown was broken."\n')
    game = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "simple_d6",
        "Ash",
        3,
        providers_factory=providers,
        setting_id="brackenreach",
        data_dir=tmp_path / "data",
    )
    game.play_turn("I walk down to the ferry")
    view = game.play_turn("I look around the dock")
    sent = json.dumps(narrators[-1].calls[0].messages)
    assert NOTES["east_landing"] in sent and "A crown was broken." in sent
    assert NOTES["reedcross"] not in sent
    shown = json.dumps(game._state.to_json()) + repr(view)
    assert all(note not in shown for note in NOTES.values())
    assert "A crown was broken." not in shown


RUMORS = (
    Rumor("r1", "Lights over the marsh.", "mereward"),
    Rumor("r2", "The reeve hides salt.", "alderbank"),
    Rumor("r3", "A bell went missing.", "reedcross"),
    Rumor("r4", "A ring under the dock.", "east_landing"),
    Rumor("r5", "Pike as big as boats.", "reedcross"),
)


def _talk(location: str, record: dict) -> GameState:
    state = _state(location)
    state.entities["pc"] = Entity("pc", "character", {"name": "Ash"})
    state.entities["osk"] = Entity("osk", "character", {"name": "Osk"})
    state.scene.present = ["pc", "osk"]
    state.campaign = {"rumors": record}
    return state


def test_rumors_are_shuffled_by_seed_and_three_open() -> None:
    one = start_rumors(RUMORS, Dice(5))
    assert one == start_rumors(RUMORS, Dice(5))
    assert sorted(one["order"]) == ["r1", "r2", "r3", "r4", "r5"] and one["open"] == 3
    orders = {tuple(start_rumors(RUMORS, Dice(seed))["order"]) for seed in range(20)}
    assert len(orders) > 1
    assert start_rumors((), Dice(5)) is None


def test_a_present_person_is_offered_the_first_open_rumor() -> None:
    record = {"order": ["r3", "r1", "r2", "r4", "r5"], "open": 3, "heard": [], "reached": []}
    state = _talk("alderbank", record)
    rumor = offered_rumor(state, RUMORS, ["pc"])
    assert rumor is not None and rumor.id == "r3"
    brief = rumors_brief(state, rumor, load_fragment("rumors", 1))
    assert "A bell went missing." in brief and "Reedcross (reedcross)" in brief
    state.scene.present = ["pc"]
    assert offered_rumor(state, RUMORS, ["pc"]) is None  # nobody to tell it


def test_a_rumor_is_heard_only_when_open_and_told_by_someone_present() -> None:
    record = {"order": ["r3", "r1", "r2", "r4", "r5"], "open": 3, "heard": [], "reached": []}
    state = _talk("reedcross", record)
    report = {
        "rumors_heard": [
            {"rumor": "r4", "teller": "osk"},  # not open yet
            {"rumor": "r1", "teller": "pc"},  # the party can't tell it
            {"rumor": "r1", "teller": "nobody"},
            {"rumor": "r1", "teller": "osk"},
            {"rumor": "r1", "teller": "osk"},  # already heard
        ]
    }
    (delta,), bad = rumor_deltas(report, state, RUMORS, ["pc"])
    assert len(bad) == 4
    new = delta.value["rumors"]
    assert new["heard"] == ["r1"] and new["reached"] == ["mereward", "reedcross"]
    assert new["open"] == 3  # r2 is still open to hear


def test_the_next_rumors_open_once_the_open_ones_are_heard_or_reached() -> None:
    record = {"order": ["r3", "r1", "r2", "r4", "r5"], "open": 3, "heard": ["r1"], "reached": []}
    state = _talk("alderbank", record)  # reaching Alderbank passes r2 over; r3 is told
    (delta,), _ = rumor_deltas(
        {"rumors_heard": [{"rumor": "r3", "teller": "osk"}]}, state, RUMORS, ["pc"]
    )
    assert delta.value["rumors"]["open"] == 5
    assert offered_rumor(apply_delta(state, delta), RUMORS, ["pc"]).id == "r4"


def test_a_place_tells_its_own_rumors_first_and_nowhere_else() -> None:
    """D-356: told_in keeps a rumor out of the shuffled order, also in an older campaign."""
    own = Rumor("t1", "The mill turns at night.", "reedcross", "alderbank")
    rumors = (*RUMORS, own)
    assert "t1" not in start_rumors(rumors, Dice(5))["order"]
    record = {"order": ["r3", "r1", "r2", "r4", "r5"], "open": 3, "heard": [], "reached": []}
    report = {"rumors_heard": [{"rumor": "t1", "teller": "osk"}]}

    away = _talk("mereward", record)
    assert offered_rumor(away, rumors, ["pc"]).id == "r3"
    assert len(rumor_deltas(report, away, rumors, ["pc"])[1]) == 1  # refused there
    left = rumor_deltas(report, away, rumors, ["pc"], ["osk"], "alderbank")
    assert left[0][0].value["rumors"]["heard"] == ["t1"]  # told before the party left

    there = _talk("alderbank", record)
    assert offered_rumor(there, rumors, ["pc"]).id == "t1"
    (delta,), bad = rumor_deltas(report, there, rumors, ["pc"])
    after = apply_delta(there, delta)
    assert not bad and after.campaign["rumors"]["heard"] == ["t1"]
    assert after.campaign["rumors"]["open"] == 3
    assert offered_rumor(after, rumors, ["pc"]).id == "r3"  # then what anyone may tell
    # r3 stood open in the shuffled order before a newer pack kept it to the town.
    kept = tuple(replace(r, told_in="alderbank") if r.id == "r3" else r for r in RUMORS)
    assert offered_rumor(away, kept, ["pc"]).id == "r1"
    waiting = _talk("mereward", {**record, "open": 1})
    assert offered_rumor(waiting, kept, ["pc"]) is None
    (delta,), _ = rumor_deltas({}, waiting, kept, ["pc"])
    assert delta.value["rumors"]["open"] > 1  # the next ones open in its place
    there.campaign["rumors"]["reached"] = ["reedcross"]
    assert offered_rumor(there, rumors, ["pc"]).id == "r1"  # its site was found already


def test_a_quiet_turn_changes_nothing() -> None:
    record = {"order": ["r3", "r1"], "open": 2, "heard": [], "reached": ["mereward", "reedcross"]}
    assert rumor_deltas({}, _talk("reedcross", record), RUMORS, ["pc"]) == ([], [])
    assert rumor_deltas({}, _state("reedcross"), RUMORS, ["pc"]) == ([], [])


def test_the_extractor_cannot_write_the_campaign_record() -> None:
    state = _talk("reedcross", {"order": [], "open": 0, "heard": [], "reached": []})
    for delta in (
        StateDelta("set", CAMPAIGN_TARGET, "", {}),
        StateDelta("set", CAMPAIGN_TARGET, "rumors", {}),
    ):
        assert check_extracted(delta, state, ["pc"]) is not None
    with pytest.raises(DeltaError):
        apply_delta(state, StateDelta("create", CAMPAIGN_TARGET, "", {"kind": "place"}))


def test_bad_rumors_are_refused(tmp_path: Path) -> None:
    pack = _pack(tmp_path, notes={})
    with (pack / "setting.toml").open("a") as file:
        file.write('\n[[rumors]]\nid = "r1"\ntext = "Odd lights."\nsite = "nowhere"\n')
        file.write('\n[[rumors]]\nid = "r1"\ntext = "Odd lights."\nsite = "reedcross"\n')
    with pytest.raises(SettingPackError, match="site must name a place") as caught:
        load_setting_pack(pack)
    assert "rumor IDs must be unique" in str(caught.value)


@pytest.mark.parametrize(
    ("place", "head", "why"),
    [
        ('"nowhere"', "", "told_in must name a place"),
        ('""', "", "told_in must name a place"),
        ("[]", "", "told_in must name a place"),
        ('"reedcross"', "rumors_in_order = true\n", "r1: "),
    ],
)
def test_a_rumor_told_in_one_place_must_name_it_and_have_no_order(
    tmp_path: Path, place: str, head: str, why: str
) -> None:
    pack = _pack(tmp_path, head=head, notes={})
    with (pack / "setting.toml").open("a") as file:
        file.write('\n[[rumors]]\nid = "r1"\ntext = "Odd lights."\nsite = "reedcross"\n')
        file.write(f"told_in = {place}\n")
    with pytest.raises(SettingPackError, match=why):
        load_setting_pack(pack)


def test_a_told_rumor_shows_on_the_jobs_tab_and_replays_the_same(tmp_path: Path) -> None:
    def providers(text: str) -> Providers:
        heard = [{"rumor": rid, "teller": "osk_ferryman"} for rid in ("r1", "r2", "r3", "r4", "r5")]
        extracted = {"deltas": [], "rumors_heard": heard if "tell" in text else []}
        return Providers(
            FakeProvider([Completion('{"kind":"freeform"}', USAGE)]),
            FakeProvider([Completion("Osk talks.", USAGE)]),
            FakeProvider([Completion(json.dumps(extracted), USAGE)]),
        )

    pack = _pack(tmp_path, notes={})
    with (pack / "setting.toml").open("a") as file:
        for rumor in RUMORS:
            file.write(
                f'\n[[rumors]]\nid = "{rumor.id}"\ntext = "{rumor.text}"\nsite = "{rumor.site}"\n'
            )
    games = [
        CampaignSession.create(
            tmp_path / f"{n}.sqlite3",
            "simple_d6",
            "Ash",
            3,
            providers_factory=providers,
            setting_id="brackenreach",
            data_dir=tmp_path / "data",
            start="washed_ashore",
        )
        for n in (1, 2)
    ]
    for game in games:
        game.play_turn("Osk, tell me the news")
    first, second = (game.summary() for game in games)
    assert first.rumors == second.rumors and len(first.rumors) == 3  # the open ones
    record = games[0]._state.campaign["rumors"]
    assert first.rumors[0][0] == next(r.text for r in RUMORS if r.id == record["heard"][0])
    reopened = CampaignSession.open(
        tmp_path / "1.sqlite3", providers_factory=providers, data_dir=tmp_path / "data"
    )
    assert reopened._state.campaign == games[0]._state.campaign


GOAL = Goal("crown piece", 3, ("alderbank", "reedcross", "east_landing"), given=1)
GATES = {"reedcross": {"crown piece": 3}}
GUIDES = (load_fragment("piece", 1), load_fragment("shut", 1))


def test_holding_sites_are_picked_by_seed() -> None:
    record = start_goal(GOAL, Dice(9))
    assert record == start_goal(GOAL, Dice(9))
    assert len(record["sites"]) == 2 and set(record["sites"]) <= set(GOAL.sites)
    assert len(set(record["sites"])) == 2 and record["found"] == []
    picks = {tuple(start_goal(GOAL, Dice(seed))["sites"]) for seed in range(20)}
    assert len(picks) > 1
    assert start_goal(None, Dice(9)) is None


def _goal_state(location: str, sites: list[str], carried: int = 0) -> GameState:
    state = _talk(location, {"order": [], "open": 0, "heard": [], "reached": []})
    state.campaign["goal"] = {"sites": sites, "found": []}
    if carried:
        state.entities["pc"].attrs["items"] = {"Crown Piece": carried}
    return state


def test_the_brief_tells_of_a_piece_only_at_its_site() -> None:
    at_site = goal_brief(_goal_state("east_landing", ["alderbank"]), GOAL, {}, ["pc"], GUIDES)
    assert "Hidden here, placed by code (D-127): 1 crown piece" in at_site
    elsewhere = goal_brief(_goal_state("reedcross", ["alderbank"]), GOAL, {}, ["pc"], GUIDES)
    assert "Hidden here" not in elsewhere and "alderbank" not in elsewhere.lower()


def test_a_piece_is_gained_only_at_a_holding_site_once() -> None:
    gained = {"id": "pc", "item": "crown piece", "change": "gained"}
    other = {"id": "pc", "item": "rope", "change": "gained"}
    state = _goal_state("east_landing", ["alderbank"])
    report, claims, bad = piece_rows({"items": [gained, gained, other]}, state, GOAL, ["pc"])
    assert report["items"] == [gained, other] and len(bad) == 1
    assert claims == [(gained, "alderbank")]
    (delta,) = found_delta(state, claims, [])
    assert delta.value["goal"]["found"] == ["alderbank"]
    state = apply_delta(state, delta)
    assert "Hidden here" not in goal_brief(state, GOAL, {}, ["pc"], GUIDES)
    report, claims, bad = piece_rows({"items": [gained]}, state, GOAL, ["pc"])
    assert report["items"] == [] and claims == [] and len(bad) == 1
    _, claims, bad = piece_rows(
        {"items": [gained]}, _goal_state("reedcross", ["alderbank"]), GOAL, ["pc"]
    )
    assert claims == [] and bad[0][1] == "no crown piece is hidden here"
    given = {"id": "pc", "item": "crown piece", "change": "given", "to": "osk"}
    report, claims, bad = piece_rows({"items": [given]}, state, GOAL, ["pc"])
    assert report["items"] == [given] and not claims and not bad  # now an ordinary item


def test_a_piece_name_with_odd_spacing_or_count_is_still_checked() -> None:
    state = _goal_state("reedcross", ["alderbank"])
    spaced = {"id": "pc", "item": " Crown   Piece ", "change": "gained"}
    _, claims, bad = piece_rows({"items": [spaced]}, state, GOAL, ["pc"])
    assert not claims and bad[0][1] == "no crown piece is hidden here"
    state = _goal_state("alderbank", ["alderbank"])
    for count in (1.0, True, 2):
        row = {"id": "pc", "item": "crown piece", "change": "gained", "count": count}
        _, claims, bad = piece_rows({"items": [row]}, state, GOAL, ["pc"])
        assert not claims and len(bad) == 1


def test_a_piece_taken_before_leaving_its_site_counts() -> None:
    gained = {"id": "pc", "item": "crown piece", "change": "gained"}
    moved_on = _goal_state("reedcross", ["alderbank"])
    _, claims, bad = piece_rows({"items": [gained]}, moved_on, GOAL, ["pc"], "east_landing")
    assert claims == [(gained, "alderbank")] and not bad


def test_a_site_is_marked_found_only_when_the_items_step_accepted_the_row() -> None:
    gained = {"id": "pc", "item": "crown piece", "change": "gained"}
    state = _goal_state("alderbank", ["alderbank"])
    _, claims, _ = piece_rows({"items": [gained]}, state, GOAL, ["pc"])
    assert found_delta(state, claims, [(gained, "rejected")]) == []
    assert found_delta(state, claims, [({**gained}, "an equal but other row")]) != []


def test_a_gated_place_is_shut_until_the_party_holds_the_items() -> None:
    shut = _goal_state("alderbank", [], carried=2)
    assert gate_refusal(shut, GATES, ["pc"], "reedcross") is not None
    assert "Shut to the party" in goal_brief(shut, GOAL, GATES, ["pc"], GUIDES)
    opened = _goal_state("alderbank", [], carried=3)
    assert gate_refusal(opened, GATES, ["pc"], "reedcross") is None
    assert "Shut" not in goal_brief(opened, GOAL, GATES, ["pc"], GUIDES)
    assert gate_refusal(shut, GATES, ["pc"], "east_landing") is None


def _goal_pack(tmp_path: Path) -> Path:
    pack = _pack(tmp_path, notes={})
    text = (pack / "setting.toml").read_text()
    text = text.replace('id = "reedcross"\n', 'id = "reedcross"\ngate = { "crown piece" = 3 }\n')
    goal = (
        '[goal]\nitem = "crown piece"\npieces = 3\ngiven = 1\n'
        'sites = ["alderbank", "east_landing", "mereward"]\n'
    )
    (pack / "setting.toml").write_text(text + "\n" + goal)
    return pack


def test_the_pack_reads_the_goal_and_gates(tmp_path: Path) -> None:
    pack = load_setting_pack(_goal_pack(tmp_path))
    assert pack.goal == Goal("crown piece", 3, ("alderbank", "east_landing", "mereward"), 1)
    assert pack.gates == {"reedcross": {"crown piece": 3}}


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ("pieces = 3", "pieces = 0", "goal pieces must be a whole number"),
        ("given = 1", "given = 4", "goal given must be"),
        ('"mereward"]', '"nowhere"]', "goal sites must list different places"),
        ('"mereward"]', '"alderbank"]', "goal sites must list different places"),
        ('sites = ["alderbank", "east_landing", "mereward"]', 'sites = ["mereward"]', "one site"),
        ('"crown piece" = 3 }', '"crown piece" = 0 }', "gate needs item names"),
    ],
)
def test_bad_goals_and_gates_are_refused(tmp_path: Path, old: str, new: str, problem: str) -> None:
    pack = _goal_pack(tmp_path)
    text = (pack / "setting.toml").read_text()
    (pack / "setting.toml").write_text(text.replace(old, new))
    with pytest.raises(SettingPackError, match=problem):
        load_setting_pack(pack)


def test_a_campaign_hides_its_pieces_and_refuses_a_gated_move(tmp_path: Path) -> None:
    narrators: list[FakeProvider] = []

    def providers(text: str) -> Providers:
        narrator = FakeProvider([Completion("You walk.", USAGE)])
        narrators.append(narrator)
        extracted = {"deltas": [], "scene": {"location": "reedcross", "came_along": []}}
        return Providers(
            FakeProvider([Completion('{"kind":"freeform"}', USAGE)]),
            narrator,
            FakeProvider([Completion(json.dumps(extracted), USAGE)]),
        )

    _goal_pack(tmp_path)
    game = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "simple_d6",
        "Ash",
        3,
        providers_factory=providers,
        setting_id="brackenreach",
        data_dir=tmp_path / "data",
    )
    sites = game._state.campaign["goal"]["sites"]
    assert len(sites) == 2
    assert carried(game._state.entities["player"].attrs) == {"crown piece": 1}
    view = game.play_turn("I cross to Reedcross")
    assert game._state.scene.location == "alderbank"  # shut: the move is refused
    sent = json.dumps(narrators[-1].calls[0].messages)
    assert "Shut to the party" in sent
    assert ("Hidden here" in sent) == ("alderbank" in sites or "mereward" in sites)
    shown = repr(game.summary()) + repr(view)
    assert "campaign" not in shown and "sites" not in shown and "Hidden here" not in shown


def test_a_piece_taken_on_the_way_in_opens_the_gate_the_same_turn() -> None:
    state = _goal_state("alderbank", ["alderbank"], carried=2)
    state.entities["pc"].attrs["items"] = {"crown piece": 2}
    state.scene.present = ["pc"]
    extracted = {
        "deltas": [],
        "items": [{"id": "pc", "item": "crown piece", "change": "gained"}],
        "scene": {"location": "reedcross", "came_along": []},
    }
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', USAGE)]),
        FakeProvider([Completion("You take it and cross.", USAGE)]),
        FakeProvider([Completion(json.dumps(extracted), USAGE)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        pipeline.goal, pipeline.gates = GOAL, GATES
        after = pipeline.run("I grab the piece and cross to Reedcross.", state, 1).state
    assert after.scene.location == "reedcross"
    assert after.entities["pc"].attrs["items"] == {"crown piece": 3}
    assert after.campaign["goal"]["found"] == ["alderbank"]


def test_a_piece_picked_up_off_the_ground_does_not_open_the_gate_the_same_turn() -> None:
    # Ordinary items count for a gate only once held: the items step checks them where
    # the party ends up, so a pickup on the way in can't open the gate.
    state = _goal_state("alderbank", ["mereward"])
    state.entities["pc"].attrs["items"] = {"crown piece": 2}
    state.entities["alderbank"].attrs["items"] = {"crown piece": 1}
    state.scene.present = ["pc"]
    extracted = {
        "deltas": [],
        "items": [{"id": "pc", "item": "crown piece", "change": "picked up"}],
        "scene": {"location": "reedcross", "came_along": []},
    }
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', USAGE)]),
        FakeProvider([Completion("You pick it up.", USAGE)]),
        FakeProvider([Completion(json.dumps(extracted), USAGE)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        pipeline.goal, pipeline.gates = GOAL, GATES
        after = pipeline.run("I pick up the piece and cross to Reedcross.", state, 1).state
    assert after.scene.location == "alderbank"
    assert carried(after.entities["pc"].attrs)["crown piece"] == 3


def test_finishing_a_character_keeps_only_the_settings_pieces(tmp_path: Path) -> None:
    # The finished sheet replaces the provisional one; only the pieces the setting gave
    # are carried over, not the rules pack's default items (D-127).
    _goal_pack(tmp_path)
    rules = tmp_path / "data" / "rules" / "sample"
    shutil.copytree(SAMPLE.parents[1] / "rules" / "sample", rules)
    game = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "d20",
        "Ash",
        3,
        providers_factory=fake_providers,
        rules_pack="sample",
        setting_id="brackenreach",
        data_dir=tmp_path / "data",
        build=True,
    )
    provisional = game._state.entities["player"].attrs
    assert carried(provisional) == {"crown piece": 1}
    provisional["items"]["Rope"] = 1  # as a pack's default item would be
    game.create_step("player", "roll_rest")
    game.create_step("player", "finish")
    items = carried(game._state.entities["player"].attrs)
    assert items["crown piece"] == 1 and "Rope" not in items


def test_a_gate_matches_item_names_without_extra_spaces() -> None:
    state = _goal_state("alderbank", ["mereward"], carried=3)
    assert gate_refusal(state, {"reedcross": {"crown  piece": 3}}, ["pc"], "reedcross") is None


def test_a_journey_cannot_walk_past_a_gate() -> None:
    """The rules' own move is checked against the gates too (#560, D-127)."""
    state = _goal_state("alderbank", ["mereward"])
    state.entities["pc"].attrs["items"] = {"crown piece": 2}
    move = [
        StateDelta("set", SCENE_TARGET, "location", "reedcross"),
        StateDelta("remove", SCENE_TARGET, "present", "ferryman"),
        StateDelta("set", "pc", "journey", None),
        StateDelta("set", "wisp", "summoned", None),
        StateDelta("remove", SCENE_TARGET, "present", "wisp"),
    ]
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(
            RS, Providers(*[FakeProvider([])] * 3), memory, TurnPrompts.load(), "pc"
        )
        pipeline.gates = GATES
        kept = pipeline._gated(Resolution(True, "They reach Reedcross", move), state)
        # The move and who it leaves behind go; the helper fading on the way still fades.
        assert kept.deltas == move[2:] and "shut" in kept.details["shut"]["reason"]
        pipeline.gates = {}
        assert pipeline._gated(Resolution(True, "", move), state).deltas == move
