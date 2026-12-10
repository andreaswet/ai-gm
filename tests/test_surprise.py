"""Surprise (book p. 41, D-047): those who attack by surprise as a fight begins choose their
round 1 cards; everyone else draws from the cards left; round 2 draws as usual."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from test_shared_rounds import PCS
from test_shared_rounds import _session as _shared_session

from aigm.core import Event, GameState
from aigm.dice import Dice
from aigm.memory import MemoryStore
from aigm.pipeline import TurnPrompts, replay
from aigm.pipeline.intent import _parse_surprise
from aigm.ruleset import Action, Foe
from aigm.rulesets.d20 import D20
from aigm.rulesets.d20 import fight as fights
from aigm.session import CampaignSession, WaitingView


def _session(tmp_path: Path, fight: bool = True) -> CampaignSession:
    """The shared-rounds party, with no sneak roll first: these tests are about the cards
    (D-047); the Sneaking roll is tested in ``test_d20_sneak_attacks.py``."""
    session = _shared_session(tmp_path, fight)
    ruleset = session.ruleset
    assert isinstance(ruleset, D20)
    ruleset.pack = replace(ruleset.pack, sneak_skill=None)
    return session


def _intent(surprise: list[str], foes: tuple[str, ...] = ("orc",)) -> str:
    return json.dumps(
        {
            "kind": "freeform",
            "actor": "player",
            "foes": [{"id": f} for f in foes],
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


def test_surprising_foes_take_the_lowest_cards_and_act_first(tmp_path: Path) -> None:
    session = _session(tmp_path, fight=False)
    view = session.start_turn(_intent(["orc", "orc2"], ("orc", "orc2")))
    while isinstance(view, WaitingView):
        assert view.choices[0].id != "card"  # the party picks nothing
        view = session.choose(None)
    attacks = [r.label for r in view.rolls if r.label.endswith(" attack")]
    fight = session._state.fight  # noqa: SLF001
    assert {fight["cards"]["orc"], fight["cards"]["orc2"]} == {1, 2}
    assert attacks[:2] == ["Orc attack", "Early attack"]  # both before any of the party


def test_a_group_that_surprises_takes_one_card() -> None:
    taken, pending = D20._surprise_cards(  # noqa: SLF001
        Action(
            "hold", "p", foes=(Foe("g1"), Foe("g2"), Foe("boss")), surprise=("g1", "g2", "boss")
        ),
        [],
        [],
        {"g1": "goblin", "g2": "goblin"},
        ask=True,
    )
    assert pending is None
    assert taken == {"g1": 1, "g2": 1, "boss": 2}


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
    assert _parse_surprise({"surprise": ["orc"]}, _state(), pcs, foes, 1) == ("orc",)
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


def test_surprising_foes_leave_a_card_for_every_player_character() -> None:
    foes = tuple(Foe(f"f{n}") for n in range(9))
    taken, _ = D20._surprise_cards(  # noqa: SLF001
        Action("hold", "p", foes=foes, surprise=tuple(f.id for f in foes)), [], [], {}, True, 6
    )
    assert sorted(taken.values()) == [1, 2, 3, 4]  # six cards left for six characters
    pcs = [f"p{n}" for n in range(6)]
    cards = fights.draw_cards([*pcs, *(f.id for f in foes)], pcs, Dice(3), chosen=taken)
    assert all(p in cards for p in pcs) and len({cards[p] for p in pcs}) == 6


def test_an_ambush_by_foes_lets_each_player_character_roll_to_notice(tmp_path: Path) -> None:
    """Foes springing an ambush (book p. 43, D-118): each party member rolls awareness;
    whoever fails draws one of the bottom cards left."""
    session = _session(tmp_path, fight=False)
    view = session.start_turn(_intent(["orc", "orc2"], ("orc", "orc2")))
    while isinstance(view, WaitingView):
        view = session.choose(None)
    notices = [r for r in view.rolls if r.label.endswith("to notice an ambush")]
    assert len(notices) == len(PCS)
    fight = session._state.fight  # noqa: SLF001
    assert {fight["cards"]["orc"], fight["cards"]["orc2"]} == {1, 2}
    assert len(set(fight["cards"].values())) == len(fight["cards"])
