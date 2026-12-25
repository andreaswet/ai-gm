"""Bonds between player characters (issue #400, D-102, D-104)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aigm.core import Entity, GameState, Scene
from aigm.dice import Dice, Roll
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers
from aigm.pipeline.bonds import (
    BOND_SCENE,
    BONDS,
    LEVELS,
    acts_asked,
    bond_deltas,
    bond_scene,
    bonds_brief,
    new_bond,
    set_bond,
)
from aigm.pipeline.extraction import check_extracted
from aigm.pipeline.relations import price, step
from aigm.pipeline.turn import extractor_tool
from aigm.ruleset import Action, StateDelta
from aigm.rulesets.d20 import D20
from aigm.rulesets.d20.pack import load_rules_pack
from aigm.session import CampaignSession

USAGE = Usage(0, 0, 0.0)
SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"


class Scripted(Dice):
    def __init__(self, *results: int) -> None:
        super().__init__(0)
        self._results = list(results)

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        rolled = tuple(self._results.pop(0) for _ in range(count))
        self.log.append(Roll(label, sides, rolled))
        return rolled


def _party(*present: str, **bonds: dict) -> GameState:
    state = GameState(scene=Scene("inn", list(present)))
    for pc, name in (("kara", "Kara Vell"), ("bren", "Bren"), ("ola", "Ola")):
        state.add(
            Entity(pc, "character", {"name": name, **({BONDS: bonds[pc]} if pc in bonds else {})})
        )
    state.party = ["kara", "bren", "ola"]
    return state


def test_a_bond_act_is_priced_like_an_npc_relationship() -> None:
    state = _party("kara", "bren", bren={"kara": new_bond("She owes me", 15)})
    report = {
        "bond_acts": [
            {"by": "kara", "toward": "bren", "kind": "real help", "witness": "seen"},
            {"by": "kara", "toward": "bren", "kind": "real harm", "witness": "seen"},
            {"by": "bren", "toward": "kara", "kind": "small harm", "witness": "heard"},
            {"by": "ola", "toward": "kara", "kind": "small help", "witness": "seen"},
            {"by": "kara", "toward": "kara", "kind": "small help", "witness": "seen"},
            {"by": "bren", "toward": "kara", "kind": "hug", "witness": "seen"},
        ]
    }
    deltas, bad = bond_deltas(report, state, state.party, 7)
    after = {d.target: d.value for d in deltas}
    expected = price(new_bond("She owes me", 15), "real help", "seen")[1]
    assert after["bren"]["kara"]["score"] == expected["score"] == 21
    assert after["bren"]["kara"]["line"] == "She owes me"
    assert after["bren"]["kara"]["changed"] == 7  # Neutral to Warm
    assert after["kara"]["bren"]["score"] == price(new_bond(), "small harm", "heard")[1]["score"]
    assert "changed" not in after["kara"]["bren"]  # still Neutral
    assert len(bad) == 4  # a second act on the pair, Ola absent, oneself, a bad kind


def test_betrayal_drops_a_bond_through_neutral() -> None:
    state = _party("kara", "bren")
    report = {
        "bond_acts": [{"by": "kara", "toward": "bren", "kind": "betrayal", "witness": "seen"}]
    }
    (delta,), _ = bond_deltas(report, state, state.party, 3)
    assert step(delta.value["kara"]["score"]) == "Hostile"


def test_bonds_reach_the_brief_only_when_both_are_here() -> None:
    bonds = {"kara": {"bren": new_bond("We deserted together", 30)}}
    together = _party("kara", "bren", **bonds)
    assert "Kara Vell toward Bren: Warm" in bonds_brief(together, together.party)
    assert "We deserted together" in bonds_brief(together, together.party)
    apart = _party("kara", "ola", **bonds)
    assert bonds_brief(apart, apart.party) == ""


def test_the_bond_field_is_asked_only_when_another_pc_here_is_named() -> None:
    state = _party("kara", "bren")
    assert acts_asked(state, state.party, "kara", "Kara hands Bren the rope")
    assert acts_asked(state, state.party, "bren", "I give kara my cloak")
    assert not acts_asked(state, state.party, "kara", "Kara climbs the wall")
    alone = _party("kara", "ola")
    assert not acts_asked(alone, alone.party, "kara", "Kara waves to Bren")


def test_the_player_sets_a_level_and_line_and_code_only_fields_stay_code_only() -> None:
    state = _party("kara", "bren")
    delta = set_bond(state, "kara", "bren", "Friendly", "Bren pulled me from the river")
    bond = delta.value["bren"]
    assert step(bond["score"]) == "Friendly" and bond["score"] == LEVELS["Friendly"]
    with pytest.raises(ValueError):
        set_bond(state, "kara", "bren", "Smitten", "")
    with pytest.raises(ValueError):
        set_bond(state, "kara", "bren", "Warm", "word " * 26)
    for path in (BONDS, BOND_SCENE):
        assert check_extracted(StateDelta("set", "kara", path, {}), state, state.party, "")


def test_a_bond_scene_comes_at_most_once_a_session() -> None:
    state = _party("kara", "bren", kara={"bren": new_bond()})
    assert bond_scene(state, state.party, None, Scripted()) == ("", [])  # no sessions
    assert bond_scene(state, state.party, 2, Scripted(4)) == ("", [])
    text, marks = bond_scene(state, state.party, 2, Scripted(1))
    assert "tests one of these bonds" in text
    assert {(d.target, d.value) for d in marks} == {(pc, 2) for pc in state.party}
    state.entities["ola"].attrs[BOND_SCENE] = 2
    assert bond_scene(state, state.party, 2, Scripted(1)) == ("", [])  # already this session


# A whole turn, with fake models.

HANDS = {
    "deltas": [],
    "scene": {"came_along": []},
    "bond_acts": [{"by": "player", "toward": "pc2", "kind": "real help", "witness": "seen"}],
}


def script(text: str) -> Providers:
    out = HANDS if "Bram" in text else {"deltas": [], "scene": {"came_along": []}}
    return Providers(
        FakeProvider([Completion('{"kind":"freeform","foes":[]}', USAGE)]),
        FakeProvider([Completion("Rope creaks.", USAGE)]),
        FakeProvider([Completion(json.dumps(out), USAGE)]),
    )


class Recording:
    def __init__(self) -> None:
        self.made: list[Providers] = []

    def __call__(self, text: str) -> Providers:
        self.made.append(script(text))
        return self.made[-1]


def test_a_turn_moves_the_bond_and_solo_turns_cost_the_same(tmp_path: Path) -> None:
    calls = Recording()
    session = CampaignSession.create(
        tmp_path / "c.sqlite3", "simple_d6", "Ash", 3, providers_factory=calls, more_names=["Bram"]
    )
    session.set_bond("pc2", "player", "Warm", "Ash owes me a horse")
    session.play_turn("Ash hands Bram the rope")
    extractor = calls.made[-1].extractor.calls[0]
    assert "bond_acts" in extractor.json_schema["properties"]
    assert "Acts between player characters" in extractor.messages[-1]["content"]
    narrator = calls.made[-1].narrator.calls[0].messages[-1]["content"]
    assert "Bram toward Ash: Warm" in narrator and "Ash owes me a horse" in narrator
    bond = session._state.entities["pc2"].attrs[BONDS]["player"]
    assert bond["score"] == price(new_bond("", LEVELS["Warm"]), "real help", "seen")[1]["score"]

    session._state.scene.present.remove("pc2")  # Bram steps out
    session.play_turn("Ash climbs the wall")
    extractor = calls.made[-1].extractor.calls[0]
    assert extractor.json_schema == extractor_tool({})  # the same tool every turn (D-150)
    assert "Fields open this turn\n" in extractor.messages[-1]["content"]
    assert extractor.messages[-1]["content"].endswith("- none")
    narrator = calls.made[-1].narrator.calls[0].messages[-1]["content"]
    assert "Bonds between" not in narrator and "Ash owes me" not in narrator


def test_a_sheet_change_after_the_start_is_a_turn_that_reopens_and_undoes(
    tmp_path: Path,
) -> None:
    path = tmp_path / "c.sqlite3"
    session = CampaignSession.create(
        path, "simple_d6", "Ash", 3, providers_factory=script, more_names=["Bram"]
    )
    session.play_turn("I look around")
    session.set_bond("player", "pc2", "Wary", "He sold my sword")
    assert session._state.turn == 2
    rows = {(pc, o): (lvl, line) for pc, o, _, lvl, line in session.summary().bonds}
    assert rows[("player", "pc2")] == ("Wary", "He sold my sword")
    assert rows[("pc2", "player")] == ("Neutral", "")
    again = CampaignSession.open(path, providers_factory=script)
    assert again._state.entities["player"].attrs[BONDS]["pc2"]["line"] == "He sold my sword"
    again.undo_turn()
    assert BONDS not in again._state.entities["player"].attrs
    with MemoryStore(path) as store:
        assert len(list(store.iter_events())) == 1


def test_the_ai_suggests_a_line_of_at_most_25_words(tmp_path: Path) -> None:
    long = " ".join(["word"] * 40)

    def suggest(text: str) -> Providers:
        return Providers(
            FakeProvider([Completion(f'"{long}"', USAGE)]), FakeProvider(), FakeProvider()
        )

    session = CampaignSession.create(
        tmp_path / "c.sqlite3", "simple_d6", "Ash", 3, providers_factory=suggest, more_names=["B"]
    )
    assert session.suggest_bond("player", "pc2") == " ".join(["word"] * 25)


# The sixth session-end question (house rule, D-102).

RULES = D20(load_rules_pack(SAMPLE))


def test_a_changed_bond_gives_both_pcs_a_mark_at_session_end() -> None:
    def pc(name: str, **more: object) -> dict:
        sheet = RULES.new_character({"name": name})
        return {"kind": "character", **sheet, "session": {"n": 1, "since": 0}, **more}

    changed = {**new_bond("", 30), "changed": 4}
    state = GameState.from_json(
        {
            "turn": 9,
            "party": ["kara", "bren", "ola"],
            "scene": {"present": ["kara", "bren", "ola"]},
            "entities": {
                "kara": pc("Kara", bonds={"bren": changed}),
                "bren": pc("Bren"),
                "ola": pc("Ola", bonds={"kara": {**new_bond(), "changed": None}}),
            },
        }
    ).to_json()
    params = {"obstacle": [], "gave_in": [], "overcame": [], "reason": "a long road"}
    result = RULES.resolve(Action("end_session", "kara", params), state, Dice(1))
    rows = {row["id"]: row for row in result.details["session_end"]["rows"]}
    bond_yes = "a bond with another player character changed"
    assert bond_yes in rows["kara"]["yes"] and bond_yes in rows["bren"]["yes"]
    assert bond_yes not in rows["ola"]["yes"]
    assert rows["kara"]["marks"] == rows["ola"]["marks"] + 1
    assert RULES.session_of("kara", state) == 1
