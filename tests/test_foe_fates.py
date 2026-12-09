"""As a fight ends, every foe at 0 HP dies or lives: the AI as GM picks with a reason, and a
failed call means death (D-035, issue #316)."""

from pathlib import Path

from aigm.core import GameState
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline.turn import Providers, TurnPipeline, TurnPrompts, TurnResult, replay
from aigm.rulesets.d20 import with_rules_pack
from aigm.session.providers import fake_providers

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RULES = with_rules_pack(SAMPLE)


def setup() -> GameState:
    pc = {"kind": "character", **RULES.new_character({"name": "Wren"})}
    foe = {
        "kind": "character",
        "name": "Rook",
        "foe_kind": "cutpurse",
        "creature": "humanoid",
        "weapon": "Club",
        "skills": {"Blades": 1, "Evading": 1},
        "hp": 1,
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
                "cards": {"p": 1, "rook": 2},
            },
            "party": ["p"],
        }
    )


def _play(tmp_path: Path, gm: FakeProvider, seed: int = 3) -> tuple[TurnResult, GameState]:
    game = setup()
    action = RULES.press("p", "attack", "rook", game.to_json())
    providers = fake_providers("Attack")
    prompts = TurnPrompts.load()
    with MemoryStore(tmp_path / "campaign.sqlite") as store:
        pipeline = TurnPipeline(
            RULES, Providers(gm, providers.narrator, providers.extractor), store, prompts, "p"
        )
        for n in range(seed, seed + 50):  # a seed where Wren hits and Rook doesn't dodge
            result = pipeline.start("Attack", game, n, pressed=action)
            assert isinstance(result, TurnResult)
            if result.event.resolution.details.get("outcome") == "won":
                return result, game
    raise AssertionError("no seed felled Rook")


def test_a_foe_at_0_hp_lives_when_the_gm_says_so(tmp_path: Path) -> None:
    answer = '{"target":"lives","reason":"Rook curls up and begs for mercy."}'
    gm = FakeProvider([Completion(answer, Usage(1, 1, 0.0))] * 50)
    result, game = _play(tmp_path, gm)
    rook = result.state.to_json()["entities"]["rook"]
    assert rook["hp"] == 1 and not rook.get("dead")
    (fate,) = result.event.resolution.details["fates"]
    assert fate == {"name": "Rook", "fate": "lives", "reason": "Rook curls up and begs for mercy."}
    brief = RULES.narration_brief(result.event.resolution)
    assert "Rook survives, badly hurt (Rook curls up and begs for mercy)." in brief
    assert any("lies at 0 HP" in str(call.messages) for call in gm.calls)
    with MemoryStore(tmp_path / "replay.sqlite") as store:
        again = replay(
            result.event,
            game,
            ruleset=RULES,
            memory=store,
            prompts=TurnPrompts.load(),
            player_id="p",
        )
    assert again.event.resolution == result.event.resolution
    assert again.state.to_json() == result.state.to_json()


def test_a_foe_at_0_hp_dies_when_the_gm_says_so(tmp_path: Path) -> None:
    gm = FakeProvider([Completion('{"target":"dies"}', Usage(1, 1, 0.0))] * 50)
    result, _ = _play(tmp_path, gm)
    assert result.state.to_json()["entities"]["rook"]["dead"] is True
    assert "Rook dies of their wounds." in RULES.narration_brief(result.event.resolution)


def test_a_failed_gm_call_means_death(tmp_path: Path) -> None:
    result, _ = _play(tmp_path, FakeProvider([]))  # runs out: every call fails
    rook = result.state.to_json()["entities"]["rook"]
    assert rook["dead"] is True and rook["hp"] == 0
    assert result.event.resolution.details["fates"] == [{"name": "Rook", "fate": "dies"}]


def test_a_brawl_knock_out_is_not_settled() -> None:
    state = setup().to_json()
    state["entities"]["rook"].update(hp=0, knocked_out=True)
    state["fight"]["brawl"] = True
    action = RULES.press("p", "hold", None, state)
    result = RULES.resolve_attacks(action, None, state, Dice(1))
    assert "fates" not in result.details
    assert not any(d.target == "rook" and d.path == "dead" for d in result.deltas)


def test_a_newcomer_felled_before_its_first_card_is_settled_too() -> None:
    state = setup().to_json()
    state["entities"]["rook"]["hp"] = 0
    state["entities"]["imp"] = {"kind": "character", "name": "Imp", "hp": 0, "max_hp": 5}
    state["scene"]["present"].append("imp")
    state["fight"]["joining"] = ["imp"]
    action = RULES.press("p", "hold", None, state)
    result = RULES.resolve_attacks(action, None, state, Dice(1))
    assert [f["name"] for f in result.details["fates"]] == ["Rook", "Imp"]
    assert any(d.target == "imp" and d.path == "dead" and d.value for d in result.deltas)
