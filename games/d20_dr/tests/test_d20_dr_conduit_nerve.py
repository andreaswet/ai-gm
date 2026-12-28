"""A ritual the spirits bring each dawn, and a test of nerve as each fight starts (#488)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from aigm_d20_dr import D20DR, with_rules_pack
from aigm_d20_dr.sheet import DAY

from aigm.dice import Dice
from aigm.dice import Roll as DiceRoll
from aigm.ruleset import Action, Foe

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


def _state(rs: D20DR, features: list[str], clock: int = 10, **ann) -> dict:
    base = {**rs.new_character({"name": "Ann"}), "kind": "character", "strength": 0}
    base.update({"hp": 5, "max_hp": 10, "presence": 0, "features": features, **ann})
    rat = {"kind": "character", "name": "Rat", "hp": 20, "max_hp": 20}
    return {
        "entities": {"ann": base, "rat": rat},
        "party": ["ann"],
        "scene": {"location": "deck", "present": ["ann", "rat"]},
        "clock": clock,
    }


def _sets(done, eid="ann") -> dict:
    return {d.path: d.value for d in done.deltas if d.target == eid}


# --- a ritual from the spirits -----------------------------------------------------------


def test_the_spirits_bring_a_ritual_at_the_first_dawn(rs):
    state = _state(rs, ["spirit door"])
    done = rs.upkeep(state, Script(2))
    rituals = list(rs.pack.magic.rituals)
    assert _sets(done)["_gift"] == rituals[1]
    told = f"The spirits bring Ann a ritual for today: {rituals[1]}. Cast it before the next dawn."
    assert told in done.details["notes"]
    sheet = {**state["entities"]["ann"], **_sets(done)}
    assert ("Ritual from the spirits", rituals[1]) in rs.sheet_facts(sheet)


def test_the_brought_ritual_needs_no_test_and_no_cast(rs):
    state = _state(rs, ["spirit door"], _gift="Sea legs", rituals=[])
    action = Action("cast_ritual", "ann", {"ritual": "Sea legs", "targets": ["ann"]})
    done = rs.resolve(action, state, Script(3))  # only the ritual's own d4
    assert done.success and "test" not in done.details
    sets = _sets(done)
    assert sets["_gift"] is None and "casts" not in sets
    assert "Sea legs: the spirits cast it through Ann, then leave." in done.details["notes"]


def test_an_unused_ritual_costs_hp_at_dawn(rs):
    state = _state(rs, ["spirit door"], clock=DAY + 5, _dawn=0, _gift="Sea legs")
    done = rs.upkeep(state, Script(2, 1))  # d2 lost, then the new ritual
    sets = _sets(done)
    assert sets["hp"] == 3 and sets["_gift"] == list(rs.pack.magic.rituals)[0]
    assert "Ann did not cast Sea legs and loses 2 HP." in done.details["notes"]


def test_a_cast_ritual_costs_nothing_at_dawn(rs):
    state = _state(rs, ["spirit door"], clock=DAY + 5, _dawn=0, _gift=None)
    done = rs.upkeep(state, Script(1))
    assert "hp" not in _sets(done)


# --- nerve as a fight starts -------------------------------------------------------------


def _start(rs, state, dice):
    action = Action("freeform", "ann", foes=(Foe("rat"),))
    return rs.resolve_attacks(action, None, state, dice, phase="before")


def test_failing_nerve_brings_two_wild_attacks(rs):
    state = _state(rs, ["deep visions"])
    done = _start(rs, state, Script(6, 5))  # the party first; Presence d20 5 fails DR 12
    assert _sets(done)["conditions"] == ["frantic"]
    assert "Ann's deep visions: Presence d20 5 +0 vs DR 12, fails." in done.details["notes"]
    card = rs.roll_cards(done)[0]
    assert (card.title, card.outcome, card.good) == ("Ann's deep visions", "Fail", False)
    assert card.notes[0].startswith("Ann is frantic. Swinging wild: two attacks a turn")
    state["entities"]["ann"].update(conditions=["frantic"], weapon="Club")
    state["fight"] = {"first": "pcs", "round": 1, "foes": ["rat"]}
    attack = Action("attack", "ann", {"target": "rat"})
    hit = rs.resolve(attack, state, Script(17, 3, 16, 2))  # DR 12 + 4: hit 3, then hit 2
    assert hit.details["test"]["dr"] == 16
    assert hit.summary == "Ann attacks Rat: hit for 3; then hit for 2"
    assert _sets(hit, "rat")["hp"] == 15
    assert "Ann's next attack: d20 16 +0 vs DR 16, hit for 2." in hit.details["notes"]
    # The story slip tells the whole turn; the roll card the first attack, then the rest.
    assert (hit.player_attack.hit, hit.player_attack.damage) == (True, 5)
    (card,) = rs.roll_cards(hit)
    assert card.parts[-1].total == "3" and card.notes == (
        "Next attack: d20 16 +0 vs DR 16, hit for 2.",
    )
    wild = rs.resolve(attack, state, Script(2, 16, 2))
    assert not wild.success and wild.summary == "Ann attacks Rat: miss; then hit for 2"
    (card,) = rs.roll_cards(wild)
    assert card.title == "Ann → Rat, first attack"
    assert (card.outcome, card.good) == ("Miss", False) and wild.player_attack.damage == 2


def test_passing_nerve_steadies_until_the_fight_ends(rs):
    state = _state(rs, ["deep visions"], conditions=["frantic"])  # left from an older fight
    done = _start(rs, state, Script(6, 15))
    assert _sets(done)["conditions"] == ["steady"]
    state["entities"]["ann"]["conditions"] = ["steady"]
    state["entities"]["rat"]["hp"] = 0
    state["fight"] = {"first": "pcs", "round": 1, "foes": ["rat"]}
    action = Action("freeform", "ann", foes=(Foe("rat"),))
    over = rs.resolve_attacks(action, None, state, Dice(1))
    assert "The fight is over." in over.details["notes"]
    assert _sets(over)["conditions"] == []
    assert "Ann is no longer steady." in over.details["notes"]


def test_a_fight_start_test_must_name_known_conditions(tmp_path):
    shutil.copytree(SAMPLE, tmp_path / "p")
    toml = tmp_path / "p" / "rules.toml"
    toml.write_text(toml.read_text().replace('fail = "frantic"', 'fail = "dizzy"'))
    with pytest.raises(Exception, match="unknown condition"):
        with_rules_pack(tmp_path / "p")


def _frantic(rs, **ann) -> dict:
    state = _state(rs, ["deep visions"], conditions=["frantic"], weapon="Club", **ann)
    state["fight"] = {"first": "pcs", "round": 1, "foes": ["rat"]}
    return state


def test_luck_on_the_first_attack_keeps_the_next_one_as_it_fell(rs):
    from aigm.ruleset import Pick

    state = _frantic(rs, luck=2)
    attack = Action("attack", "ann", {"target": "rat"})
    done = rs.resolve(attack, state, Script(5, 18, 3))  # a miss, then a hit for 3
    options = [o for o, _ in rs.choices(attack, done, state)[0].options]
    assert "max" not in options  # the first attack missed: nothing to make the most of
    lowered = rs.choose(attack, done, Pick("luck", "dr"), state, Script(2))
    # DR 16 - 4: d20 5 still misses; the second attack keeps its 18 and its 3.
    assert lowered.summary == "Ann attacks Rat: miss; then hit for 3"


def test_a_fumble_ends_the_turn(rs):
    state = _frantic(rs)
    done = rs.resolve(Action("attack", "ann", {"target": "rat"}), state, Script(1, 1))
    assert done.summary.startswith("Ann attacks Rat: miss (fumble)") and "then" not in done.summary


def test_a_fight_that_ended_elsewhere_still_ends_its_conditions(rs):
    state = _state(rs, ["deep visions"], conditions=["frantic", "poisoned"])
    done = rs.upkeep(state, Dice(1))
    assert _sets(done)["conditions"] == ["poisoned"]


def test_luck_that_ends_the_turn_sooner_leaves_one_attack(rs):
    from aigm.ruleset import Pick

    state = _frantic(rs, luck=2)
    state["entities"]["rat"]["hp"] = 2
    attack = Action("attack", "ann", {"target": "rat"})
    done = rs.resolve(attack, state, Script(13, 18, 3))  # a miss, then a hit for 3
    lowered = rs.choose(attack, done, Pick("luck", "dr"), state, Script(2))
    assert lowered.summary == "Ann attacks Rat: hit for 2"  # its own damage, rolled anew
    (card,) = rs.roll_cards(lowered)
    assert card.title == "Ann → Rat" and card.notes == ()
    assert "max" in [o for o, _ in rs.choices(attack, lowered, state)[0].options]
