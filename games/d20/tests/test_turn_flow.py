"""A turn holds one movement and one action, in any order, split if need be (D-056, #178)."""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

import pytest
from aigm_d20 import fight as fights
from aigm_d20 import with_rules_pack

from aigm.core import FIGHT_TARGET
from aigm.dice import Dice, Roll
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPrompts, replay
from aigm.ruleset import Action, Foe, IntentError, Pick, Resolution, StateDelta
from aigm.session import CampaignSession, TurnView, WaitingView, fake_providers

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "sample"
RS = with_rules_pack(SAMPLE)
ORC = {"kind": "character", "name": "Orc", "hp": 30, "max_hp": 30, "attack": 19, "damage": 4}


class Scripted(Dice):
    def __init__(self, *results: int) -> None:
        super().__init__(0)
        self._results = list(results)

    def roll(
        self, count: int, sides: int, label: str = "", by: str | None = None
    ) -> tuple[int, ...]:
        if not self._results:
            return super().roll(count, sides, label)
        rolled = tuple(self._results.pop(0) for _ in range(count))
        self.log.append(Roll(label, sides, rolled))
        return rolled


def _session(
    tmp_path: Path, meters: int, factory=fake_providers, **player: object
) -> CampaignSession:
    """Wren (card 1) against an orc (card 2) ``meters`` away."""
    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    path = data / "fight.sqlite3"
    CampaignSession.create(
        path, "d20", "Wren", 5, providers_factory=factory, rules_pack="sample",
        data_dir=data,
    )  # fmt: skip
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["orc"] = ORC
        state["entities"]["player"].update(player)
        state["scene"]["present"].append("orc")
        fight = fights.join(None, ["player", "orc"], ["player"], Dice(1))
        fight = fights.with_distance({**fight, "cards": {"player": 1, "orc": 2}}, "orc", meters)
        state["fight"] = fight
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    return CampaignSession.open(path, providers_factory=factory, data_dir=data)


def _play(session: CampaignSession, button: str, option: str | None = None) -> list[str]:
    view = session.press_turn(button, option)
    while isinstance(view, WaitingView):
        view = session.choose(None)
    assert isinstance(view, TurnView)
    return [roll.label for roll in view.rolls]


def _buttons(session: CampaignSession) -> dict:
    return {b.id: b for b in session.panel("player").buttons}


def _fight(session: CampaignSession) -> dict:
    return session._state.fight  # noqa: SLF001


def test_move_attack_move_in_one_turn_with_an_evade_roll_on_leaving(tmp_path: Path) -> None:
    session = _session(tmp_path, 6)
    assert "Orc attack" not in _play(session, "move_in", "orc")  # 6 of 10 m: the turn goes on
    assert fights.distance(_fight(session), "orc") == 0
    row = {r.id: r.detail for r in session.panel("player").rows}["player"]
    assert "4 m left to move" in row and _buttons(session)["hold"].label == "End my turn"
    assert not _buttons(session)["wait"].enabled  # the turn has begun
    labels = _play(session, "attack", "orc")
    assert "Blades attack" in labels and "Orc attack" not in labels
    assert not _buttons(session)["attack"].enabled  # one action a turn
    labels = _play(session, "move_away")  # the last 4 m: leaving melee takes the evade roll
    assert labels[0] == "Evading roll"
    # Movement and action used: the turn is over. The orc, 4 m off, closes in and strikes.
    assert "Orc attack" in labels and fights.distance(_fight(session), "orc") == 0
    assert _fight(session)["round"] == 2 and _fight(session)["turn"] is None


def test_attack_then_move_away_and_the_turn_replays(tmp_path: Path) -> None:
    session = _session(tmp_path, 0)
    assert "Orc attack" not in _play(session, "attack", "orc")
    labels = _play(session, "move_away")
    assert labels[0] == "Evading roll" and "Orc attack" in labels
    with MemoryStore(session.path) as store:
        events = list(store.iter_events())
        _, _, player, before = store.load_campaign()
    with MemoryStore(tmp_path / "scratch.sqlite3") as scratch:
        again = replay(
            events[0], before, ruleset=session.ruleset, memory=scratch,
            prompts=TurnPrompts.load(), player_id=player,
        )  # fmt: skip
    assert again.event.rolls == events[0].rolls
    assert again.event.resolution == events[0].resolution


def test_done_ends_the_turn_after_moving_only(tmp_path: Path) -> None:
    session = _session(tmp_path, 25)
    assert "Orc attack" not in _play(session, "move_in", "orc")
    assert _buttons(session)["attack"].enabled is False  # 15 m off, no movement left
    assert _fight(session)["turn"]["moved"] == 10
    _play(session, "hold")
    assert _fight(session)["round"] == 2 and _fight(session)["turn"] is None


def test_a_dash_takes_the_action_and_doubles_the_movement(tmp_path: Path) -> None:
    session = _session(tmp_path, 12)
    assert "Orc attack" not in _play(session, "dash_in", "orc")  # 12 of 20 m
    assert fights.distance(_fight(session), "orc") == 0
    assert not _buttons(session)["attack"].enabled and not _buttons(session)["dash_away"].enabled
    labels = _play(session, "move_away")  # the 8 m left of the dash: the turn is over
    assert labels[0] == "Evading roll" and "Orc attack" in labels
    whole = _session(tmp_path / "whole", 25)
    assert "Orc attack" in _play(whole, "dash_in", "orc")  # all 20 m used: the orc's turn
    again = _session(tmp_path / "again", 0)
    _play(again, "attack", "orc")
    assert not _buttons(again)["dash_away"].enabled  # the action is used
    with pytest.raises(IntentError, match="action"):
        again.press_turn("dash_away")


def test_closing_in_to_attack_uses_the_movement() -> None:
    state = _state(meters=7)
    action = RS.press("pc", "attack", "orc", state)
    result = RS.resolve(action, state, Scripted(5, 4, 3))
    assert result.details["closed"] == 7
    after = RS.resolve_attacks(action, result, _applied(state, result), Scripted())
    (fight,) = [d.value for d in after.deltas if d.target == FIGHT_TARGET][-1:]
    assert fight["turn"]["moved"] == 7 and fight["turn"]["action"] is True
    assert after.details["attacks"] == []  # 3 m are left: the turn goes on
    assert "turn goes on" in RS.narration_brief(after)


def test_a_characters_own_movement_replaces_the_packs_and_foes_move_their_own() -> None:
    state = _state(meters=25)
    state["entities"]["pc"]["movement"] = 4
    moved = RS.resolve(RS.press("pc", "move_in", "orc", state), state, Dice(1))
    assert moved.details["moved"] == 4
    assert RS.validate_delta(_delta("movement", 6), state)
    assert not RS.validate_delta(_delta("movement", -1), state)
    state["entities"]["orc"]["movement"] = 3
    far = RS.resolve_attacks(Action("hold", "pc", foes=(Foe("orc"),)), None, state, Dice(1))
    assert far.details["moves"] == [{"name": "Orc", "meters": 22}]


def test_help_on_an_attack_gives_a_boon_and_spends_the_helpers_turn() -> None:
    state = _state(meters=0, friend=True)
    attack = next(b for b in RS.panel("pc", state).buttons if b.id == "attack")
    helped = json.dumps(["orc", None, "bram"])
    assert (helped, "Orc, helped by Bram") in attack.options
    action = RS.press("pc", "attack", helped, state)
    result = RS.resolve(action, state, Scripted(5, 9, 4, 3))
    assert ["Boon", "help from Bram"] in result.details["slip"]
    fight = next(d.value for d in result.deltas if d.target == FIGHT_TARGET)
    assert "bram" in fight["reacted"] and result.details["acting"] == ["bram"]
    spent = {**state, "fight": fight}
    with pytest.raises(IntentError, match="already used"):
        RS.resolve(action, spent, Dice(1))
    topple = next(b for b in RS.panel("pc", state).buttons if b.id == "topple")
    assert (helped, "Orc, helped by Bram") in topple.options


def test_crouch_and_stand_are_free_once_a_turn_and_a_foe_hits_the_prone_harder() -> None:
    state = _state(meters=0)
    crouch = RS.resolve(RS.press("pc", "crouch", None, state), state, Dice(1))
    state = _applied(state, crouch)
    assert fights.is_prone(state["fight"], "pc")
    after = RS.resolve_attacks(Action("crouch", "pc", foes=(Foe("orc"),)), crouch, state, Dice(1))
    state = _applied(state, after)
    assert state["fight"]["turn"]["free"] == ["crouch"] and after.details["attacks"] == []
    buttons = {b.id: b for b in RS.panel("pc", state).buttons}
    assert not buttons["crouch"].enabled and buttons["stand"].enabled
    assert buttons["attack"].enabled and not buttons["move_away"].enabled  # stand up first
    with pytest.raises(IntentError, match="once a turn"):
        RS.resolve(Action("crouch", "pc"), state, Dice(1))
    stand = RS.resolve(RS.press("pc", "stand", None, state), state, Dice(1))
    assert not fights.is_prone(_applied(state, stand)["fight"], "pc")


def test_a_foe_attacking_someone_prone_rolls_with_a_boon_and_the_extra_die() -> None:
    state = _state(meters=0)
    state["fight"] = fights.with_prone({**state["fight"], "cards": {"pc": 2, "orc": 1}}, "pc", True)
    action = Action("hold", "pc", foes=(Foe("orc"),))
    dice = Scripted(15, 5, 2, 3)  # a boon keeps 5 of 15 and 5: a hit; d4 2, prone d6 3
    picks = {"picks": [{"choice": "take", "option": None, "defence": True}]}
    hit = RS.resolve_attacks(action, _resolution(picks), state, dice)
    assert [r.label for r in dice.log][:3] == ["Orc attack", "Orc damage", "Orc prone damage"]
    assert hit.details["attacks"][0]["damage"] == 2 + 3 - 1  # less Leather's 1


@pytest.mark.parametrize(("way", "change"), [("farther", 2), ("same", 0), ("closer", -2)])
def test_shove_in_any_direction(way: str, change: int) -> None:
    state = _state(meters=0, MIG=11)
    state["fight"] = fights.with_distance(state["fight"], "orc", 2)
    action = RS.press("pc", "attack", "orc", state)
    result = RS.resolve(action, state, Scripted(5, 4, 3))
    (shove,) = [c for c in RS.choices(action, result, state) if c.id == "shove"]
    assert [o for o, _ in shove.options] == ["farther", "same", "closer"]
    shoved = RS.choose(action, result, Pick("shove", way), state, Scripted())
    fight = [d.value for d in shoved.deltas if d.target == FIGHT_TARGET][-1]
    assert fights.distance(fight, "orc") == 2 + change
    assert "shoved" in RS.narration_brief(shoved)


def _state(meters: int = 0, friend: bool = False, **orc: object) -> dict:
    pcs = ["pc", "bram"] if friend else ["pc"]
    fight = fights.join(None, [*pcs, "orc"], pcs, Dice(1))
    fight = fights.with_distance({**fight, "cards": {"pc": 1, "bram": 3, "orc": 2}}, "orc", meters)
    entities = {
        "pc": {"kind": "character", **RS.new_character({"name": "Wren"})},
        "orc": {**ORC, **orc},
    }
    if friend:
        entities["bram"] = {"kind": "character", **RS.new_character({"name": "Bram"})}
    return {
        "scene": {"location": None, "present": [*pcs, "orc"], "summary": ""},
        "party": pcs,
        "fight": fight,
        "entities": entities,
    }


def _applied(state: dict, result) -> dict:
    """The state with the result's fight and HP changes (enough for these tests)."""
    state = {**state, "entities": {k: dict(v) for k, v in state["entities"].items()}}
    for delta in result.deltas:
        if delta.target == FIGHT_TARGET:
            state["fight"] = delta.value
        elif delta.op == "set" and delta.path in ("hp", "dead"):
            state["entities"][delta.target][delta.path] = delta.value
    return state


def _delta(path: str, value: object) -> StateDelta:
    return StateDelta("set", "pc", path, value)


def _resolution(details: dict) -> Resolution:
    return Resolution(True, "", details=details)


def test_a_refused_typed_order_keeps_the_turn(tmp_path: Path) -> None:
    intent = '{"kind":"attack","params":{"target":"ghost"},"foes":[{"id":"orc"}]}'

    def typed(_text: str) -> Providers:
        usage = Usage(1, 1, 0.001)
        return Providers(
            FakeProvider([Completion(intent, usage)]),
            FakeProvider([Completion("It happens.", usage)]),
            FakeProvider([Completion('{"deltas":[]}', usage)]),
        )

    session = _session(tmp_path, 0, factory=typed)
    _play(session, "crouch")
    view = session.start_turn("I stab the ghost")
    assert isinstance(view, TurnView) and "Orc attack" not in [r.label for r in view.rolls]
    assert _fight(session)["round"] == 1 and _fight(session)["turn"]["free"] == ["crouch"]


def test_a_helper_who_cannot_fight_cannot_help() -> None:
    state = _state(meters=0, friend=True)
    state["entities"]["bram"]["hp"] = 0
    action = Action("attack", "pc", {"target": "orc", "helper": "bram"})
    with pytest.raises(IntentError, match="can't help"):
        RS.resolve(action, state, Dice(1))
    assert not RS.validate_delta(StateDelta("create", "pc", "movement", 99), state)
