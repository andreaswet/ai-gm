"""Severe injuries with lasting effects, baths and lost mementos (issue #407)."""

from __future__ import annotations

from pathlib import Path

import pytest
from aigm_d20 import D20, trade
from aigm_d20 import fight as fights
from aigm_d20.pack import load_rules_pack

from aigm import registry
from aigm.core import GameState
from aigm.core.delta import apply_delta
from aigm.dice import Dice, Roll
from aigm.ruleset import JSON, Action, IntentError, Resolution

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)
RIBS = {"text": "cracked ribs", "bane": ["MIG", "FIN"], "hurt": [1, 4]}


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


def _state(fight: bool = False, **pc: object) -> JSON:
    wren = {"kind": "character", **RS.new_character({"name": "Wren"}), **pc}
    orc = {"kind": "character", "name": "Orc", "hp": 12, "max_hp": 12, "attack": 20}
    state = {
        "turn": 9,
        "clock": 0,
        "scene": {"location": None, "present": ["pc", "osk", "orc"], "summary": ""},
        "entities": {"pc": wren, "osk": {"kind": "character", "name": "Osk"}, "orc": orc},
    }
    if fight:
        state["fight"] = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    return state


def _apply(state: JSON, result: Resolution) -> JSON:
    game = GameState.from_json(state)
    for delta in result.deltas:
        game = apply_delta(game, delta)
    return game.to_json()


def test_the_pack_checks_the_injury_effects(tmp_path: Path) -> None:
    text = (SAMPLE / "rules.toml").read_text()
    for old, new in (
        ('bane = ["MIG", "FIN"], hurt = [1, 4]', "hurt = [1, 4]"),
        ('bane = ["FIN"], movement = "half"', 'bane = ["FIN"], movement = "slow"'),
        ("loss = { max_wp = 1 }, weakness = true", "days = [1, 6], weakness = true"),
    ):
        assert old in text
        (tmp_path / "rules.toml").write_text(text.replace(old, new, 1))
        with pytest.raises(ValueError):
            load_rules_pack(tmp_path)


def test_a_hurting_injury_deals_its_dice_on_each_roll_of_its_attributes() -> None:
    state = _state(injuries=[RIBS])
    hp = state["entities"]["pc"]["hp"]
    wits = RS.resolve(Action("test", "pc", {"skill": "WIT"}), state, Scripted(5, 3))
    assert "injury_hurt" not in wits.details
    mig = RS.resolve(Action("test", "pc", {"skill": "MIG"}), state, Scripted(5, 5, 3))
    assert _apply(state, mig)["entities"]["pc"]["hp"] == hp - 3
    assert "cracked ribs hurts with the effort: 3 damage" in RS.narration_brief(mig)


def test_a_bad_leg_halves_movement_and_a_lost_toe_takes_meters() -> None:
    whole = RS._movement(_state()["entities"]["pc"])  # noqa: SLF001
    assert whole
    knee = {"text": "a twisted knee", "movement": "half"}
    toe = {"text": "a crushed toe", "movement": 2}
    assert RS._movement(_state(injuries=[knee])["entities"]["pc"]) == whole // 2  # noqa: SLF001
    assert RS._movement(_state(injuries=[toe])["entities"]["pc"]) == whole - 2  # noqa: SLF001


def test_a_one_handed_injury_forbids_a_two_handed_weapon() -> None:
    arm = {"text": "a splinted arm", "one_hand": True}
    state = _state(fight=True, injuries=[arm], weapon="Hookblade", MIG=18)
    with pytest.raises(IntentError, match="two-handed weapon with a splinted arm"):
        RS.resolve(Action("attack", "pc", {"target": "orc"}), state, Dice(1))
    fine = _state(fight=True, injuries=[arm])
    RS.resolve(Action("attack", "pc", {"target": "orc"}), fine, Dice(1))


def test_a_changed_personality_gives_a_new_weakness() -> None:
    state = _state(
        hp=0, death={"ok": 2, "fail": 0, "fresh": False}, weakness="Afraid of deep water"
    )
    # Death roll 4 (success), HP die 2, check 17 fails, table 18 (the scar), weakness pick 1.
    result = RS.upkeep(state, Scripted(4, 2, 17, 18, 1))
    assert result is not None
    pc = _apply(state, result)["entities"]["pc"]
    assert pc["weakness"] == "Can't keep a secret" and pc["injuries"][0]["text"] == "a lasting scar"


def test_nightmares_bring_a_fear_roll_after_a_shift_of_sleep() -> None:
    dream = {"text": "bad dreams", "nightmares": True}
    state = _state(injuries=[dream], armor=None)
    rest = {
        "unit": "shift",
        "interrupted": False,
        "reason": "a quiet night",
        "safe": True,
        "safety_reason": "a locked room",
        "where": "inn",
    }
    result = RS.resolve(Action("rest", "pc", rest), state, Dice(3))
    assert result.success and "nightmares from bad dreams" in result.summary
    assert result.details["fear"]


def test_a_bath_heals_a_condition_once_a_day() -> None:
    state = _state(conditions=["exhausted", "angry"], coins={"crown": 1})
    deal = {"trader": "osk", "item": "Hot bath"}
    first = RS.resolve(Action("buy", "pc", deal), state, Dice(1))
    after = _apply(state, first)
    assert after["entities"]["pc"]["conditions"] == ["angry"] and "heals exhausted" in first.summary
    with pytest.raises(IntentError, match="once in 1 days"):
        RS.resolve(Action("buy", "pc", deal), after, Dice(1))
    after["clock"] = 4 * 90 * 24  # the next day
    again = _apply(after, RS.resolve(Action("buy", "pc", deal), after, Dice(1)))
    assert again["entities"]["pc"]["conditions"] == [] and trade.GROOMED in again["entities"]["pc"]


def test_a_lost_memento_is_replaced_at_the_end_of_the_session() -> None:
    state = _state(memento="A cracked whistle", session={"n": 1, "since": 0})
    state["turn"] = 400
    params = {"obstacle": [], "gave_in": [], "overcame": [], "reason": "quiet"}
    kept = RS.resolve(Action("end_session", "pc", params), state, Scripted(*[1] * 20))
    assert not [d for d in kept.deltas if d.path == "memento"]
    lost = {**params, "memento_lost": ["pc"]}
    result = RS.resolve(Action("end_session", "pc", lost), state, Scripted(2, *[1] * 20))
    (delta,) = [d for d in result.deltas if d.path == "memento"]
    assert delta.value == "A letter never sent"


def test_an_injury_can_bane_one_skill_only() -> None:  # issue #454
    nose = {"text": "a broken nose", "days": 3, "until": 3 * 86400, "bane": ["Stories"]}
    state = _state(injuries=[nose])
    told = RS.resolve(Action("test", "pc", {"skill": "Stories"}), state, Dice(1))
    assert ["Bane", "a broken nose (injury)"] in told.details["slip"]
    spotted = RS.resolve(Action("test", "pc", {"skill": "Noticing"}), state, Dice(1))
    assert ["Bane", "a broken nose (injury)"] not in spotted.details["slip"]  # same attribute
    healed = RS.resolve(Action("test", "pc", {"skill": "Stories"}), _state(), Dice(1))
    assert not any("broken nose" in str(line) for line in healed.details["slip"])


def test_a_lasting_injury_can_lower_a_skill_for_good(tmp_path: Path) -> None:  # issue #454
    text = (SAMPLE / "rules.toml").read_text()
    (tmp_path / "rules.toml").write_text(
        text.replace("loss = { max_wp = 1 }, weakness = true", "loss = { Sneaking = 2 }")
    )
    rs = D20(load_rules_pack(tmp_path))
    wren = {"kind": "character", **rs.new_character({"name": "Wren"})}
    wren["skills"] = {**wren["skills"], "Sneaking": 9}
    state = {
        "turn": 9,
        "clock": 0,
        "scene": {"location": None, "present": ["pc"], "summary": ""},
        "entities": {"pc": {**wren, "hp": 0, "death": {"ok": 2, "fail": 0, "fresh": False}}},
    }
    # Death roll 4 (success), HP die 2, check 17 fails, table 18 (the lasting row).
    result = rs.upkeep(state, Scripted(4, 2, 17, 18))
    assert result is not None
    saved = GameState.from_json(_apply(state, result)).to_json()  # survives save and load
    assert saved["entities"]["pc"]["skills"]["Sneaking"] == 7
    both = "loss = { Sneaking = 2, max_wp = 1 }"
    (tmp_path / "rules.toml").write_text(
        text.replace("loss = { max_wp = 1 }, weakness = true", both)
    )
    rs = D20(load_rules_pack(tmp_path))
    result = rs.upkeep(state, Scripted(4, 2, 17, 18))
    assert result is not None
    pc = _apply(state, result)["entities"]["pc"]
    assert pc["skills"]["Sneaking"] == 7 and pc["wp"] <= pc["max_wp"] == wren["max_wp"] - 1
    (tmp_path / "rules.toml").write_text(
        text.replace("loss = { max_wp = 1 }, weakness = true", "loss = { Juggling = 2 }")
    )
    with pytest.raises(ValueError, match="skills"):
        load_rules_pack(tmp_path)
