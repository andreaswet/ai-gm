"""Non-player characters may wait; monsters never do (book p. 41, D-049)."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from test_d20 import ScriptedDice

from aigm.core import GameState
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Pricing
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.intent import _parse_foes
from aigm.ruleset import Action, Foe, FoeTurn, Resolution
from aigm.rulesets.d20 import D20, with_rules_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = with_rules_pack(SAMPLE)
ORC = {"kind": "character", "name": "Orc", "hp": 30, "max_hp": 30, "attack": 19, "damage": 4}


def _state(cards: dict[str, int], creature: str | None = None) -> dict:
    """Wren and Bram against an orc and a troll, with the cards given."""
    pc = {"kind": "character", **RS.new_character({"name": "Wren"})}
    orc = {**ORC, "creature": creature} if creature else dict(ORC)
    return {
        "entities": {
            "p": pc, "q": {**pc, "name": "Bram"}, "orc": orc, "troll": {**ORC, "name": "Troll"},
        },
        "scene": {"location": None, "present": ["p", "q", "orc", "troll"], "summary": ""},
        "party": ["p", "q"],
        "fight": {
            "round": 1, "pcs": ["p", "q"], "fighters": ["p", "q", "orc", "troll"], "joining": [],
            "cards": cards, "acted": [],
        },
    }  # fmt: skip


HOLD = Action("hold", "p", foes=(Foe("orc"), Foe("troll")))


def _picked(*entries: dict) -> Resolution:
    return Resolution(True, "", [], {"targets": list(entries)})


def _fight(result: Resolution) -> dict:
    (fight,) = [d.value for d in result.deltas if d.target == "@fight"]
    return fight


def test_an_npc_may_wait_for_a_later_foe_or_character() -> None:
    state = _state({"p": 1, "orc": 2, "troll": 3, "q": 4})
    turn = RS.foe_target(HOLD, _picked(), state, Dice(1))
    assert isinstance(turn, FoeTurn) and turn.foe == "orc"
    assert turn.waits == (("troll", "Troll"), ("q", "Bram"))


def test_before_the_characters_action_an_npc_waits_only_for_foes() -> None:
    state = _state({"orc": 1, "troll": 2, "p": 3, "q": 4})
    turn = RS.foe_target(HOLD, _picked(), state, Dice(1), "before")
    assert turn is not None and turn.waits == (("troll", "Troll"),)


def test_an_npc_who_waits_swaps_cards_and_acts_later() -> None:
    state = _state({"p": 1, "orc": 2, "troll": 3, "q": 4})
    picks = _picked(
        {"foe": "orc", "wait": "troll", "phase": "after"},
        {"foe": "troll", "target": "p", "phase": "after"},
        {"foe": "orc", "target": "q", "phase": "after"},
    )
    result = RS.resolve_attacks(HOLD, picks, state, ScriptedDice(19, 19))
    fight = _fight(result)
    assert fight["cards"]["orc"] == 3 and fight["cards"]["troll"] == 2
    assert fight["waited"] == ["orc"]
    assert [a["attacker"] for a in result.details["attacks"]] == ["troll", "orc"]
    assert fight["log"][0] == "Orc waits and lets Troll go first"
    assert fight["acted"] == ["p", "troll", "orc"]


def test_an_npc_who_waits_for_a_character_ends_the_foes_turns() -> None:
    state = _state({"p": 1, "orc": 2, "q": 3, "troll": 4})
    picks = _picked({"foe": "orc", "wait": "q", "phase": "after"})
    result = RS.resolve_attacks(HOLD, picks, state, Dice(1))
    fight = _fight(result)
    assert fight["cards"]["q"] == 2 and fight["cards"]["orc"] == 3
    assert result.details["attacks"] == []
    assert RS.turn_of({**state, "fight": fight}) == "q"


def test_a_monster_never_waits() -> None:
    state = _state({"p": 1, "orc": 2, "troll": 3, "q": 4}, creature="monster")
    turn = RS.foe_target(HOLD, _picked(), state, Dice(1))
    assert turn is not None and turn.foe == "orc" and turn.waits == ()
    # Even a wait pick is ignored: the monster attacks.
    picks = _picked({"foe": "orc", "wait": "troll", "phase": "after"})
    result = RS.resolve_attacks(HOLD, picks, state, ScriptedDice(19, 19))
    assert [a["attacker"] for a in result.details["attacks"]] == ["orc", "troll"]
    assert _fight(result).get("waited", []) == []


def test_an_npc_sharing_a_card_with_a_monster_cant_wait() -> None:
    state = _state({"p": 1, "orc": 2, "troll": 2, "q": 4})
    state["entities"]["troll"]["creature"] = "monster"
    turn = RS.foe_target(HOLD, _picked(), state, Dice(1))
    assert turn is not None and turn.waits == ()


def test_a_foe_who_has_waited_cant_be_swapped_with() -> None:
    state = _state({"p": 1, "orc": 2, "troll": 3, "q": 4})
    state["fight"]["waited"] = ["troll"]
    turn = RS.foe_target(HOLD, _picked(), state, Dice(1))
    assert turn is not None and turn.waits == (("q", "Bram"),)


def test_the_creature_word_is_kept_from_the_first_fight() -> None:
    state = _state({"p": 1, "q": 2})
    state["entities"]["imp"] = {"kind": "character", "name": "Imp"}
    state["scene"]["present"].append("imp")
    state["fight"] = None
    action = Action("hold", "p", foes=(Foe("imp", "weak", "monster"),))
    # A pack with foe sheets takes the creature word from the sheet instead (D-062).
    result = D20(replace(RS.pack, foes={})).resolve_attacks(action, None, state, Dice(1))
    assert any(
        d.target == "imp" and d.path == "creature" and d.value == "monster" for d in result.deltas
    )


def test_an_unknown_creature_word_is_dropped() -> None:
    state = GameState.from_json(
        {
            "entities": {
                "p": {"kind": "character", "name": "Wren"},
                "orc": {"kind": "character", "name": "Orc"},
            },
            "scene": {"location": None, "present": ["p", "orc"], "summary": ""},
        }
    )
    data = {"foes": [{"id": "orc", "creature": "dragon"}]}
    assert _parse_foes(data, state, "p", 1) == (Foe("orc"),)
    data = {"foes": [{"id": "orc", "creature": "animal"}]}
    assert _parse_foes(data, state, "p", 1) == (Foe("orc", None, "animal"),)


def test_the_gm_pick_can_be_a_wait(tmp_path: Path) -> None:
    price = Pricing(1, 2)
    answers = [json.dumps({"target": "wait:troll"}), "{}", json.dumps({"target": "q"})]
    answers.append(json.dumps({"target": []}))
    intent = FakeProvider([Completion(text, price.usage(1, 1)) for text in answers])
    providers = Providers(intent, FakeProvider(), FakeProvider())
    state = GameState.from_json(_state({"p": 1, "q": 2}))
    turn = FoeTurn("orc", "Orc", (("p", "Wren"), ("q", "Bram")), (), (("troll", "Troll"),))
    with MemoryStore(tmp_path / "m.sqlite") as store:
        pipeline = TurnPipeline(RS, providers, store, TurnPrompts.load(), "p")
        calls: list = []
        assert pipeline._pick_target(turn, state, calls) == {"wait": "troll"}  # noqa: SLF001
        assert pipeline._pick_target(turn, state, calls) == {"target": "p"}  # noqa: SLF001
        assert pipeline._pick_target(turn, state, calls) == {"target": "q"}  # noqa: SLF001
        assert pipeline._pick_target(turn, state, calls) == {"target": "p"}  # noqa: SLF001
    schema = intent.calls[0].json_schema
    assert schema is not None
    assert schema["properties"]["target"]["enum"] == ["p", "q", "wait:troll"]
    assert "wait:troll: Troll" in intent.calls[0].messages[-1]["content"]


def test_nobody_waits_for_a_character_whose_turn_went_on_a_reaction() -> None:
    """Book p. 41: no swap with anyone who has had their turn; a parry, dodge or help uses
    it up (p. 42)."""
    state = _state({"orc": 1, "p": 2, "troll": 3, "q": 4})
    state["fight"]["reacted"] = ["q"]  # Bram parried earlier this round
    turn = RS.foe_target(HOLD, _picked(), state, Dice(1))
    assert turn is not None and turn.waits == (("troll", "Troll"),)
    state = _state({"p": 1, "orc": 2, "q": 3, "troll": 4})
    state["fight"]["reacted"] = ["q"]
    assert RS._waitable(state, "p") == ["orc", "troll"]  # noqa: SLF001
