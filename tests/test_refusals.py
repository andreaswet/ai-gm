"""The rules' reason for a refused action, readable by the player (#559)."""

from aigm.core import Entity, GameState
from aigm.pipeline.turn import _readable
from aigm.session.campaign import refusal_message


def _state() -> GameState:
    state = GameState()
    state.entities["goblin_2"] = Entity("goblin_2", attrs={"name": "Goblin archer"})
    state.entities["pc"] = Entity("pc", attrs={"name": "Wren"})
    return state


def test_ids_become_names() -> None:
    assert _readable("goblin_2 is out of reach", _state()) == "Goblin archer is out of reach"
    assert _readable("pc: no magic with the Knife at hand", _state()) == (
        "Wren: no magic with the Knife at hand"
    )


def test_a_name_is_put_in_as_it_is() -> None:
    state = _state()
    state.entities["pc"].attrs["name"] = "Wren\\mage \\1"
    assert _readable("pc is out of reach", state) == "Wren\\mage \\1 is out of reach"


def test_a_raw_id_left_in_the_reason_is_a_model_slip() -> None:
    assert _readable("no helper 'npc_7'", _state()) is None
    assert _readable("unknown skill 'Juggling'", _state()) == "unknown skill 'Juggling'"
    for slip in (
        "group must be a list of IDs",
        "the opponent must be an object",
        "Any port needs the skill it replaces (instead_of)",
    ):
        assert _readable(slip, _state()) is None


def test_the_message_is_a_sentence() -> None:
    assert refusal_message("travel is only for time outside a fight.") == (
        "Not possible now. Travel is only for time outside a fight."
    )
