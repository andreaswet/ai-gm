"""The watch helps someone attacked where the law keeps order (D-279, #998)."""

from __future__ import annotations

import pytest
from test_d20_dr_core import _fight_on_the_dock, _play
from test_d20_dr_ground import _state as _board
from test_law import SAMPLE, _state

from aigm import registry
from aigm.core import Entity, GameState
from aigm.dice import Dice
from aigm.pipeline.law import helped, law_brief
from aigm.pipeline.watch import LAST_ROUND, WATCH, watch_deltas
from aigm.ruleset import ALLY, START_FOE, Action, Foe, Resolution
from aigm.rulesets.d20_dr import defeat
from aigm.rulesets.d20_dr.sheet import Changes

DR = registry.load("d20_dr", SAMPLE.parent / "d20_dr-sample")
BLOW = Resolution(True, "", details={"attack": {"name": "Wren", "target": "Hob"}})
NO_BLOW = Resolution(True, "")


def _apply(state: GameState, deltas: list) -> GameState:
    from aigm.core import apply_deltas

    return apply_deltas(state, deltas)


def _fight(
    status="settled",
    results=(NO_BLOW,),
    ruleset=DR,
    seed=0,
    foe=None,
    at="market",
    named=("baker",),
):
    """The rounds of a fight with the baker, until the watch comes or it is too late."""
    before = _state(status=status)
    before.scene.location = at
    before.entities["baker"].attrs.update(foe or {})
    state, dice, texts = before.copy(), Dice(seed), []
    for done in range(1, LAST_ROUND + 3):
        state.fight = {"round": done + 1, "foes": ["baker"]}
        deltas, text = watch_deltas(
            before, state, list(named), list(results), ruleset, dice, "come: $law", "gone"
        )
        state = _apply(state, deltas)
        texts.append(text)
        before = state.copy()
    return state, texts, dice


def _comes(**case) -> int:
    return sum(bool(helped(_fight(seed=s, **case)[0])) for s in range(40))


def test_they_come_after_a_round_or_two_or_not_at_all() -> None:
    assert 20 < _comes() < 40  # three in four
    came = [next((n for n, t in enumerate(_fight(seed=s)[1]) if t), None) for s in range(40)]
    assert set(came) == {0, 1, None}
    state, texts, dice = _fight(seed=came.index(0))
    assert texts[0] == "\ncome: the town watch" and texts[1:] == ["", "", ""]
    assert len(dice.log) == 1 and "watch_of_town" in state.scene.present


@pytest.mark.parametrize(
    "case",
    [
        {"status": "wanted"},
        {"results": (BLOW,)},
        {"at": "wilds"},
        {"foe": {"role": "town guard"}},
        {"foe": {"role": "town guard"}, "named": ()},
        {"ruleset": registry.load("simple_d6")},
    ],
    ids=[
        "wanted",
        "struck first",
        "no law",
        "foes are the law",
        "foes are the law, not named again",
        "rules without it",
    ],
)
def test_they_never_come(case) -> None:
    assert _comes(**case) == 0


def test_striking_an_enemy_who_was_waiting_is_no_first_blow() -> None:
    assert _comes(results=(BLOW,), foe={START_FOE: "thug"}) > 20


def test_they_leave_with_the_fight_and_the_law_does_not_also_come() -> None:
    state = next(s for n in range(40) if helped(s := _fight(seed=n)[0]))
    state.fight = {**state.fight, "round": 5}
    assert "arrive" not in law_brief(state, DR, DR.clock_units(), DR.coin_units())
    before, state.fight = state.copy(), None
    deltas, text = watch_deltas(before, state, [], [], DR, Dice(1), "come", "gone")
    after = _apply(state, deltas)
    assert text == "\ngone" and not helped(after)
    assert "watch_of_town" not in after.scene.present and not after.campaign


def test_they_do_not_follow_a_party_that_walks_away_from_the_fight(tmp_path) -> None:
    state = _fight_on_the_dock(DR)
    state.add(Entity("watch_of_dock", "character", {"name": "The watch", ALLY: True, "hp": 8}))
    state.scene.present.append("watch_of_dock")
    state.campaign = {WATCH: {"struck": False, "round": 1}}
    away = _play(DR, tmp_path, state, "I run up the lane.", {"kind": "freeform"}, "lane")
    assert away.fight is None and not helped(away) and WATCH not in (away.campaign or {})
    assert "watch_of_dock" not in away.scene.present


@pytest.mark.parametrize("board", [True, False], ids=["board", "no board"])
def test_an_ally_strikes_a_foe_each_round_by_the_rules(board) -> None:
    state = _board(DR, "A1", "F1")
    state["entities"]["ally"] = {"kind": "character", "name": "The watch", ALLY: True}
    state["scene"] = {"present": ["pc", "foe", "ally"]}
    if not board:
        del state["fight"]["board"]
    stub = Action("freeform", "pc", foes=(Foe("foe"),))

    def play(seed: int) -> Resolution:
        return DR.resolve_attacks(stub, Resolution(True, ""), state, Dice(seed), "after")

    rounds = [play(seed) for seed in range(20)]
    notes = [" ".join(r.details["notes"]) for r in rounds]
    assert all("The watch strikes at Thug" in n for n in notes)
    hurt = [d.value for r in rounds for d in r.deltas if (d.target, d.path) == ("foe", "hp")]
    assert hurt and all(hp < 20 for hp in hurt)
    assert play(3) == play(3)
    if board:
        at = [d for d in rounds[0].deltas if d.target == "@fight"][-1].value["board"]["at"]
        assert "ally" in at
    state["entities"]["ally"]["hp"] = 5
    state["entities"]["pc"]["out_until"] = 9
    assert DR.allies(state) == ["ally"]
    assert not defeat.lost(Changes(state), state, ["pc"], DR.pack)
