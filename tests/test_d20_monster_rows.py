"""The rest of a monster's attack table (D-106, issue #420): rows that aim, hit several,
strike many times, throw, use the monster's weapon, hit the prone harder, drain, can't be
dodged, are parried only with a shield, give any condition or a disease. Uses the made-up
sample thorn ogre only."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from aigm import registry
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, Foe, Resolution, RulesPackError
from aigm.rulesets.d20 import D20, _Changes, monsters
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.pack import load_rules_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)
OGRE = RS.pack.foes["thorn-ogre"]
FLING, AXE, BOWL, RAKE, FLAIL, BITE = OGRE.attacks


class Scripted(Dice):
    def __init__(self, *results: int) -> None:
        super().__init__(0)
        self._results = list(results)

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        if not self._results:
            return super().roll(count, sides, label)
        rolled = tuple(self._results.pop(0) for _ in range(count))
        self.log.append(Roll(label, sides, rolled))
        return rolled


def _state(pcs: tuple[str, ...] = ("pc",), **ogre: object) -> dict:
    entities = {
        p: {"kind": "character", **RS.new_character({"name": p.title()}), "hp": 30, "max_hp": 30}
        for p in pcs
    }
    entities["ogre"] = {
        "kind": "character",
        "name": "Ogre",
        "foe_kind": "thorn-ogre",
        "creature": "monster",
        "weapon": "Greataxe",
        "hp": 24,
        "max_hp": 24,
        **ogre,
    }
    cards = {"ogre": 1, **{p: n for n, p in enumerate(pcs, 5)}}
    fight = {
        "round": 1,
        "pcs": list(pcs),
        "fighters": [*pcs, "ogre"],
        "joining": [],
        "cards": cards,
    }
    return {
        "scene": {"location": None, "present": [*pcs, "ogre"], "summary": ""},
        "entities": entities,
        "party": list(pcs),
        "fight": fight,
    }


ACTION = Action("freeform", "pc", foes=(Foe("ogre"),))


def _attacks(state: dict, *rolls: int, picks: list | None = None) -> Resolution:
    done = Resolution(True, "", details={"picks": picks or [], "targets": []})
    return RS.resolve_attacks(ACTION, done, state, Scripted(*rolls), "before")


def test_a_row_that_names_its_target_goes_for_the_highest_or_most_metal() -> None:
    state = _state(("pc", "bo"))
    changes = _Changes(state)
    changes["bo"]["MIG"] = 18
    assert monsters.aim(RS, BOWL, ["pc", "bo"], changes) == "bo"
    changes["pc"]["armor"], changes["bo"]["armor"] = "Plate", "Leather"  # plate is metal
    assert monsters.aim(RS, FLAIL, ["pc", "bo"], changes) == "pc"
    assert monsters.aim(RS, RAKE, ["pc", "bo"], changes) is None  # the GM picks


def test_code_aims_without_asking_the_gm() -> None:
    state = _state(("pc", "bo"))
    state["entities"]["bo"]["MIG"] = 18
    assert RS.foe_target(ACTION, Resolution(True, ""), state, Scripted(3), "before") is None
    result = _attacks(state, 3)
    assert result.details["attacks"][0]["target"] == "Bo"
    assert RS.foe_target(ACTION, Resolution(True, ""), state, Scripted(2), "before")  # GM


def test_a_row_that_hits_two_asks_the_gm_for_one_more() -> None:
    state = _state(("pc", "bo", "cy"))
    pick = [{"foe": "ogre", "target": "pc", "phase": "before"}]
    first = Resolution(True, "", details={"targets": pick})
    turn = RS.foe_target(ACTION, first, state, Scripted(4), "before")
    assert turn is not None and "Bo" in turn.question
    caught = Resolution(
        True,
        "",
        details={"targets": [*pick, {"foe": "ogre", "target": "caught", "phase": "before"}]},
    )
    assert RS.foe_target(ACTION, caught, state, Scripted(4), "before") is None  # two found
    result = RS.resolve_attacks(ACTION, caught, state, Scripted(4), "before")
    assert [a["target"] for a in result.details["attacks"]] == ["Pc", "Bo"]


def test_several_strikes_are_each_defended() -> None:
    state = _state()
    state["entities"]["pc"]["armor"] = "Plate"
    # row 5 strikes three times, each d4 (rolled 4) less the plate's armor
    result = _attacks(state, 5, 3, 4, 4, 4)
    strikes = result.details["attacks"]
    assert [(a["target"], a["damage"]) for a in strikes] == [("Pc", 1)] * 3
    log = [d.value for d in result.deltas if d.target == "@fight"][-1]["log"]
    assert "Ogre strikes 3 times" in log
    pause = RS.defence_choices(ACTION, Resolution(True, ""), state, Scripted(5, 3), "before")
    assert [c.id for c in pause][:2] == ["parry", "dodge"]  # the first strike pauses


def test_shield_only_and_no_dodge_rows_limit_the_defence() -> None:
    state = _state()
    choices = RS.defence_choices(ACTION, Resolution(True, ""), state, Scripted(5, 1), "before")
    parry, dodge, *_ = choices
    assert not parry.enabled and "Only a shield" in parry.reason and dodge.enabled
    bite = RS.defence_choices(ACTION, Resolution(True, ""), state, Scripted(6), "before")
    parry, dodge, *_ = bite
    assert not dodge.enabled and "can't be dodged" in dodge.reason


def test_a_thrown_row_hurls_the_victim_with_as_much_damage() -> None:
    state = _state()
    changes = _Changes(state)
    damage, meters = monsters.blow(RS, FLING, changes["ogre"], {}, Scripted(5), "Ogre", False)
    assert (damage, meters) == (5, 5)
    fight, out = RS._monster_effect(
        FLING, state, state["fight"], changes, "ogre", "pc", Dice(1), "pc", damage, meters
    )
    assert fights.is_prone(fight, "pc") and fights.distance(fight, "ogre") == 5
    assert changes["pc"]["conditions"] == ["worn"]  # any: the first the victim lacks
    assert any("hurled 5 m" in line for line in out["log"])


def test_a_weapon_row_uses_the_monsters_weapon_and_is_rerolled_without_one() -> None:
    axe = RS.pack.weapons["Greataxe"]
    count = axe.damage[0] * 2 + 1  # the axe's dice twice, then the row's d4
    damage, _ = monsters.blow(
        RS, AXE, {"weapon": "Greataxe"}, {}, Scripted(*[2] * count), "O", False
    )
    assert damage == 2 * count
    changes = _Changes(_state(weapon=None))
    assert RS._monster_row(changes, "ogre", Scripted(2, 3), "Ogre") is BOWL  # 2 rolled again
    armed = _Changes(_state())
    assert RS._monster_row(armed, "ogre", Scripted(2), "Ogre") is AXE


def test_extra_dice_on_the_prone_and_a_drain_that_heals() -> None:
    bowled, _ = monsters.blow(RS, BOWL, {}, {}, Scripted(3, 2), "Ogre", False)
    assert bowled == 5  # its own knock-down counts
    raked, _ = monsters.blow(RS, RAKE, {}, {}, Scripted(4, 9), "Ogre", True)
    assert raked == 4  # no prone dice on that row
    changes = _Changes(_state(hp=20))
    assert monsters.drain(changes, "ogre", 6) == "Ogre heals 4 HP"
    assert changes["ogre"]["hp"] == 24 and monsters.drain(changes, "ogre", 3) is None


def test_a_condition_already_had_becomes_another_and_all_six_cost_wp() -> None:
    changes = _Changes(_state())
    harm: list = []
    changes["pc"]["conditions"] = ["clumsy"]
    assert monsters.suffer_condition(RS, changes, "pc", "clumsy", Dice(1), harm) == "Pc is muddled"
    changes["pc"]["conditions"] = list(RS.pack.conditions)
    changes["pc"]["wp"] = 5
    line = monsters.suffer_condition(RS, changes, "pc", "any", Scripted(3), harm)
    assert "loses 3 WP" in line and changes["pc"]["wp"] == 2
    changes["pc"]["wp"] = 0
    line = monsters.suffer_condition(RS, changes, "pc", "worn", Scripted(4), harm)
    assert "takes 4 damage" in line and changes["pc"]["hp"] == 26


def test_a_disease_row_infects_only_through_a_wound() -> None:
    state = _state()
    changes = _Changes(state)
    RS._monster_effect(BITE, state, state["fight"], changes, "ogre", "pc", Dice(1), "pc", 0)
    assert "sick" not in changes["pc"]
    _, out = RS._monster_effect(
        BITE, state, state["fight"], changes, "ogre", "pc", Scripted(20, 1), "pc", 3
    )
    assert changes["pc"]["sick"]["disease"] == "Marsh ague" and out["slip"]


def test_a_fear_row_can_carry_a_bane() -> None:
    wyrm = RS.pack.foes["bog-wyrm"].attacks[4]
    assert wyrm.fear_bane
    state = _state()
    changes = _Changes(state)
    _, out = RS._monster_effect(wyrm, state, state["fight"], changes, "ogre", "pc", Dice(2), "pc")
    assert out["log"]


@pytest.mark.parametrize(
    ("old", "new", "error"),
    [
        ('target = "MIG"', 'target = "LUCK"', "target must be an attribute"),
        ("targets = 2,", "targets = 2, area = true,", "doesn't go with area"),
        ('parry = "shield"', 'parry = "often"', "parry must be"),
        ("thrown = [1, 6],", "thrown = [1, 6], damage = [1, 4],", "thrown row's damage"),
        ('weapon = "Greataxe"\n', "", "needs the sheet's weapon"),
        ('disease = "Marsh ague"', 'disease = "Pox"', "pack's diseases"),
        ("weapon = true, weapon_times = 2", "weapon_times = 2", "needs a weapon row"),
    ],
)
def test_a_bad_row_is_refused(tmp_path: Path, old: str, new: str, error: str) -> None:
    text = (SAMPLE / "rules.toml").read_text()
    start = text.index("[foes.thorn-ogre]")
    head, ogre = text[:start], text[start:]
    assert old in ogre
    (tmp_path / "rules.toml").write_text(head + ogre.replace(old, new, 1))
    with pytest.raises(RulesPackError, match=error):
        load_rules_pack(tmp_path)


def test_rows_replay_from_the_seed() -> None:
    state = _state(("pc", "bo"))
    for seed in range(6):
        first = RS.resolve_attacks(ACTION, None, state, Dice(seed))
        assert first == RS.resolve_attacks(ACTION, None, state, Dice(seed))
    assert replace(FLING, condition=None).condition is None
