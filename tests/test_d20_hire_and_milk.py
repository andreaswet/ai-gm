"""A hired bodyguard (ch6-59) and animals that give milk each day (ch6-63)."""

from __future__ import annotations

from test_d20_injuries import RS, _apply, _state

from aigm.dice import Dice
from aigm.ruleset import Action
from aigm.rulesets.d20 import DAY, _Changes, food, trade


def test_a_hired_guard_fights_with_the_party_until_the_hire_ends() -> None:
    state = _state(coins={"crown": 5})
    deal = {"trader": "osk", "item": "Hired guard", "count": 2}
    hired = RS.resolve(Action("buy", "pc", deal), state, Dice(1))
    assert "guards the party for 2 days" in hired.summary
    after = _apply(state, hired)
    osk = after["entities"]["osk"]
    assert osk["companion"] is True and osk["foe_kind"] == "reeve" and osk["hp"] > 0
    assert osk[trade.HIRED] == {"by": "pc", "until": 2 * DAY}
    changes = _Changes(after)
    assert trade.expire(after, changes, DAY) == []
    assert trade.expire(after, changes, 2 * DAY) == ["Osk's hire as a bodyguard ends"]
    assert changes["osk"]["companion"] is False


def test_a_goat_gives_milk_each_new_day() -> None:
    state = _state(items={"Goat": 2})
    changes = _Changes(state)
    assert food.daily(RS, state, changes, DAY // 2, Dice(1)) == []
    lines = food.daily(RS, state, changes, 2 * DAY, Dice(1))
    assert lines == ["Wren gets 4 Goat milk"] and changes["pc"]["items"]["Goat milk"] == 4


def test_a_daily_yield_can_be_a_dice_roll() -> None:  # issue #459
    from dataclasses import replace

    from aigm.rulesets.d20 import D20

    goat = replace(RS.pack.items["Goat"], daily=("Goat milk", 1, 4))
    rs = D20(replace(RS.pack, items={**RS.pack.items, "Goat": goat}))
    got = set()
    for seed in range(30):
        state = _state(items={"Goat": 1})
        changes, dice = _Changes(state), Dice(seed)
        food.daily(rs, state, changes, DAY, dice)
        milk = changes["pc"]["items"]["Goat milk"]
        assert 1 <= milk <= 4 and [r.label for r in dice.log] == ["Goat gives Goat milk"]
        again = _Changes(_state(items={"Goat": 1}))
        food.daily(rs, state, again, DAY, Dice(seed))
        assert again["pc"]["items"]["Goat milk"] == milk  # replayable from the seed
        got.add(milk)
    assert len(got) > 1
