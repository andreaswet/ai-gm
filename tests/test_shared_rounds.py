"""Shared party rounds (D-043, D-044): every player character present and every foe has a
card, and a round is everyone taking one turn in card order. The game stops at each player
character's card for the player's order; foes act between."""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

import pytest
from test_d20 import ScriptedDice

from aigm.dice import Dice
from aigm.memory import MemoryStore
from aigm.pipeline import TurnPrompts, replay
from aigm.ruleset import Action, Foe, IntentError, Resolution
from aigm.rulesets.d20 import _action_lines, _attack_line, with_rules_pack
from aigm.rulesets.d20 import fight as fights
from aigm.session import CampaignSession, TurnView, WaitingView, fake_providers

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
ORC = {"kind": "character", "name": "Orc", "hp": 30, "max_hp": 30, "attack": 19, "damage": 4}
PCS = ["player", "pc2", "pc3"]
# Orc, Bram, Early, Wren, Cara: two player characters have foes before them, one has none.
CARDS = {"orc": 1, "pc2": 2, "orc2": 3, "player": 4, "pc3": 5}


def _session(tmp_path: Path, fight: bool = True) -> CampaignSession:
    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    path = data / "party.sqlite3"
    CampaignSession.create(
        path, "d20", "Wren", 5, providers_factory=fake_providers, rules_pack="sample",
        data_dir=data, more_names=("Bram", "Cara"),
    )  # fmt: skip
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        for pc in PCS:
            state["entities"][pc].update(hp=40, max_hp=40)
        state["entities"]["orc"] = ORC
        state["entities"]["orc2"] = {**ORC, "name": "Early"}
        state["scene"]["present"] += ["orc", "orc2"]
        if fight:
            started = fights.join(None, [*PCS, "orc", "orc2"], PCS, Dice(1))
            state["fight"] = {**started, "cards": dict(CARDS)}
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    return CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)


def _settle(view: TurnView | WaitingView, session: CampaignSession) -> TurnView:
    while isinstance(view, WaitingView):
        view = session.choose(None)
    return view


def _labels(view: TurnView) -> list[str]:
    return [roll.label for roll in view.rolls]


def _fight(session: CampaignSession) -> dict:
    return session._state.fight  # noqa: SLF001


def test_everyone_acts_once_a_round_in_card_order(tmp_path: Path) -> None:
    session = _session(tmp_path)
    seen: list[str] = []
    attacks: list[str] = []
    for _ in range(3):
        who = session.turn_of()
        assert who is not None
        seen.append(who)
        view = _settle(session.press_turn("hold"), session)
        attacks += [label for label in _labels(view) if label.endswith(" attack")]
    assert seen == ["pc2", "player", "pc3"]  # the player characters, in card order
    assert attacks == ["Orc attack", "Early attack"]  # each foe once, in card order
    fight = _fight(session)
    assert fight["round"] == 2 and fight["acted"] == [] and fight["log"] == []
    assert sorted(fight["cards"]) == sorted([*PCS, "orc", "orc2"])  # all five drew again
    assert session.turn_of() in PCS


def test_the_round_log_shows_the_round_so_far(tmp_path: Path) -> None:
    session = _session(tmp_path)
    _settle(session.press_turn("hold"), session)  # Bram, with the orcs on either side
    panel = session.panel()
    assert panel is not None
    log = list(panel.log)
    assert log[1] == "Bram holds back and watches"
    assert log[0].startswith("Orc ") and log[2].startswith("Early ")
    assert any("has acted" in row.detail for row in panel.rows)


def test_the_character_whose_turn_it_is_acts_whoever_the_player_picks(tmp_path: Path) -> None:
    session = _session(tmp_path)
    assert session.panel() is not None and session.turn_of() == "pc2"
    with pytest.raises(IntentError, match="Bram's turn"):
        session.press_turn("hold", actor="player")


def test_a_character_who_has_acted_cant_parry_later_in_the_round(tmp_path: Path) -> None:
    session = _session(tmp_path)
    view = session.press_turn("hold")
    pauses = []
    while isinstance(view, WaitingView):
        pauses.append([c.id for c in view.choices if c.enabled])
        view = session.choose(None)
    assert len(pauses) == 2  # both orcs hit Bram with this seed
    assert "parry" in pauses[0]  # the orc before Bram's card: Bram still has his turn
    assert pauses[1] == ["take"]  # the one after: Bram has acted, so only Take it (issue #619)


def test_a_character_who_has_acted_cant_help() -> None:
    ruleset = with_rules_pack(SAMPLE)
    pc = {"kind": "character", **ruleset.new_character({"name": "Wren"})}
    state = {
        "entities": {"p": pc, "q": {**pc, "name": "Bram"}},
        "scene": {"location": None, "present": ["p", "q"], "summary": ""},
        "party": ["p", "q"],
        "fight": {"round": 1, "pcs": ["p", "q"], "fighters": ["p", "q"], "acted": ["q"]},
    }
    action = Action("test", "p", {"skill": "Climbing", "helper": "q"})
    with pytest.raises(IntentError, match="Bram has already used their action"):
        ruleset.resolve(action, state, Dice(1))


def test_wait_swaps_with_a_later_character(tmp_path: Path) -> None:
    session = _session(tmp_path)
    panel = session.panel()
    assert panel is not None
    (wait,) = [b for b in panel.buttons if b.id == "wait"]
    assert ("pc3", "Cara") in wait.options and ("player", "Wren") in wait.options
    _settle(session.press_turn("wait", "pc3"), session)
    fight = _fight(session)
    assert fight["cards"]["pc3"] == 2 and fight["cards"]["pc2"] == 5
    assert fight["waited"] == ["pc2"] and "pc2" not in fight["acted"]
    assert session.turn_of() == "pc3"  # Cara now has Bram's card
    panel = session.panel()
    assert panel is not None
    (wait,) = [b for b in panel.buttons if b.id == "wait"]
    assert "pc2" not in dict(wait.options)  # someone who waited can't be swapped with


def test_each_turn_replays_from_its_seed(tmp_path: Path) -> None:
    session = _session(tmp_path)
    for _ in range(3):
        _settle(session.press_turn("hold"), session)
    with MemoryStore(session.path) as store:
        events = list(store.iter_events())
        _, _, player, state = store.load_campaign()
    assert len(events) == 3
    with MemoryStore(tmp_path / "scratch.sqlite3") as scratch:
        for event in events:
            again = replay(
                event, state, ruleset=session.ruleset, memory=scratch,
                prompts=TurnPrompts.load(), player_id=player,
            )  # fmt: skip
            assert again.event.rolls == event.rolls
            assert again.event.resolution == event.resolution
            state = again.state


def test_a_fight_starts_with_a_card_for_every_character_present(tmp_path: Path) -> None:
    session = _session(tmp_path, fight=False)
    assert session.turn_of() is None  # no fight: the player picks who acts
    ruleset = session.ruleset
    state = session._state.to_json()  # noqa: SLF001
    action = Action("hold", "player", foes=(Foe("orc"),))
    result = ruleset.resolve_attacks(action, None, state, Dice(3), "before")
    (fight,) = [d.value for d in result.deltas if d.target == "@fight"]
    assert sorted(fight["cards"]) == sorted([*PCS, "orc"])


def test_a_character_who_helped_can_only_hold_back_at_their_card(tmp_path: Path) -> None:
    session = _session(tmp_path)
    state = session._state.to_json()  # noqa: SLF001
    state["fight"]["reacted"] = ["pc2"]  # Bram helped someone earlier this round
    panel = session.ruleset.panel("pc2", state)
    assert panel is not None
    enabled = [b.id for b in panel.buttons if b.enabled]
    assert enabled == ["hold"]


def test_the_round_ends_when_the_waiting_character_is_killed() -> None:
    ruleset = with_rules_pack(SAMPLE)
    pc = {"kind": "character", **ruleset.new_character({"name": "Wren"})}
    state = {
        "entities": {"p": {**pc, "hp": 1, "max_hp": 2}, "q": {**pc, "name": "Bram"}, "orc": ORC},
        "scene": {"location": None, "present": ["p", "q", "orc"], "summary": ""},
        "party": ["p", "q"],
        "fight": {
            "round": 1, "pcs": ["p", "q"], "fighters": ["p", "q", "orc"], "joining": [],
            "cards": {"q": 1, "orc": 2, "p": 3}, "acted": ["q"], "waited": ["p"],
        },
    }  # fmt: skip
    waited = Resolution(True, "Wren waits and lets Orc go first", [], {"wait": "orc"})
    action = Action("wait", "p", {"with": "orc"}, (Foe("orc"),))
    result = ruleset.resolve_attacks(action, waited, state, ScriptedDice(5, 4))
    assert any(d.target == "p" and d.path == "dead" and d.value for d in result.deltas)
    (fight,) = [d.value for d in result.deltas if d.target == "@fight"]
    assert fight["round"] == 2  # nobody is left to take a turn: a new round
    assert any(d.target == "@clock" for d in result.deltas)


def test_the_log_takes_an_attack_from_its_final_record() -> None:
    attack = {"name": "Wren", "target": "Orc", "hit": True, "damage": 7}
    free = {"name": "Wren", "target": "Imp", "hit": True, "damage": 7}
    details = {"attack": attack, "free_attack": free}
    resolution = Resolution(True, "Wren hits Orc for 13 damage", [], details)
    lines = ["Wren hits Orc for 7 damage", "Wren hits Imp for 7 damage"]
    assert _action_lines(resolution, "Wren") == lines


def test_the_log_has_free_attacks_on_a_move_and_death_rolls() -> None:
    free = [{"name": "Orc", "hit": True, "damage": 1}]
    deaths = [{"name": "Bram", "success": False, "outcome": "dead"}]
    moved = Resolution(True, "Wren moves away", [], {"free": free, "deaths": deaths})
    assert _action_lines(moved, "Wren") == [
        "Wren moves away",
        "Orc hits Wren for 1 damage",
        "Bram fails a death roll and dies",
    ]


def test_a_foe_whose_target_falls_goes_for_another_character() -> None:
    ruleset = with_rules_pack(SAMPLE)
    pc = {"kind": "character", **ruleset.new_character({"name": "Bram"})}
    state = {
        "entities": {
            "q": {**pc, "hp": 1, "max_hp": 2}, "p": {**pc, "name": "Wren"},
            "orc": ORC, "orc2": {**ORC, "name": "Early"},
        },
        "scene": {"location": None, "present": ["p", "q", "orc", "orc2"], "summary": ""},
        "party": ["p", "q"],
        "fight": {
            "round": 1, "pcs": ["p", "q"], "fighters": ["p", "q", "orc", "orc2"], "joining": [],
            "cards": {"orc": 1, "orc2": 2, "q": 3, "p": 4}, "acted": [],
        },
    }  # fmt: skip
    action = Action("hold", "q", foes=(Foe("orc"), Foe("orc2")))
    picks = {"targets": [{"foe": "orc", "target": "q", "phase": "before"}]}
    stub = Resolution(True, "", [], picks)
    result = ruleset.resolve_attacks(action, stub, state, ScriptedDice(5, 4), "before")
    assert any(d.target == "q" and d.path == "dead" and d.value for d in result.deltas)
    assert [row["target"] for row in result.details["attacks"]] == ["Bram", "Wren"]
    (fight,) = [d.value for d in result.deltas if d.target == "@fight"]
    assert fight["acted"] == ["orc", "orc2"]


def test_a_parry_counterattack_is_in_the_log() -> None:
    row = {"name": "Orc", "hit": False, "damage": 0, "defence": "parry", "defended": True}
    line = _attack_line({**row, "counter": 7}, "Wren")
    assert line == "Orc attacks Wren, who stops it with a parry and strikes back for 7 damage"


def test_a_fight_won_before_every_character_acts_still_counts_its_round() -> None:
    ruleset = with_rules_pack(SAMPLE)
    pc = {"kind": "character", **ruleset.new_character({"name": "Wren"})}
    state = {
        "entities": {"p": pc, "q": {**pc, "name": "Bram"}, "orc": {**ORC, "hp": 0}},
        "scene": {"location": None, "present": ["p", "q", "orc"], "summary": ""},
        "party": ["p", "q"],
        "fight": {
            "round": 1, "pcs": ["p", "q"], "fighters": ["p", "q", "orc"], "joining": [],
            "cards": {"p": 1, "orc": 2, "q": 3}, "acted": [],
        },
    }  # fmt: skip
    action = Action("hold", "p", foes=(Foe("orc"),))
    result = ruleset.resolve_attacks(action, Resolution(True, ""), state, Dice(1))
    assert result.details["outcome"] == "won"
    assert [d.value for d in result.deltas if d.target == "@clock"] == [1]


def _picking(target: str, spy: list):  # noqa: ANN202
    """Offline providers whose AI as GM sends every foe at ``target`` (D-045)."""
    from aigm.llm import Completion, FakeProvider, Usage

    def factory(line: str):  # noqa: ANN202
        base = fake_providers(line)
        usage = Usage(0, 0, 0.0)
        intent = FakeProvider([Completion(f'{{"target": "{target}"}}', usage)] * 10)
        spy.append(intent)
        return type(base)(intent, base.narrator, base.extractor)

    return factory


def _picking_session(tmp_path: Path, target: str, spy: list) -> CampaignSession:
    _session(tmp_path)
    data = tmp_path / "data"
    return CampaignSession.open(
        data / "party.sqlite3", providers_factory=_picking(target, spy), data_dir=data
    )


def test_a_foe_can_go_for_another_character_who_then_defends(tmp_path: Path) -> None:
    spy: list = []
    session = _picking_session(tmp_path, "pc3", spy)
    view = session.press_turn("hold")  # Bram's turn; the AI sends the orcs at Cara
    assert isinstance(view, WaitingView) and view.defence
    hints = {c.id: c for c in view.choices}
    assert hints["parry"].enabled and "Orc goes for Cara" in hints["parry"].hint
    _settle(session.choose("parry"), session)
    fight = _fight(session)
    assert "pc3" in fight["reacted"]  # Cara's parry spent her turn
    assert any("Cara" in line for line in fight["log"])


def test_the_ai_sees_the_round_so_far_when_it_picks(tmp_path: Path) -> None:
    spy: list = []
    session = _picking_session(tmp_path, "player", spy)
    _settle(session.press_turn("hold"), session)
    prompts = [call.messages[-1]["content"] for p in spy for call in p.calls]
    assert len(prompts) == 2  # one pick for each orc
    assert "Bram holds back and watches" in prompts[1]  # Early's pick comes after Bram's turn
    assert "pc3: Cara" in prompts[0] and "pc2: Bram" in prompts[0]


def test_a_turn_with_picks_replays_from_its_seed(tmp_path: Path) -> None:
    spy: list = []
    session = _picking_session(tmp_path, "pc3", spy)
    _settle(session.press_turn("hold"), session)
    with MemoryStore(session.path) as store:
        (event,) = store.iter_events()
        _, _, player, state = store.load_campaign()
    assert [t["target"] for t in event.resolution.details["targets"]] == ["pc3", "pc3"]
    with MemoryStore(tmp_path / "scratch.sqlite3") as scratch:
        again = replay(
            event, state, ruleset=session.ruleset, memory=scratch,
            prompts=TurnPrompts.load(), player_id=player,
        )  # fmt: skip
    assert again.event.rolls == event.rolls and again.event.resolution == event.resolution


def test_any_character_felled_before_the_action_waits_for_their_first_death_roll() -> None:
    ruleset = with_rules_pack(SAMPLE)
    pc = {"kind": "character", **ruleset.new_character({"name": "Wren"})}
    state = {
        "entities": {"p": pc, "q": {**pc, "name": "Ash", "hp": 1}, "orc": ORC},
        "scene": {"location": None, "present": ["p", "q", "orc"], "summary": ""},
        "party": ["p", "q"],
        "fight": {
            "round": 1, "pcs": ["p", "q"], "fighters": ["p", "q", "orc"], "joining": [],
            "cards": {"orc": 1, "p": 2, "q": 3}, "acted": [],
        },
    }  # fmt: skip
    picks = {"targets": [{"foe": "orc", "target": "q", "phase": "before"}]}
    action = Action("hold", "p", foes=(Foe("orc"),))
    stub = Resolution(True, "", [], picks)
    result = ruleset.resolve_attacks(action, stub, state, ScriptedDice(5, 4), "before")
    (death,) = [d.value for d in result.deltas if d.target == "q" and d.path == "death"]
    assert death["fresh"] is True


def _apply_fight(state: dict, result: Resolution) -> dict:
    for d in result.deltas:
        if d.target == "@fight":
            state = {**state, "fight": d.value}
        elif d.target in state["entities"] and d.path:
            state["entities"][d.target][d.path] = d.value
    return state


def test_the_character_who_starts_a_fight_acts_on_their_own_card() -> None:
    ruleset = with_rules_pack(SAMPLE)
    pc = {"kind": "character", **ruleset.new_character({"name": "Wren"})}
    state = {
        "entities": {"p": pc, "q": {**pc, "name": "Bram"}, "orc": dict(ORC)},
        "scene": {"location": None, "present": ["p", "q", "orc"], "summary": ""},
        "party": ["p", "q"],
    }
    action = Action("attack", "p", {"target": "orc"}, (Foe("orc"),))
    # The cards: Wren 3, Bram 1, Orc 2.
    first = ruleset.resolve_attacks(action, None, state, ScriptedDice(3, 1, 1), "before")
    state = _apply_fight(state, first)
    assert state["fight"]["cards"] == {"p": 3, "q": 1, "orc": 2}
    assert not first.details.get("attacks")  # the orc's card comes after Bram's
    assert "Bram's card comes before Wren's" in (ruleset.cannot_act(action, state) or "")
    held = Resolution(True, "the fight begins, and Bram's card comes before Wren's")
    after = ruleset.resolve_attacks(action, held, state, Dice(1))
    state = _apply_fight(state, after)
    assert state["fight"]["acted"] == [] and state["fight"]["round"] == 1
    assert ruleset.turn_of(state) == "q"  # Bram first; Wren still has her turn this round


def test_common_foes_share_a_card() -> None:
    cards = fights.draw_cards(
        ["p", "g1", "g2", "g3", "boss"], ["p"], Dice(4), {"g1": "goblin", "g2": "goblin"}
    )
    assert cards["g1"] == cards["g2"]
    assert len({cards["p"], cards["g1"], cards["g3"], cards["boss"]}) == 4


def test_unnamed_foes_with_the_same_label_are_a_group() -> None:
    ruleset = with_rules_pack(SAMPLE)
    pc = {"kind": "character", **ruleset.new_character({"name": "Wren"})}
    gob = {"kind": "character", "label": "Goblin", "hp": 6, "max_hp": 6, "attack": 12, "damage": 4}
    state = {
        "entities": {"p": pc, "g1": dict(gob), "g2": dict(gob), "boss": {**gob, "name": "Grak"}},
        "scene": {"location": None, "present": ["p", "g1", "g2", "boss"], "summary": ""},
        "party": ["p"],
    }
    action = Action("hold", "p", foes=(Foe("g1"), Foe("g2"), Foe("boss")))
    result = ruleset.resolve_attacks(action, None, state, Dice(2), "before")
    (fight,) = [d.value for d in result.deltas if d.target == "@fight"]
    assert fight["groups"] == {"g1": "goblin", "g2": "goblin"}
    assert fight["cards"]["g1"] == fight["cards"]["g2"] != fight["cards"]["boss"]


def test_wait_with_a_group_moves_the_whole_group() -> None:
    ruleset = with_rules_pack(SAMPLE)
    pc = {"kind": "character", **ruleset.new_character({"name": "Wren"})}
    gob = {"kind": "character", "label": "Goblin", "hp": 6, "max_hp": 6, "attack": 12, "damage": 4}
    state = {
        "entities": {"p": pc, "g1": dict(gob), "g2": dict(gob)},
        "scene": {"location": None, "present": ["p", "g1", "g2"], "summary": ""},
        "party": ["p"],
        "fight": {
            "round": 1, "pcs": ["p"], "fighters": ["p", "g1", "g2"], "joining": [],
            "cards": {"p": 2, "g1": 7, "g2": 7}, "acted": [],
            "groups": {"g1": "goblin", "g2": "goblin"},
        },
    }  # fmt: skip
    panel = ruleset.panel("p", state)
    assert panel is not None
    (wait,) = [b for b in panel.buttons if b.id == "wait"]
    assert wait.options == (("g1", "Goblin and 1 more"),)
    result = ruleset.resolve(Action("wait", "p", {"with": "g1"}), state, Dice(1))
    (fight,) = [d.value for d in result.deltas]
    assert fight["cards"] == {"p": 7, "g1": 2, "g2": 2}
