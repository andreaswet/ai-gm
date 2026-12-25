"""The party bar: foes marked from the start, the dead gone after the fight (issue #537)."""

from pathlib import Path

from aigm.core import Entity
from aigm.pipeline.intent import START_FOE
from aigm.session import CampaignSession
from aigm.session.providers import fake_providers


def _game(tmp_path: Path) -> CampaignSession:
    game = CampaignSession.create(
        tmp_path / "c.sqlite3", "simple_d6", "Ash", 1, providers_factory=fake_providers
    )
    state = game._state
    state.add(Entity("goblin", "character", {"name": "Goblin archer", START_FOE: "goblin"}))
    state.add(Entity("drigel", "character", {"name": "Drigel Weatherman"}))
    state.scene.present += ["goblin", "drigel"]
    return game


def _present(game: CampaignSession) -> dict[str, bool]:
    return {e.id: e.foe for e in game.scene_snapshot().present}


def test_a_start_foe_is_marked_before_the_fight(tmp_path: Path) -> None:
    game = _game(tmp_path)
    assert _present(game) == {"player": False, "goblin": True, "drigel": False}


def test_a_fighter_is_a_foe_and_the_dead_leave_after_the_fight(tmp_path: Path) -> None:
    game = _game(tmp_path)
    state = game._state
    del state.entities["goblin"].attrs[START_FOE]
    state.fight = {"fighters": ["player"], "joining": ["goblin"]}
    assert _present(game)["goblin"] is True  # joining mid-round
    state.fight = {"fighters": ["player", "goblin"]}
    assert _present(game)["goblin"] is True
    state.fight = {"first": "pcs", "round": 1, "foes": ["goblin"]}  # rules without cards
    assert _present(game) == {"player": False, "goblin": True, "drigel": False}
    state.entities["goblin"].attrs["dead"] = True
    assert "goblin" in _present(game)  # still in the fight
    state.fight = None
    assert "goblin" not in _present(game)


def test_a_companion_is_listed_with_the_party(tmp_path: Path) -> None:
    from aigm.pipeline.companions import COMPANION

    game = _game(tmp_path)
    game._state.entities["drigel"].attrs[COMPANION] = True
    views = {e.id: e for e in game.scene_snapshot().present}
    assert views["drigel"].companion and not views["goblin"].companion
    game._state.entities["goblin"].attrs[COMPANION] = True  # a start foe who joined
    assert _present(game)["goblin"] is False
