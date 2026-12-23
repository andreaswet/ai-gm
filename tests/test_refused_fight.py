"""A refused action, or a turn naming no foes, doesn't end a fight (D-133, issue #566)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers
from aigm.session import CampaignSession

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
INTENTS = {
    "fight": '{"kind":"freeform","foes":[{"id":"brute"}]}',
    "juggle": '{"kind":"test","params":{"skill":"Juggling"}}',  # refused by the rules
    "bad": '{"kind":"test","params":{"ability":"juggling"}}',  # refused by d20_dr
}


def _providers(text: str) -> Providers:
    usage = Usage(0, 0, 0)
    brute = {"kind": "character", "label": "brute"}
    create = {"op": "create", "target": "brute", "path": "", "value": brute}
    scene = {"came_along": [], "arrived": ["brute"]}
    extracted = {"deltas": [create], "scene": scene} if text == "look" else {"deltas": []}
    return Providers(
        FakeProvider([Completion(INTENTS.get(text, "{}"), usage)]),
        FakeProvider([Completion("The brute swings.", usage)]),
        FakeProvider([Completion(json.dumps(extracted), usage)]),
    )


def _fight(path: Path) -> dict | None:
    with MemoryStore(path) as store:
        return store.load_campaign()[3].fight


def test_a_refused_action_leaves_the_fight_as_it_was(tmp_path: Path) -> None:
    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    path = tmp_path / "c.sqlite3"
    session = CampaignSession.create(
        path, "d20", "Wren", 4, providers_factory=_providers, rules_pack="sample", data_dir=data
    )
    session.play_turn("look")
    session.play_turn("fight")
    before = session._state.fight
    assert before is not None

    refused = session.play_turn("juggle")
    assert refused.intent_error
    after = session._state.fight
    assert after is not None
    # Same round, cards and hero's turn. Foes whose card comes first still act (D-041).
    for key in ("round", "cards"):
        assert after.get(key) == before.get(key)
    assert "player" not in after.get("acted", [])
    assert not (after.get("turn") or {}).get("action")  # the hero has not acted yet
    assert session.turn_of() == "player"

    session.play_turn("wait")  # names no foes: the brute is still up, so the fight goes on
    assert session._state.fight is not None


def test_an_upkeep_result_does_not_turn_a_refusal_into_an_action(tmp_path: Path) -> None:
    """Upkeep that reports something (a dawn, a death roll) on a refused turn must not
    count as the action: the foes don't take a round and the fight doesn't end."""
    from aigm.ruleset import Resolution

    sample = SAMPLE.parent / "d20_dr-sample"
    data = tmp_path / "data"
    shutil.copytree(sample, data / "rules" / sample.name)
    session = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "d20_dr",
        "Wren",
        4,
        providers_factory=_providers,
        rules_pack=sample.name,
        data_dir=data,
        build=True,
    )
    session.create_step("player", "roll_rest")
    session.create_step("player", "finish")
    session.play_turn("look")
    session.play_turn("fight")
    before = session._state.fight
    assert before is not None
    session.ruleset.upkeep = lambda state, dice: Resolution(True, "", [], {"notes": ["Dawn."]})

    assert session.play_turn("bad").intent_error
    assert session._state.fight == before


def test_the_extractor_cannot_walk_the_party_out_of_a_fight(tmp_path: Path) -> None:
    """#821: a foe in reach holds the party; a move the narration reports is refused."""
    told: list[Providers] = []

    def providers(text: str) -> Providers:
        if text != "run":
            told.append(_providers(text))
            return told[-1]
        usage = Usage(0, 0, 0)
        mill = {"kind": "place", "name": "Old Mill"}
        extracted = {
            "deltas": [{"op": "create", "target": "mill", "path": "", "value": mill}],
            "scene": {"location": "mill", "came_along": []},
        }
        return Providers(
            FakeProvider([Completion('{"kind":"freeform"}', usage)]),
            FakeProvider([Completion("You run for the mill.", usage)]),
            FakeProvider([Completion(json.dumps(extracted), usage)]),
        )

    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    session = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "d20",
        "Wren",
        4,
        providers_factory=providers,
        rules_pack="sample",
        data_dir=data,
    )
    session.play_turn("look")
    session.play_turn("fight")
    where = session._state.scene.location

    session.play_turn("run")
    assert session._state.scene.location == where
    assert "brute" in session._state.scene.present
    assert session._state.fight is not None
    # The story said she ran: the next turn's narrator is told why she didn't (#867).
    with MemoryStore(tmp_path / "c.sqlite3") as store:
        (last,) = store.recent_events(1)
    assert len(last.refused) == 1
    assert last.refused[0].startswith("brute is still within reach in the fight")
    assert "evade roll" in last.refused[0]

    session.play_turn("wait")
    brief = told[-1].narrator.calls[-1].messages[-1]["content"]
    assert "did not allow, so it did not happen: brute is still within reach" in brief


def test_a_typed_flight_moves_away_with_the_evade_roll(tmp_path: Path) -> None:
    """#837: "I turn and run" in melee is moving away from the foes, with its evade roll
    (D-035), whatever kind the intent model picked; with no foe in reach, nothing changes."""
    flights = {
        "run": '{"kind":"freeform","foes":[],"leaves_fight":true}',
        "walk off": '{"kind":"travel","params":{"to":"the lane","km":1,"terrain":"open"},'
        '"foes":[],"leaves_fight":true}',
    }

    def providers(text: str) -> Providers:
        usage = Usage(0, 0, 0)
        if text not in flights:
            return _providers(text)
        return Providers(
            FakeProvider([Completion(flights[text], usage)]),
            FakeProvider([Completion("You run.", usage)]),
            FakeProvider([Completion('{"deltas":[]}', usage)]),
        )

    for n, text in enumerate(flights):  # each in a fight of its own, the foe in reach
        data = tmp_path / f"data{n}"
        shutil.copytree(SAMPLE, data / "rules" / "sample")
        session = CampaignSession.create(
            tmp_path / f"c{n}.sqlite3",
            "d20",
            "Wren",
            4,
            providers_factory=providers,
            rules_pack="sample",
            data_dir=data,
        )
        session.play_turn("look")
        session.play_turn("fight")
        view = session.play_turn(text)
        assert view.intent_error is None
        assert session._latest.action is not None and session._latest.action.kind == "move"
        assert any("evad" in (roll.label or "").lower() for roll in view.rolls)
        assert view.outcome and "moves away from the foes" in view.outcome


def test_leaving_a_fight_is_asked_only_in_a_fight() -> None:
    """The flight answer is required while it is offered, and offered only in a fight."""
    from aigm.pipeline.intent import LEAVES, LEAVES_SCHEMA, _intent_schema

    assert LEAVES in _intent_schema(extra=LEAVES_SCHEMA)["required"]
    assert LEAVES not in _intent_schema()["properties"]


def test_a_typed_attack_ends_the_turn_so_the_next_one_is_not_refused(tmp_path: Path) -> None:
    """#878, D-226: typed play has no End-turn button, so a typed attack ends the hero's
    turn and the round goes on; the next typed attack is the next round's action."""

    def providers(text: str) -> Providers:
        if text != "hit":
            return _providers(text)
        usage = Usage(0, 0, 0)
        return Providers(
            FakeProvider([Completion('{"kind":"attack","params":{"target":"brute"}}', usage)]),
            FakeProvider([Completion("You swing.", usage)]),
            FakeProvider([Completion('{"deltas":[]}', usage)]),
        )

    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    session = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "d20",
        "Wren",
        4,
        providers_factory=providers,
        rules_pack="sample",
        data_dir=data,
    )
    session.play_turn("look")
    session.play_turn("fight")
    first = session.play_turn("hit")
    assert first.intent_error is None
    assert (session._state.fight or {}).get("turn") is None  # no turn left going on
    second = session.play_turn("hit")
    assert second.intent_error is None
    assert "already used their action" not in (second.outcome or "")
    assert session._latest.action is not None and session._latest.action.kind == "attack"


def test_a_flight_out_of_reach_ends_the_fight_and_the_party_leaves(tmp_path: Path) -> None:
    """#876, D-227: a typed flight that leaves the party out of every foe's reach gets it
    away. The fight ends there, so the move the story tells is not held by the foe."""

    def providers(text: str) -> Providers:
        if text != "run":
            return _providers(text)
        usage = Usage(0, 0, 0)
        mill = {"kind": "place", "name": "Old Mill"}
        extracted = {
            "deltas": [{"op": "create", "target": "mill", "path": "", "value": mill}],
            "scene": {"location": "mill", "came_along": []},
        }
        return Providers(
            FakeProvider([Completion('{"kind":"freeform","foes":[],"leaves_fight":true}', usage)]),
            FakeProvider([Completion("You run for the mill.", usage)]),
            FakeProvider([Completion(json.dumps(extracted), usage)]),
        )

    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    session = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "d20",
        "Wren",
        4,
        providers_factory=providers,
        rules_pack="sample",
        data_dir=data,
    )
    session.play_turn("look")
    session.play_turn("fight")
    view = session.play_turn("run")
    assert view.outcome and "gets away" in view.outcome
    assert "out of every foe's reach and away" in view.outcome
    assert session._state.fight is None
    assert session._state.scene.location == "mill"
    assert "brute" not in session._state.scene.present


@pytest.mark.parametrize("to", ["reedcross", None])
def test_a_flight_toward_a_far_place_goes_on_as_the_journey(tmp_path: Path, to: str | None) -> None:
    """#922, D-227: "I run for the ferry and cross" is the getaway, then the journey, on the
    same turn; a flight with nowhere named ends at the getaway."""
    trip = {"to": to, "km": 3, "terrain": "open", "reason": "over the river"}
    params = trip if to else {"terrain": "road"}
    intent = {"kind": "travel", "params": params, "foes": [], "leaves_fight": True}
    told: list[Providers] = []

    def providers(text: str) -> Providers:
        if text != "run":
            return _providers(text)
        usage = Usage(0, 0, 0)
        told.append(
            Providers(
                FakeProvider([Completion(json.dumps(intent), usage)]),
                FakeProvider([Completion("You run, and cross the river.", usage)]),
                FakeProvider([Completion('{"deltas":[]}', usage)]),
            )
        )
        return told[-1]

    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    town = SAMPLE.parents[1] / "settings" / "brackenreach"
    shutil.copytree(town, data / "settings" / "brackenreach")
    path = tmp_path / "c.sqlite3"
    session = CampaignSession.create(
        path,
        "d20",
        "Wren",
        4,
        providers_factory=providers,
        rules_pack="sample",
        setting_id="brackenreach",
        data_dir=data,
    )
    session.play_turn("look")
    session.play_turn("fight")
    clock = session._state.clock
    view = session.play_turn("run")
    assert session._state.fight is None
    assert view.outcome and "gets away" in view.outcome
    brief = told[-1].narrator.calls[-1].messages[-1]["content"]
    assert "by name, never" not in brief.split("## Resolution brief")[1]
    if to is None:
        assert session._state.scene.location == "alderbank" and session._state.clock == clock
        return
    assert session._state.scene.location == "reedcross" and session._state.clock > clock
    assert "brute" not in session._state.scene.present
    assert "They reach Reedcross" in brief and "They reach Reedcross" in view.outcome
    # The trip's own pathfinding roll has its card too (Codex on PR 925).
    assert view.cards[-1].title == "Tracking" and view.cards[-1].dice
    # The saved turn holds the whole trip, so a reopened campaign stands in the same place.
    reopened = CampaignSession.open(path, providers_factory=providers, data_dir=data)
    assert reopened._state.scene.location == "reedcross"
    assert reopened._state.clock == session._state.clock
    assert reopened.history()[-1].cards == view.cards
