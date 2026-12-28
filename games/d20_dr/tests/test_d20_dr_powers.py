"""Powers, hunger and daily luck that features give (#488)."""

from __future__ import annotations

from pathlib import Path

import pytest
from aigm_d20_dr import D20DR, with_rules_pack
from aigm_d20_dr.sheet import DAY, HOUR

from aigm.dice import Dice
from aigm.dice import Roll as DiceRoll
from aigm.ruleset import Action, IntentError

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "d20_dr-sample"


class Script(Dice):
    def __init__(self, *values: int) -> None:
        super().__init__(0)
        self.values = list(values)

    def roll(
        self, count: int, sides: int, label: str = "", by: str | None = None
    ) -> tuple[int, ...]:
        if self.values:
            out = tuple(self.values.pop(0) for _ in range(count))
            assert all(1 <= v <= sides for v in out), (label, out, sides)
            self.log.append(DiceRoll(label, sides, out))
            return out
        return super().roll(count, sides, label)


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _state(rs: D20DR, features: list[str], clock: int = 0, **ann) -> dict:
    base = {**rs.new_character({"name": "Ann"}), "spirit": 1, "kind": "character"}
    base.update({"hp": 3, "max_hp": 10, "features": features, **ann})
    rat = {"kind": "character", "name": "Rat", "hp": 20, "max_hp": 20, "armor": 0}
    return {
        "entities": {"ann": base, "rat": rat},
        "party": ["ann"],
        "scene": {"location": "deck", "present": ["ann", "rat"]},
        "clock": clock,
    }


def _use(rs, state, power, dice, **params):
    return rs.resolve(Action("use_power", "ann", {"power": power, **params}), state, dice)


def _hp(done, eid):
    return next(d.value for d in reversed(done.deltas) if d.target == eid and d.path == "hp")


def test_a_power_tests_spirit_and_works_once_a_night(rs):
    # Night starts at sunset (half a day). Spirit d20 13 + 1 vs DR 14, then d12 7.
    state = _state(rs, ["drowned voice"], clock=DAY // 2)
    done = _use(rs, state, "Wail", Script(13, 7), targets=["rat"])
    assert done.success and done.details["test_label"] == "Wail"
    assert _hp(done, "rat") == 13
    used = next(d.value for d in done.deltas if d.path == "_powers")
    state["entities"]["ann"]["_powers"] = used
    again = _use(rs, state, "Wail", Script(20, 7), targets=["rat"])
    assert not again.success and "has used Wail tonight" in " ".join(again.details["notes"])
    state["clock"] = DAY + DAY // 2  # the next night
    assert _use(rs, state, "Wail", Script(14, 1), targets=["rat"]).success


def test_a_failed_test_spends_the_power(rs):
    state = _state(rs, ["drowned voice"], clock=DAY // 2)
    done = _use(rs, state, "Wail", Script(2), targets=["rat"])
    assert not done.success and "It fails." in done.details["notes"]
    assert any(d.path == "_powers" for d in done.deltas)


def test_only_the_features_powers(rs):
    with pytest.raises(IntentError, match="has these powers: Wail"):
        _use(rs, _state(rs, ["drowned voice"]), "Man blood", Dice(1))


def test_powers_in_a_group_share_their_limit(rs):
    state = _state(rs, ["thirst"], clock=HOUR * 3)
    done = _use(rs, state, "Beast blood", Script(2))
    assert _hp(done, "ann") == 5
    state["entities"]["ann"]["_powers"] = {"blood": 3}
    assert not _use(rs, state, "Man blood", Script(6)).success
    state["clock"] = HOUR * 4
    assert _hp(_use(rs, state, "Man blood", Script(6)), "ann") == 9


def test_no_rest_heal_stops_resting_and_treatment(rs):
    state = _state(rs, ["thirst"])
    rest = rs.resolve(Action("rest", "ann", {"length": "short"}), state, Dice(1))
    assert "can't heal by resting" in rest.summary
    assert not any(d.path == "hp" for d in rest.deltas)
    state["entities"]["ann"]["items"] = {k: 1 for k in rs.pack.treatment.items[:1]}
    treat = rs.resolve(Action("treat", "ann", {"target": "ann"}), state, Dice(1))
    assert treat.summary.endswith(": Ann can't heal this way")


def test_hunger_costs_hp_at_dawn_unless_they_fed(rs):
    state = _state(rs, ["rot"], clock=10)
    first = rs.upkeep(state, Dice(1))
    assert [d.value for d in first.deltas if d.path == "_dawn"] == [0]
    state["entities"]["ann"]["_dawn"] = 0
    # Fed on day 0: dawn of day 1 costs nothing.
    state["entities"]["ann"]["_fed"] = [0]
    assert not any(d.path == "hp" for d in rs.upkeep({**state, "clock": DAY + 5}, Dice(1)).deltas)
    # Not fed: d2 HP lost at the next dawn.
    del state["entities"]["ann"]["_fed"]
    hungry = rs.upkeep({**state, "clock": DAY + 5}, Script(2))
    assert _hp(hungry, "ann") == 1
    assert "Ann did not feed and loses 2 HP." in hungry.details["notes"]


def test_eating_feeds_and_a_brain_heals(rs):
    state = _state(rs, ["rot"], clock=DAY * 2 + 3)
    done = _use(rs, state, "Eat a brain", Script(3, 4))
    assert _hp(done, "ann") == 10 and any(d.path == "_fed" and d.value == [2] for d in done.deltas)


def test_feeding_after_an_unsettled_dawn_keeps_yesterdays_meal(rs):
    # Fed on day 0; the clock passed dawn mid-fight before upkeep settled it.
    state = _state(rs, ["rot"], clock=DAY, _dawn=0, _fed=[0])
    done = _use(rs, state, "Eat flesh", Dice(1))
    fed = next(d.value for d in done.deltas if d.path == "_fed")
    assert fed == [0, 1]
    state["entities"]["ann"]["_fed"] = fed
    assert not any(d.path == "hp" for d in rs.upkeep(state, Dice(1)).deltas)


def test_daily_luck_is_rolled_at_each_dawn(rs):
    state = _state(rs, ["cat luck"], clock=DAY * 3, luck=1, _dawn=2)
    done = rs.upkeep(state, Script(5))
    assert any(d.path == "luck" and d.value == 5 for d in done.deltas)
    assert "Ann has 5 luck today." in done.details["notes"]


def test_a_feature_must_name_known_powers(tmp_path):
    import shutil

    shutil.copytree(SAMPLE, tmp_path / "p")
    toml = tmp_path / "p" / "rules.toml"
    toml.write_text(toml.read_text().replace('powers = ["Wail"]', 'powers = ["Howl"]'))
    with pytest.raises(Exception, match="unknown \\['Howl'\\]"):
        with_rules_pack(tmp_path / "p")


def test_days_spent_dead_cost_no_hunger(rs):
    # Settled through dawn 3; died on day 3 unfed; dead through day 8; revived on day 9.
    dead = _state(rs, ["rot"], clock=DAY * 8 + 5, _dawn=3, dead=True, hp=0, died_at=DAY * 3 + 9)
    sets = {d.path: d.value for d in rs.upkeep(dead, Dice(1)).deltas}
    assert sets["_fed"] == [4, 5, 6, 7, 8] and "_dawn" not in sets
    # Revived on day 9 and unfed: dawn 10 costs day 3 (lived) and day 9 only.
    back = _state(rs, ["rot"], clock=DAY * 10 + 5, _dawn=3, _fed=sets["_fed"])
    done = rs.upkeep(back, Script(1, 1))
    assert done.details["notes"].count("Ann did not feed and loses 1 HP.") == 2


def test_feeding_after_a_revival_keeps_the_dead_days(rs):
    state = _state(rs, ["rot"], clock=DAY * 9 + 5, _dawn=3, _fed=[4, 5, 6, 7, 8])
    done = _use(rs, state, "Eat flesh", Dice(1))
    assert [d.value for d in done.deltas if d.path == "_fed"] == [[4, 5, 6, 7, 8, 9]]


def test_the_first_dawn_after_a_revival_still_rolls_luck(rs):
    alive = _state(rs, ["cat luck"], clock=DAY * 6 + 5, _dawn=5)
    assert any(d.path == "luck" for d in rs.upkeep(alive, Dice(1)).deltas)


def test_dying_for_a_moment_keeps_the_days_hunger(rs):
    dead = _state(rs, ["rot"], clock=DAY * 3 + DAY // 2, _dawn=3, dead=True, hp=0)
    dead["entities"]["ann"]["died_at"] = DAY * 3 + DAY // 2
    assert rs.upkeep(dead, Dice(1)) is None  # died today: the day began alive
    back = _state(rs, ["rot"], clock=DAY * 4 + 5, _dawn=3)
    done = rs.upkeep(back, Script(1))
    assert "Ann did not feed and loses 1 HP." in done.details["notes"]
