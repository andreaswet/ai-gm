"""Surprise (book p. 41, D-047): those who attack by surprise as a fight begins choose their
round 1 cards; everyone else draws from the cards left; round 2 draws as usual."""

from __future__ import annotations

import json
from pathlib import Path

from test_shared_rounds import PCS, _session

from aigm.core import Event, GameState
from aigm.dice import Dice
from aigm.memory import MemoryStore
from aigm.pipeline import TurnPrompts, replay
from aigm.pipeline.intent import _parse_surprise
from aigm.ruleset import Foe
from aigm.rulesets.d20 import fight as fights
from aigm.session import CampaignSession, WaitingView


def _intent(surprise: list[str]) -> str:
    return json.dumps(
        {
            "kind": "freeform",
            "actor": "player",
            "foes": [{"id": "orc"}],
            "surprise": surprise,
        }
    )


def test_surprising_characters_pick_their_cards_and_the_rest_draw(tmp_path: Path) -> None:
    session = _session(tmp_path, fight=False)
    view = session.start_turn(_intent(["player", "pc2"]))
    assert isinstance(view, WaitingView)
    (card,) = view.choices
    assert card.id == "card" and "Wren" in card.hint
    assert [v for v, _ in card.options] == [str(n) for n in range(1, 11)]
    view = session.choose("card", "4")
    assert isinstance(view, WaitingView)
    (card,) = view.choices
    assert "Bram" in card.hint and "4" not in dict(card.options)  # taken by Wren
    view = session.choose("card", "1")
    while isinstance(view, WaitingView):  # the orc's blows, if any
        assert view.choices[0].id != "card"
        view = session.choose(None)
    fight = session._state.fight  # noqa: SLF001
    assert fight["round"] == 1
    assert fight["cards"]["player"] == 4 and fight["cards"]["pc2"] == 1
    others = [fight["cards"][e] for e in ("pc3", "orc")]
    assert len(set(others)) == 2 and not {1, 4} & set(others)
    brief = session.ruleset.narration_brief(_event(session).resolution)
    assert "Surprise attack by Wren, Bram" in brief


def test_a_skipped_pick_takes_the_lowest_free_card(tmp_path: Path) -> None:
    session = _session(tmp_path, fight=False)
    view = session.start_turn(_intent(["player"]))
    assert isinstance(view, WaitingView) and view.choices[0].id == "card"
    view = session.choose(None)
    while isinstance(view, WaitingView):
        view = session.choose(None)
    assert session._state.fight["cards"]["player"] == 1  # noqa: SLF001


def test_round_two_draws_as_usual() -> None:
    fight = fights.join(None, ["p", "orc"], ["p"], Dice(1), chosen={"p": 7})
    assert fight["cards"]["p"] == 7 and fight["cards"]["orc"] != 7
    later = fights.next_round(fight, Dice(2))
    assert sorted(later["cards"]) == ["orc", "p"]  # dealt again; nothing kept from round 1


def _state(fight: dict | None = None) -> GameState:
    ids = ("player", "pc2", "orc")
    return GameState.from_json(
        {
            "entities": {eid: {"kind": "character", "name": eid} for eid in ids},
            "scene": {"location": None, "present": list(ids)},
            "fight": fight,
        }
    )


def test_the_pipeline_keeps_a_surprise_only_when_it_is_sound() -> None:
    foes = (Foe("orc"),)
    pcs = ["player", "pc2"]
    good = _parse_surprise({"surprise": ["player", "pc2"]}, _state(), pcs, foes, 1)
    assert good == ("player", "pc2")
    assert _parse_surprise({"surprise": ["orc"]}, _state(), pcs, foes, 1) == ()  # PCs only
    assert _parse_surprise({"surprise": ["player", "orc"]}, _state(), pcs, foes, 1) == ()
    assert _parse_surprise({"surprise": ["ghost"]}, _state(), pcs, foes, 1) == ()
    assert _parse_surprise({"surprise": ["player"]}, _state(), pcs, (), 1) == ()  # no fight
    on = _state({"round": 2, "pcs": pcs, "fighters": [], "cards": {}})
    assert _parse_surprise({"surprise": ["player"]}, on, pcs, foes, 1) == ()  # already on


def test_a_surprise_turn_replays_from_its_seed(tmp_path: Path) -> None:
    session = _session(tmp_path, fight=False)
    view = session.start_turn(_intent(["player"]))
    view = session.choose("card", "6")
    while isinstance(view, WaitingView):
        view = session.choose(None)
    with MemoryStore(session.path) as store:
        (event,) = list(store.iter_events())
        _, _, player, state = store.load_campaign()
    with MemoryStore(tmp_path / "scratch.sqlite3") as scratch:
        again = replay(
            event, state, ruleset=session.ruleset, memory=scratch,
            prompts=TurnPrompts.load(), player_id=player,
        )  # fmt: skip
    assert again.event.rolls == event.rolls
    assert again.state.fight["cards"]["player"] == 6
    assert sorted(again.state.fight["cards"]) == sorted([*PCS, "orc"])


def _event(session: CampaignSession) -> Event:
    with MemoryStore(session.path) as store:
        return list(store.iter_events())[-1]
