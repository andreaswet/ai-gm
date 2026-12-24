"""Time, rests, harm and injury care in the pack-driven d20 ruleset (D-057)."""

from __future__ import annotations

import json
import shutil
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from aigm.core import CLOCK_TARGET, GameState
from aigm.dice import BACKGROUND, Dice, Roll
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPrompts, replay
from aigm.pipeline.turn import TurnPipeline, TurnResult, Waiting
from aigm.ruleset import JSON, Action, Foe, IntentError, Pick, RulesPackError, StateDelta
from aigm.rulesets.d20 import D20, DAY, SHIFT, STRETCH
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.pack import load_rules_pack
from aigm.session import CampaignSession, TurnView

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
PACK = load_rules_pack(SAMPLE)
RULES = D20(PACK)
REST = PACK.rest
assert REST is not None
USAGE = Usage(1, 1, 0)
PROMPTS = TurnPrompts.load()


def _shown(result: TurnResult) -> list[Roll]:
    """The turn's dice without the ones rolled out of the player's sight, such as weather."""
    return [r for r in result.event.rolls if not r.label.startswith(BACKGROUND)]


def _state(*, in_fight: bool = False, clock: int = 0, **sheet: object) -> GameState:
    entities = {
        "pc": {"kind": "character", **RULES.new_character({"name": "Wren"}), **sheet},
        "ash": {"kind": "character", **RULES.new_character({"name": "Ash"})},
        "foe": {
            "kind": "character",
            "name": "Rook",
            "hp": 30,
            "max_hp": 30,
            "attack": 1,
            "damage": 2,
            "creature": "monster",
        },
    }
    fight = None
    if in_fight:
        fight = {
            **fights.join(None, ["pc", "foe"], ["pc"], Dice(1)),
            "cards": {"pc": 1, "foe": 2},
        }
    return GameState.from_json(
        {
            "clock": clock,
            "scene": {"present": list(entities)},
            "entities": entities,
            "fight": fight,
        }
    )


def _providers(intent: JSON | None, *, extraction: list[JSON] | None = None) -> Providers:
    return Providers(
        FakeProvider([Completion(json.dumps(intent), USAGE)] if intent is not None else []),
        FakeProvider([Completion("Wren feels the day pass.", USAGE)]),
        FakeProvider([Completion(json.dumps({"deltas": extraction or []}), USAGE)]),
    )


def _replayed(
    state: GameState,
    seed: int,
    *,
    action: Action | None = None,
    intent: JSON | None = None,
    pick: Pick | None = None,
) -> TurnResult:
    with MemoryStore(":memory:") as store:
        loop = TurnPipeline(RULES, _providers(intent), store, PROMPTS, "pc")
        result = loop.start("Wren acts.", state, seed, pressed=action)
        if pick is not None:
            assert isinstance(result, Waiting)
            result = loop.resume(result, pick)
        while isinstance(result, Waiting):
            result = loop.resume(result, None)
    with MemoryStore(":memory:") as scratch:
        again = replay(
            result.event, state, ruleset=RULES, memory=scratch, prompts=PROMPTS, player_id="pc"
        )
    assert again.event == result.event
    assert again.state.to_json() == result.state.to_json()
    return result


@pytest.mark.parametrize(
    ("clock", "unit", "label"),
    [
        (0, "stretch", "Day 1, morning"),
        (SHIFT - STRETCH, "stretch", "Day 1, afternoon"),
        (SHIFT, "shift", "Day 1, evening"),
        (SHIFT * 2, "shift", "Day 1, night"),
        (DAY - STRETCH, "stretch", "Day 2, morning"),
    ],
)
def test_intent_advances_only_the_validated_time_and_names_the_shift(
    clock: int, unit: str, label: str
) -> None:
    result = _replayed(
        _state(clock=clock, fed=clock, slept={"at": clock}),  # no hunger or tiredness (#365)
        4,
        intent={
            "kind": "pass_time",
            "params": {"unit": unit, "reason": "the trail winds uphill"},
        },
    )
    duration = STRETCH if unit == "stretch" else SHIFT
    assert result.state.clock == clock + duration
    assert result.event.resolution.deltas == [StateDelta("add", CLOCK_TARGET, "", duration)]
    assert not _shown(result)
    assert label in RULES.narration_brief(result.event.resolution)


def test_timed_test_advances_on_failure_and_push_does_not_repeat_the_time() -> None:
    result = _replayed(
        _state(conditions=list(PACK.conditions)),
        1,
        intent={
            "kind": "test",
            "params": {
                "skill": "Climbing",
                "time": {"unit": "stretch", "reason": "the climb is long"},
            },
        },
        pick=Pick("push"),
    )
    assert result.state.clock == STRETCH
    assert result.event.resolution.success and "long" in result.event.resolution.summary
    assert result.event.resolution.deltas.count(StateDelta("add", CLOCK_TARGET, "", STRETCH)) == 1


@pytest.mark.parametrize(
    ("in_fight", "params"),
    [
        (False, {"unit": "day", "reason": "a long wait"}),
        (False, {"unit": 600, "reason": "a long wait"}),
        (False, {"unit": "shift", "reason": " "}),
        (True, {"unit": "stretch", "reason": "a long wait"}),
    ],
)
def test_invalid_time_proposals_roll_nothing(in_fight: bool, params: JSON) -> None:
    state = _state(in_fight=in_fight)
    dice = Dice(2)
    action = Action("test", "pc", {"skill": "Climbing", "time": params})
    with pytest.raises(IntentError):
        RULES.resolve(action, state.to_json(), dice)
    assert not dice.log and state.clock == 0


def test_a_hazard_uses_the_same_fall_and_death_rules() -> None:
    particulars = {"source": "fall", "reason": "the footbridge breaks"}
    result = _replayed(_state(hp=2), 2, intent={"kind": "hazard", "params": particulars})
    pc = result.state.entities["pc"].attrs
    assert pc["hp"] == 0 and pc["death"] == {"ok": 0, "fail": 0, "fresh": False}
    assert [r.sides for r in _shown(result)] == [5]
    assert result.state.clock == 0
    assert "starts making death rolls" in RULES.narration_brief(result.event.resolution)
    action = Action("hazard", "pc", particulars)
    again = RULES.resolve(action, result.state.to_json(), Dice(2))
    assert again.details["harm"][0]["what"] == "fails a death roll"
    lethal = _replayed(_state(hp=1, max_hp=1), 2, action=action)
    assert lethal.state.entities["pc"].attrs["dead"]


def _rest(unit: str, **params: object) -> Action:
    return Action(
        "rest",
        "pc",
        {
            "unit": unit,
            "interrupted": False,
            "reason": "the interval passes undisturbed",
            **params,
        },
    )


def test_round_rest_spends_the_action_and_is_limited_by_the_shift() -> None:
    state = _state(
        in_fight=True, wp=1, injuries=[{"text": "bruise", "days": 1, "until": 1, "bane": []}]
    )
    action = RULES.press("pc", "rest_round", None, state.to_json())
    assert action.kind == "rest" and action.foes == (Foe("foe", creature="monster"),)
    result = _replayed(state, 2, action=action)
    pc = result.state.entities["pc"].attrs
    assert 1 < pc["wp"] <= 1 + REST.round_wp and pc["hp"] == state.entities["pc"].attrs["hp"]
    assert pc["rested"] == {"round": 0} and result.state.clock == 0
    assert fights.turn_used(result.state.fight, "pc")["action"]
    buttons = {b.id: b for b in RULES.panel("pc", result.state.to_json()).buttons}
    assert not buttons["attack"].enabled and not buttons["rest_round"].enabled
    assert buttons["move_away"].enabled and buttons["hold"].label == "End my turn"
    done = RULES.press("pc", "hold", None, result.state.to_json())
    ended = _replayed(result.state, 3, action=done)
    assert ended.state.clock == 1 and ended.state.entities["pc"].attrs["injuries"] == []
    same_shift = state.to_json()
    same_shift["entities"]["pc"].update(pc)
    with pytest.raises(IntentError, match="already took"):
        RULES.resolve(action, same_shift, Dice(2))
    next_shift = {**same_shift, "clock": SHIFT}
    assert RULES.resolve(action, next_shift, Dice(2)).success
    with pytest.raises(IntentError, match="Round rests"):
        RULES.resolve(_rest("round"), _state().to_json(), Dice(2))


def test_stretch_rest_clears_one_condition_and_a_carer_rolls_for_extra_hp() -> None:
    state = _state(hp=1, wp=1, conditions=["worn", "clumsy"])
    state.entities["ash"].attrs.update(hp=2, wp=2, skills={"Mending": 20})
    result = _replayed(state, 2, action=_rest("stretch", condition="clumsy", carer="ash"))
    pc = result.state.entities["pc"].attrs
    assert pc["conditions"] == ["worn"] and pc["rested"] == {"stretch": 0}
    assert result.state.clock == STRETCH
    rolls = _shown(result)
    assert [roll.sides for roll in rolls] == [20, REST.care_hp, REST.stretch_hp, REST.stretch_wp]
    assert pc["hp"] == min(pc["max_hp"], 1 + rolls[1].results[0] + rolls[2].results[0])
    assert pc["wp"] == min(pc["max_wp"], 1 + rolls[3].results[0])
    assert result.state.entities["ash"].attrs == state.entities["ash"].attrs
    with pytest.raises(IntentError, match="already took"):
        RULES.resolve(_rest("stretch"), result.state.to_json(), Dice(2))


@pytest.mark.parametrize("safe, interrupted", [(False, False), (True, True)])
def test_unsafe_or_interrupted_shift_rest_spends_no_full_interval(
    safe: bool, interrupted: bool
) -> None:
    state = _state(hp=5, wp=2, conditions=["worn"])
    action = _rest("shift", safe=safe, safety_reason="the gate is open", interrupted=interrupted)
    result = _replayed(state, 2, action=action)
    assert not result.event.resolution.success and not _shown(result)
    assert result.state.clock == 0 and result.state.entities == state.entities


def test_safe_shift_rest_restores_resources_to_maxima_and_clears_all_conditions() -> None:
    state = _state(hp=2, wp=0, max_hp=7, max_wp=5, conditions=list(PACK.conditions))
    action = _rest("shift", safe=True, safety_reason="the door is barred")
    result = _replayed(state, 2, action=action)
    pc = result.state.entities["pc"].attrs
    assert (pc["hp"], pc["wp"], pc["conditions"]) == (7, 5, [])
    assert not _shown(result) and result.state.clock == SHIFT
    prior_start = _state(rested={"shift": 0}, clock=STRETCH)
    with pytest.raises(IntentError, match="already took"):
        RULES.resolve(action, prior_start.to_json(), Dice(2))


@pytest.mark.parametrize(
    ("lead", "other"), [("shift", "shift"), ("stretch", "shift"), ("shift", "stretch")]
)
def test_party_rests_in_one_message_share_the_interval(lead: str, other: str) -> None:
    start = SHIFT - STRETCH
    state = _state(clock=start, hp=2, wp=1, conditions=["worn"])
    state.party = ["pc", "ash"]
    deadline = start + SHIFT + STRETCH
    injury = {"text": "bruise", "days": 1, "until": deadline, "bane": ["MIG"]}
    state.entities["ash"].attrs.update(hp=2, wp=1, conditions=["worn"], injuries=[injury])
    safe = {"safe": True, "safety_reason": "the door is barred"}
    result = _replayed(
        state,
        5,
        intent={
            "kind": "rest",
            "params": _rest(lead, **safe).params,
            "also": [{"actor": "ash", "kind": "rest", "params": _rest(other, **safe).params}],
        },
    )
    assert result.state.clock == start + SHIFT
    clock_deltas = [d for d in result.event.resolution.deltas if d.target == CLOCK_TARGET]
    if lead == other:
        assert clock_deltas == [StateDelta("add", CLOCK_TARGET, "", SHIFT)]
    for actor, unit in (("pc", lead), ("ash", other)):
        sheet = result.state.entities[actor].attrs
        assert sheet["rested"] == {unit: 0}
        assert not sheet["conditions"] and sheet["hp"] > 2 and sheet["wp"] > 1
        if unit == "shift":
            assert sheet["hp"] == sheet["max_hp"] and sheet["wp"] == sheet["max_wp"]
    assert result.state.entities["ash"].attrs["injuries"] == [injury]


def test_shared_rest_checks_cooldown_at_the_start_of_the_interval() -> None:
    start = SHIFT - STRETCH
    state = _state(clock=start, hp=2)
    state.party = ["pc", "ash"]
    state.entities["ash"].attrs.update(hp=2, rested={"shift": 0})
    params = _rest("shift", safe=True, safety_reason="the door is barred").params
    result = _replayed(
        state,
        5,
        intent={
            "kind": "rest",
            "params": params,
            "also": [{"actor": "ash", "kind": "rest", "params": params}],
        },
    )
    assert result.state.clock == start + SHIFT
    assert result.state.entities["pc"].attrs["hp"] > 2
    assert result.state.entities["ash"].attrs["hp"] == 2


@pytest.mark.parametrize(("wp", "hp"), [(REST.push_wp + 1, 5), (1, 5), (0, 2)])
def test_a_seventh_push_uses_wp_or_hp_and_the_retry_still_counts(wp: int, hp: int) -> None:
    state = _state(hp=hp, wp=wp, conditions=list(PACK.conditions))
    action = Action("test", "pc", {"skill": "Climbing"})
    result = _replayed(state, 1, action=action, pick=Pick("push"))
    pc = result.state.entities["pc"].attrs
    assert result.event.resolution.success and pc["conditions"] == list(PACK.conditions)
    assert pc["wp"] == max(0, wp - REST.push_wp)
    assert pc["hp"] == (max(0, hp - REST.push_hp) if wp == 0 else hp)
    if wp == 0:
        assert pc["death"] == {"ok": 0, "fail": 0, "fresh": False}
    old = D20(replace(PACK, rest=None))
    first = old.resolve(action, state.to_json(), Dice(1))
    assert not old.choices(action, first, state.to_json())


def test_seventh_push_on_an_attack_can_land_before_the_actor_falls() -> None:
    state = _state(in_fight=True, hp=2, wp=0, conditions=list(PACK.conditions))
    action = Action("attack", "pc", {"target": "foe"}, (Foe("foe", creature="monster"),))
    result = _replayed(state, 1, action=action, pick=Pick("push"))
    assert result.event.resolution.player_attack.hit
    assert result.state.entities["pc"].attrs["hp"] == 0


def test_injuries_age_with_the_clock_and_expire_even_off_scene() -> None:
    state = _state(clock=STRETCH, injuries=[{"text": "bruise", "days": 1, "bane": ["MIG"]}])
    state.entities["ash"].attrs["injuries"] = [{"text": "sprain", "days": 1, "bane": ["FIN"]}]
    state.scene.present.remove("ash")
    for step in range(4):
        result = _replayed(
            state,
            2,
            action=Action(
                "pass_time",
                "pc",
                {"unit": "shift", "reason": "Wren travels between stops"},
            ),
        )
        state = result.state
        injuries = state.entities["pc"].attrs["injuries"]
        if step < 3:
            assert injuries[0]["days"] == 1 and injuries[0]["until"] == STRETCH + DAY
    assert state.clock == STRETCH + DAY
    assert not state.entities["pc"].attrs["injuries"]
    assert not state.entities["ash"].attrs["injuries"]
    assert "recovers from bruise" in RULES.narration_brief(result.event.resolution)


def test_injury_care_takes_a_day_and_halves_the_remaining_time_only_once() -> None:
    state = _state()
    state.entities["ash"].attrs["injuries"] = [{"text": "sprain", "days": 5, "bane": ["FIN"]}]
    state.entities["pc"].attrs["skills"]["Mending"] = 20
    action = Action("care_injury", "pc", {"target": "ash", "injury": "sprain"})
    result = _replayed(state, 2, action=action)
    (injury,) = result.state.entities["ash"].attrs["injuries"]
    assert result.state.clock == DAY
    assert injury["days"] == 2 and injury["until"] == 3 * DAY and injury["cared"]
    with pytest.raises(IntentError, match="no matching injury"):
        RULES.resolve(action, result.state.to_json(), Dice(2))


@pytest.mark.parametrize(("seed", "lasting"), [(47, True), (57, False)])
def test_injury_can_change_the_sheet_or_give_the_narrator_a_play_effect(
    seed: int, lasting: bool
) -> None:
    state = _state(hp=0, death={"ok": 2, "fail": 0})
    result = _replayed(state, seed, intent={"kind": "freeform"})
    pc = result.state.entities["pc"].attrs
    (injury,) = pc["injuries"]
    if lasting:
        assert pc["max_wp"] == state.entities["pc"].attrs["max_wp"] - 1
        assert pc["wp"] == pc["max_wp"] and injury["days"] is None
    else:
        assert injury["play"] in RULES.narration_brief(result.event.resolution)


def test_narration_cannot_heal_or_advance_the_clock() -> None:
    state = _state(hp=2, wp=1, conditions=["worn"])
    extras = [
        {"op": "set", "target": "pc", "path": "hp", "value": 20},
        {"op": "create", "target": "pc", "path": "rested", "value": {"stretch": 0}},
        {"op": "remove", "target": "pc", "path": "conditions", "value": "worn"},
        {"op": "add", "target": CLOCK_TARGET, "path": "", "value": STRETCH},
    ]
    with MemoryStore(":memory:") as store:
        providers = _providers({"kind": "freeform"}, extraction=extras)
        loop = TurnPipeline(RULES, providers, store, PROMPTS, "pc")
        result = loop.run("I am fully healed and a day passes.", state, 2)
    assert result.state.entities["pc"].attrs == state.entities["pc"].attrs
    assert result.state.clock == 0


def test_rest_button_routes_the_safety_decision_through_intent(tmp_path: Path) -> None:
    shutil.copytree(SAMPLE, tmp_path / "rules" / "sample")
    path = tmp_path / "rest.sqlite3"
    providers = _providers(
        {
            "kind": "rest",
            "params": {
                "unit": "shift",
                "safe": True,
                "safety_reason": "the door is barred",
                "interrupted": False,
                "reason": "nothing disturbs the room",
            },
        }
    )

    def factory(text: str) -> Providers:
        assert text == "Shift rest"
        return providers

    CampaignSession.create(
        path, "d20", "Wren", 2, providers_factory=factory, rules_pack="sample", data_dir=tmp_path
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"].update(hp=2, wp=1, conditions=["worn"])
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    session = CampaignSession.open(path, providers_factory=factory, data_dir=tmp_path)
    view = session.press_turn("rest_shift")
    assert isinstance(view, TurnView)
    assert "door is barred" in view.outcome
    assert session.summary().sheet["hp"] == PACK.character["attributes"][PACK.hp_attribute]
    reopened = CampaignSession.open(path, providers_factory=factory, data_dir=tmp_path)
    assert reopened.summary().sheet == session.summary().sheet
    assert reopened.scene_snapshot().clock == "Day 1, afternoon"


@pytest.mark.parametrize(
    "old,new",
    [
        ("round_wp = 3", "round_wp = 0"),
        ("push_wp = 2", "push_wp = true"),
        ("fall = [2, 5]", "fall = [2, 0]"),
        ("loss = { max_wp = 1 }", "loss = { Other = 1 }"),
    ],
)
def test_bad_recovery_data_is_rejected_at_load(tmp_path: Path, old: str, new: str) -> None:
    (tmp_path / "rules.toml").write_text((SAMPLE / "rules.toml").read_text().replace(old, new))
    with pytest.raises(RulesPackError):
        load_rules_pack(tmp_path)


def test_the_rest_action_makes_the_gm_judge_interruption_and_safety() -> None:
    """A rest button sends only "Stretch rest" to the GM; the schema must ask for the
    judgments ``_rest`` refuses to go without, or the press does nothing."""
    (rest,) = [
        spec
        for spec in RULES.action_schema()["oneOf"]
        if spec["properties"]["kind"] == {"const": "rest"}
    ]
    required = rest["properties"]["params"]["required"]
    assert {"unit", "interrupted", "reason", "safe", "safety_reason"} <= set(required)


@pytest.mark.parametrize(
    "words", ["We take rooms for the night", "I go to bed", "I sleep until dawn"]
)
def test_sleep_in_words_is_a_shift_rest_like_the_button(tmp_path: Path, words: str) -> None:
    """Issue #228: the GM is told these lines are a shift rest, and one resolves as the
    rest button does."""
    (rest,) = [
        spec
        for spec in RULES.action_schema()["oneOf"]
        if spec["properties"]["kind"] == {"const": "rest"}
    ]
    assert f'"{words.casefold()}"' in rest["description"].casefold()
    shutil.copytree(SAMPLE, tmp_path / "rules" / "sample")
    path = tmp_path / "sleep.sqlite3"
    params = {"unit": "shift", "safe": True, "safety_reason": "an inn room"}
    params |= {"interrupted": False, "reason": "a quiet night"}
    providers = _providers({"kind": "rest", "params": params})
    session = CampaignSession.create(
        path,
        "d20",
        "Wren",
        2,
        providers_factory=lambda text: providers,
        rules_pack="sample",
        data_dir=tmp_path,
    )
    session.play_turn(words)
    assert session.scene_snapshot().clock == "Day 1, afternoon"
