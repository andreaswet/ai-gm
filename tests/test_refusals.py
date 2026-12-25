"""The rules' reason for a refused action, readable by the player (#559)."""

import shutil
from pathlib import Path

from aigm.core import Entity, GameState
from aigm.pipeline.turn import _readable
from aigm.session import CampaignSession, fake_providers
from aigm.session.campaign import refusal_message

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"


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


def test_a_title_already_in_the_reason_is_not_named_twice() -> None:
    state = _state()
    state.add(Entity("guard", "character", {"label": "the guard"}))
    assert _readable("the guard doesn't carry 1 rope", state) == "the guard doesn't carry 1 rope"
    assert _readable("The guard is dead; ask guard", state) == "The guard is dead; ask the guard"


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


def test_an_undone_refusal_is_forgotten(tmp_path: Path) -> None:
    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    session = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "d20",
        "Wren",
        3,
        providers_factory=fake_providers,
        rules_pack="sample",
        data_dir=data,
    )
    session.play_turn('{"kind":"test","params":{"skill":"Juggling"}}')
    assert session.refusal(1) == "Not possible now. Unknown skill 'Juggling'."
    session.undo_turn(1)
    assert session.refusal(1) is None
    session.play_turn('{"kind":"test","params":{"skill":"Sneaking","helper":"nobody"}}')
    assert session.refusal(1) is None


def test_an_action_that_is_no_rules_matter_is_told_as_story(tmp_path: Path) -> None:
    """Using an item with no rule effect, outside a fight, is not refused: the turn goes on
    as story with no red line under it (D-176)."""
    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    session = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "d20",
        "Wren",
        3,
        providers_factory=fake_providers,
        rules_pack="sample",
        data_dir=data,
    )
    view = session.play_turn('{"kind":"use_item","params":{"item":"Feather"}}')
    assert not view.intent_error and session.refusal(1) is None
