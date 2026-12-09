"""NPC combat decisions are validated and replayed from the turn's seed."""

from pathlib import Path

import pytest

from aigm.core import GameState
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline.turn import Providers, TurnPipeline, TurnPrompts, TurnResult, Waiting, replay
from aigm.ruleset import Pick
from aigm.rulesets.d20 import with_rules_pack
from aigm.session.providers import fake_providers

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RULES = with_rules_pack(SAMPLE)


def setup(*, foe_first: bool = False, monster: bool = False) -> GameState:
    pc = {"kind": "character", **RULES.new_character({"name": "Wren"}), "armor": "Plate"}
    foe = {
        "kind": "character",
        "name": "Rook",
        "creature": "monster" if monster else "humanoid",
        "foe_kind": "reeve",
        "weapon": "Spear",
        "skills": {"Blades": 14, "Evading": 19},
        "hp": 20,
        "max_hp": 20,
    }
    return GameState.from_json(
        {
            "entities": {"p": pc, "rook": foe},
            "scene": {"location": None, "present": ["p", "rook"], "summary": ""},
            "fight": {
                "round": 1,
                "pcs": ["p"],
                "fighters": ["p", "rook"],
                "joining": [],
                "cards": {"p": 2, "rook": 1} if foe_first else {"p": 1, "rook": 2},
            },
            "party": ["p"],
        }
    )


@pytest.mark.parametrize(("monster", "stopped"), [(False, True), (True, False)])
def test_npc_defence_uses_the_right_chance_and_spends_the_action(
    tmp_path: Path, monster: bool, stopped: bool
) -> None:
    game = setup(monster=monster)
    action = RULES.press("p", "attack", "rook", game.to_json())
    providers = fake_providers("Attack")
    gm = FakeProvider([Completion('{"target":"dodge"}', Usage(1, 1, 0.0))])
    prompts = TurnPrompts.load()
    with MemoryStore(tmp_path / "campaign.sqlite") as store:
        pipeline = TurnPipeline(
            RULES, Providers(gm, providers.narrator, providers.extractor), store, prompts, "p"
        )
        result = pipeline.start("Attack", game, 1, pressed=action)
        assert isinstance(result, TurnResult)
        after = result.state.to_json()
        assert "rook" in after["fight"]["reacted"]
        assert (after["entities"]["rook"]["hp"] == 20) is stopped
        assert result.event.rolls[1].label == "Rook dodge"
        assert result.event.rolls[1].results == (19,)
        assert [call.role for call in result.event.llm_calls][0] == "foe"
        assert result.event.action == action
        hold = RULES.press("p", "hold", None, after)
        pipeline = TurnPipeline(RULES, fake_providers("Done"), store, prompts, "p")
        settled = pipeline.start("Done", result.state, 2, pressed=hold)
        assert isinstance(settled, TurnResult)
        assert not settled.event.resolution.details["attacks"]
    with MemoryStore(tmp_path / "replay.sqlite") as store:
        again = replay(
            result.event, game, ruleset=RULES, memory=store, prompts=prompts, player_id="p"
        )
    assert again.event.rolls == result.event.rolls
    assert again.event.resolution == result.event.resolution
    assert again.state.to_json() == result.state.to_json()


def test_gm_chooses_a_critical_effect_before_the_player_defends(tmp_path: Path) -> None:
    game = setup(foe_first=True)
    providers = fake_providers("End turn")
    gm = FakeProvider([Completion('{"target":"armor"}', Usage(1, 1, 0.0))])
    prompts = TurnPrompts.load()
    action = RULES.press("p", "hold", None, game.to_json())
    with MemoryStore(tmp_path / "campaign.sqlite") as store:
        pipeline = TurnPipeline(
            RULES, Providers(gm, providers.narrator, providers.extractor), store, prompts, "p"
        )
        waiting = pipeline.start("End turn", game, 31, pressed=action)
        assert isinstance(waiting, Waiting) and waiting.defence
        assert "armor" in gm.calls[0].json_schema["properties"]["target"]["enum"]
        result = pipeline.resume(waiting, Pick("take"))
        assert isinstance(result, TurnResult)
        strike = result.event.resolution.details["attacks"][0]
        damage = next(r for r in result.event.rolls if r.label == "Rook damage")
        assert strike["damage"] == sum(damage.results)
        assert all(r.label != "Rook critical" for r in result.event.rolls)
    with MemoryStore(tmp_path / "replay.sqlite") as store:
        again = replay(
            result.event, game, ruleset=RULES, memory=store, prompts=prompts, player_id="p"
        )
    assert again.event.resolution == result.event.resolution
    assert again.event.rolls == result.event.rolls


def test_npc_critical_can_give_a_free_attack_on_another_pc(tmp_path: Path) -> None:
    game = setup(foe_first=True).to_json()
    game["entities"]["q"] = {**game["entities"]["p"], "name": "Bram"}
    game["fight"]["cards"]["q"] = 3
    for collection in (
        game["party"],
        game["fight"]["pcs"],
        game["fight"]["fighters"],
        game["scene"]["present"],
    ):
        collection.append("q")
    before = GameState.from_json(game)
    action = RULES.press("p", "hold", None, game)
    providers = fake_providers("End turn")
    answers = ['{"target":"p"}', '{"target":"extra:q"}']
    gm = FakeProvider([Completion(answer, Usage(1, 1, 0.0)) for answer in answers])
    prompts = TurnPrompts.load()
    with MemoryStore(tmp_path / "campaign.sqlite") as store:
        pipeline = TurnPipeline(
            RULES, Providers(gm, providers.narrator, providers.extractor), store, prompts, "p"
        )
        result = pipeline.start("End turn", before, 31, pressed=action)
        while isinstance(result, Waiting):
            result = pipeline.resume(result, Pick("take"))
        assert [row["target"] for row in result.event.resolution.details["attacks"]] == [
            "Wren",
            "Bram",
        ]
        assert all(r.label != "Rook critical" for r in result.event.rolls)
        assert [r.label for r in result.event.rolls].count("Rook extra attack") == 1
        assert result.state.to_json()["fight"]["acted"] == ["rook", "p"]


def test_a_pushed_attack_keeps_both_the_hp_paid_and_the_counterattack() -> None:
    from aigm.dice import Dice

    game = setup().to_json()
    game["entities"]["p"].update(
        hp=13, wp=0, conditions=["worn", "feverish", "clumsy", "muddled", "fearful", "glum"]
    )
    action = RULES.with_action_choice(RULES.press("p", "attack", "rook", game), "parry:Spear")
    first = RULES.resolve(action, game, Dice(1))
    assert not first.success
    retry = RULES.choose(action, first, Pick("push", text="again"), game, Dice(22))
    assert retry.details["defended"] and "strikes back" in retry.summary
    hp = [d.value for d in retry.deltas if d.target == "p" and d.path == "hp"]
    counter = 13 - hp[0]
    assert counter > 0 and hp[-1] == 13 - counter - 3  # both the counterattack and 3 HP paid
