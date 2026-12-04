import json

import pytest

from aigm.core import Entity, Event, GameState, Scene
from aigm.dice import Dice
from aigm.ruleset import Action, Foe, Resolution, StateDelta


def _state() -> GameState:
    s = GameState(scene=Scene(location="inn", present=["pc", "npc"], summary="A smoky inn."))
    s.add(Entity("pc", "character", {"name": "Ash", "hp": 10, "inv": ["rope"]}))
    s.add(Entity("npc", "character", {"name": "Guard", "stats": {"hp": 8}}))
    s.add(Entity("inn", "place", {"name": "The Lantern"}))
    s.turn = 3
    return s


def test_state_json_round_trip():
    s = _state()
    text = json.dumps(s.to_json())
    assert GameState.from_json(json.loads(text)) == s


def test_entity_json_is_flat_for_rulesets():
    data = _state().to_json()
    assert data["entities"]["pc"] == {
        "kind": "character",
        "name": "Ash",
        "hp": 10,
        "inv": ["rope"],
    }


def test_to_json_does_not_alias_state():
    s = _state()
    data = s.to_json()
    data["entities"]["pc"]["inv"].append("knife")
    data["scene"]["present"].append("ghost")
    assert s.entities["pc"].attrs["inv"] == ["rope"]
    assert s.scene.present == ["pc", "npc"]


def test_empty_state_round_trip():
    assert GameState.from_json(GameState().to_json()) == GameState()
    assert GameState.from_json({}) == GameState()


def test_kind_is_reserved_attribute():
    with pytest.raises(ValueError):
        Entity("x", attrs={"kind": "oops"})


def test_entity_key_must_match_id():
    with pytest.raises(ValueError):
        GameState(entities={"a": Entity("b")})


def test_duplicate_add_rejected():
    s = _state()
    with pytest.raises(ValueError):
        s.add(Entity("pc"))


def test_event_json_round_trip():
    dice = Dice(11)
    dice.roll(3, 6, label="reflex test")
    ev = Event(
        turn=4,
        seed=11,
        player_input="I swing at the guard",
        action=Action("attack", "pc", {"target": "npc"}, foes=(Foe("npc", "weak"), Foe("rat"))),
        resolution=Resolution(
            success=True,
            summary="Ash hits",
            deltas=[StateDelta("set", "npc", "stats.hp", 6)],
            details={"hits": 2},
        ),
        narration="Steel rings.",
        rolls=list(dice.log),
    )
    text = json.dumps(ev.to_json())
    assert Event.from_json(json.loads(text)) == ev


def test_freeform_event_round_trip():
    ev = Event(turn=1, seed=0, player_input="I look around", narration="Dust.")
    assert Event.from_json(json.loads(json.dumps(ev.to_json()))) == ev
