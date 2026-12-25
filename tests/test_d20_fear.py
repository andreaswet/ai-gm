"""Seeded fear table tests, including the player choice and replay paths."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aigm.core import GameState
from aigm.core.delta import apply_delta
from aigm.dice import BACKGROUND, Dice, Roll
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPrompts, replay
from aigm.pipeline.turn import TurnPipeline, TurnResult, Waiting
from aigm.ruleset import JSON, Action, IntentError, Pick, RulesPackError, UnknownTargetError
from aigm.rulesets.d20 import D20
from aigm.rulesets.d20.fear import resolve_fear_attack
from aigm.rulesets.d20.pack import load_rules_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RULES = D20(load_rules_pack(SAMPLE))
PROMPTS = TurnPrompts.load()
USAGE = Usage(1, 1, 0)
SEEDS = [10, 6, 7, 58, 12, 9, 0, 11]


def _shown(result: TurnResult) -> list[Roll]:
    """The turn's dice without the ones rolled out of the player's sight, such as weather."""
    return [r for r in result.event.rolls if not r.label.startswith(BACKGROUND)]


def _state(*, in_fight: bool = False, party: bool = False) -> GameState:
    entities = {
        eid: {"kind": "character", **RULES.new_character({"name": name})}
        for eid, name in (("pc", "Rin"), ("ash", "Ash"), ("rue", "Rue"), ("rook", "Rook"))
    }
    entities["ash"]["companion"] = True
    entities["rook"].update(creature="monster", attack=1, damage=2)
    return GameState.from_json(
        {
            "entities": entities,
            "party": ["pc", "rue"] if party else [],
            "scene": {"present": ["pc", "ash", "rook", *(["rue"] if party else [])]},
            "fight": (
                {
                    "round": 1,
                    "pcs": ["pc"],
                    "fighters": ["pc", "rook"],
                    "cards": {"pc": 1, "rook": 2},
                    "joining": [],
                }
                if in_fight
                else None
            ),
        }
    )


def _attack(state: GameState, seed: int) -> tuple[GameState, JSON, Dice]:
    dice = Dice(seed)
    result = resolve_fear_attack(
        RULES, state.to_json(), dice, "pc", player="pc", reason="a dark figure", source="rook"
    )
    for delta in result.deltas:
        state = apply_delta(state, delta)
    return state, result.details, dice


@pytest.mark.parametrize(("draw", "seed"), list(enumerate(SEEDS, 1)))
def test_every_fear_row_applies_and_replays(draw: int, seed: int) -> None:
    start = _state()
    state, details, dice = _attack(start, seed)
    again, other_details, other_die = _attack(start, seed)
    assert (state.to_json(), details, dice.log) == (again.to_json(), other_details, other_die.log)
    first, *spread = details["fear"]
    assert first["draw"] == draw
    sheet = state.entities["pc"].attrs
    if draw == 1:
        assert sheet["wp"] == max(0, 9 - sum(dice.log[2].results))
        assert sheet["conditions"] == ["glum"]
    elif draw in (2, 3):
        assert sheet["conditions"] == ["fearful" if draw == 2 else "worn"]
    elif draw == 4:
        assert sheet["conditions"] == ["fearful"]
        assert state.entities["ash"].attrs["conditions"] == ["fearful"]
        assert state.entities["rue"].attrs["conditions"] == []
    elif draw == 5:
        assert [row["id"] for row in spread] == ["ash"]
    else:
        assert sheet["fear_effect"] == {
            "kind": {6: "rage", 7: "paralyzed", 8: "panic"}[draw],
            "source": "rook",
            "first": True,
        }


def _providers(intent: JSON) -> Providers:
    answer = Completion(json.dumps(intent), USAGE)
    return Providers(
        FakeProvider([answer]),
        FakeProvider([Completion("The shadows shift.", USAGE)]),
        FakeProvider([Completion('{"deltas": []}', USAGE)]),
    )


def _replay(state: GameState, result: TurnResult) -> None:
    with MemoryStore(":memory:") as scratch:
        again = replay(
            result.event, state, ruleset=RULES, memory=scratch, prompts=PROMPTS, player_id="pc"
        )
    assert again.event == result.event
    assert again.state.to_json() == result.state.to_json()


def _intent(*targets: str, **params: object) -> JSON:
    return {
        "kind": "fear",
        "params": {"targets": list(targets), "reason": "a dark figure", **params},
    }


@pytest.mark.parametrize("push", [False, True])
def test_gm_calls_fear_then_player_pushes_or_accepts_before_the_d8(push: bool) -> None:
    state = _state()
    with MemoryStore(":memory:") as memory:
        loop = TurnPipeline(RULES, _providers(_intent("pc")), memory, PROMPTS, "pc")
        result = loop.start("I look at the figure.", state, 6)
        assert isinstance(result, Waiting)
        assert result.choices[0].id == "push"
        assert len(result.dice.log) == 1
        result = loop.resume(result, Pick("push", "worn") if push else None)
    assert isinstance(result, TurnResult)
    assert result.event.resolution is not None
    record = result.event.resolution.details["fear"][0]
    assert record["success"] is push
    assert ("draw" in record) is not push
    assert result.state.entities["pc"].attrs["conditions"] == ["worn" if push else "fearful"]
    _replay(state, result)


def test_one_fear_check_each_even_when_a_scream_spreads() -> None:
    state = _state(party=True)
    with MemoryStore(":memory:") as memory:
        loop = TurnPipeline(RULES, _providers(_intent("pc", "pc", "rue")), memory, PROMPTS, "pc")
        result = loop.run("We look at the figure.", state, 12)
    assert result.event.resolution is not None
    assert [row["id"] for row in result.event.resolution.details["fear"]] == ["pc", "rue", "ash"]
    _replay(state, result)


def test_a_companion_cannot_push_and_a_monster_is_immune() -> None:
    dice = Dice(6)
    result = RULES.resolve(
        Action("fear", "pc", _intent("ash", "rook", bane="looming shape")["params"]),
        _state().to_json(),
        dice,
    )
    assert [row["id"] for row in result.details["fear"]] == ["ash"]
    assert result.details["fear"][0]["banes"] == ["looming shape"]
    assert len(result.details["fear"][0]["dice"]) == 2
    assert RULES.choices(Action("fear", "pc"), result, _state().to_json()) == []


def test_a_fear_call_in_a_fight_preserves_the_characters_action_and_movement() -> None:
    state = _state(in_fight=True)
    intent = {**_intent("pc"), "foes": [{"id": "rook"}]}
    with MemoryStore(":memory:") as memory:
        loop = TurnPipeline(RULES, _providers(intent), memory, PROMPTS, "pc")
        result = loop.run("I get a good look at the figure.", state, 6)
    assert result.state.fight is not None
    assert result.state.fight["round"] == 1
    assert result.state.fight["turn"]["action"] is False
    assert result.state.fight["turn"]["moved"] == 0
    assert result.state.fight["acted"] == []
    _replay(state, result)


def test_rage_uses_the_normal_attack_on_the_source_next_turn() -> None:
    state, _, _ = _attack(_state(in_fight=True), SEEDS[5])
    action = Action("hold", "pc")
    dice = Dice(1)
    result = RULES.resolve_compelled(action, state.to_json(), dice)
    assert result is not None and result.details["fear_turn"]
    assert any(delta.path == "hp" and delta.target == "rook" for delta in result.deltas)
    assert any(delta.path == "fear_effect" and delta.op == "remove" for delta in result.deltas)
    assert dice.log[0].label == "Blades attack"


@pytest.mark.parametrize(("draw", "kind"), [(7, "paralyzed"), (8, "panic")])
def test_paralysis_and_panic_consume_the_next_turn_then_roll_to_recover(
    draw: int, kind: str
) -> None:
    state, _, _ = _attack(_state(in_fight=True), SEEDS[draw - 1])
    dice = Dice(1)
    action = Action("hold", "pc")
    first = RULES.resolve_compelled(action, state.to_json(), dice)
    assert first is not None and first.details["fear_turn"]
    for delta in first.deltas:
        state = apply_delta(state, delta)
    assert state.entities["pc"].attrs["fear_effect"]["kind"] == kind
    assert state.entities["pc"].attrs["fear_effect"]["first"] is False
    if kind == "panic":
        assert first.details["moved"] == 20
        assert state.fight["distance"]["rook"] == 20
    else:
        assert not dice.log
    recovered = RULES.resolve_compelled(action, state.to_json(), Dice(1))
    assert recovered is not None and "holds back" in recovered.summary
    assert recovered.deltas[0].op == "remove"


def test_panic_with_no_way_to_move_still_spends_the_turn() -> None:
    state, _, _ = _attack(_state(in_fight=True), SEEDS[7])
    now = state.to_json()
    now["entities"]["pc"]["movement"] = 0
    result = RULES.resolve_compelled(Action("hold", "pc"), now, Dice(1))
    assert result is not None and result.details["fear_turn"]
    assert "panics but can't run" in result.summary
    assert any(d.path == "fear_effect" for d in result.deltas)


def test_compelled_freeform_turn_replays_without_the_player_cooperating() -> None:
    state, _, _ = _attack(_state(), SEEDS[6])
    with MemoryStore(":memory:") as memory:
        loop = TurnPipeline(RULES, _providers({"kind": "freeform"}), memory, PROMPTS, "pc")
        result = loop.run("I step back.", state, 2)
    assert result.event.resolution is not None
    assert result.event.resolution.details["fear_turn"]
    assert not _shown(result)
    _replay(state, result)


@pytest.mark.parametrize(
    ("target", "error"), [("rue", IntentError), ("missing", UnknownTargetError)]
)
def test_bad_fear_targets_consume_no_dice(target: str, error: type[Exception]) -> None:
    dice = Dice(1)
    with pytest.raises(error):
        RULES.resolve(
            Action("fear", "pc", _intent("pc", target)["params"]), _state().to_json(), dice
        )
    assert not dice.log


def test_fear_pack_is_optional_and_validated(tmp_path: Path) -> None:
    manifest = (SAMPLE / "rules.toml").read_text()
    before, table = manifest.split("[fear]\n")
    _, after = table.split("# The starting character", 1)
    (tmp_path / "rules.toml").write_text(before + "# The starting character" + after)
    assert not load_rules_pack(tmp_path).fear
    (tmp_path / "rules.toml").write_text(
        manifest.replace('condition = "worn"', 'condition = "typo"')
    )
    with pytest.raises(RulesPackError, match=r"fear.rows\[3\].condition"):
        load_rules_pack(tmp_path)


def test_natural_twenty_draws_an_effect_without_offering_a_push() -> None:
    state = _state()
    seed = next(seed for seed in range(100) if Dice(seed).roll(1, 20) == (20,))
    action = Action("fear", "pc", _intent("pc")["params"])
    result = RULES.resolve(action, state.to_json(), Dice(seed))
    assert result.details["fear"][0]["roll"] == 20
    assert "draw" in result.details["fear"][0]
    assert RULES.choices(action, result, state.to_json()) == []


def test_a_paralyzed_nonmonster_misses_its_card_turn() -> None:
    state = _state(in_fight=True)
    state.entities["rook"].attrs.update(
        creature="humanoid",
        fear_effect={"kind": "paralyzed", "source": "pc", "first": True},
    )
    intent = {"kind": "hold", "foes": [{"id": "rook"}]}
    with MemoryStore(":memory:") as memory:
        loop = TurnPipeline(RULES, _providers(intent), memory, PROMPTS, "pc")
        result = loop.run("I stand my ground.", state, 6)
    assert result.event.resolution is not None
    assert result.event.resolution.details["attacks"] == []
    assert result.event.resolution.details["fear_reactions"] == [
        "Rook is frozen with fear for this turn"
    ]
    assert result.state.entities["rook"].attrs["fear_effect"]["first"] is False
    _replay(state, result)


@pytest.mark.parametrize("defence", ["parry", "dodge", "take"])
def test_npc_rage_hit_offers_normal_defence_before_rolling_damage(defence: str) -> None:
    state = _state(in_fight=True)
    assert state.fight is not None
    state.fight["cards"] = {"rook": 1, "pc": 2}
    state.entities["rook"].attrs["creature"] = "humanoid"
    fear = resolve_fear_attack(
        RULES,
        state.to_json(),
        Dice(SEEDS[5]),
        "rook",
        reason="Rin's shadow looms over Rook",
        source="pc",
        player="pc",
    )
    for delta in fear.deltas:
        state = apply_delta(state, delta)
    hp = state.entities["pc"].attrs["hp"]
    intent = {"kind": "hold", "foes": [{"id": "rook"}]}
    with MemoryStore(":memory:") as memory:
        loop = TurnPipeline(RULES, _providers(intent), memory, PROMPTS, "pc")
        result = loop.start("I stand my ground.", state, 7)
        assert isinstance(result, Waiting)
        assert result.phase == "before"
        assert [(choice.id, choice.enabled) for choice in result.choices] == [
            ("parry", True),
            ("dodge", True),
            ("take", True),
        ]
        assert result.state.entities["pc"].attrs["hp"] == hp
        result = loop.resume(result, Pick(defence))
        if defence != "take":
            assert isinstance(result, Waiting)
            assert result.choices[0].id == "step"
            result = loop.resume(result, None)
    assert isinstance(result, TurnResult)
    assert result.event.resolution is not None
    (attack,) = result.event.resolution.details["attacks"]
    assert attack["target"] == "Rin"
    assert attack["defended"] is (defence != "take")
    assert result.state.entities["pc"].attrs["hp"] == hp - attack["damage"]
    assert "fear_effect" not in result.state.entities["rook"].attrs
    labels = [roll.label for roll in result.event.rolls]
    assert ("Rook damage" in labels) is (defence == "take")
    if defence == "take":
        assert attack["damage"] > 0
    _replay(state, result)
