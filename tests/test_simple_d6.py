import pytest

from aigm import registry
from aigm.dice import Dice
from aigm.ruleset import DANGER_WORDS, JSON, Action, Foe, Resolution, StateDelta
from aigm.rulesets.simple_d6 import DANGER

RS = registry.load("simple_d6")


def _state():
    return {
        "entities": {
            "pc": RS.new_character({"name": "Ash", "reflex": 5}),
            "npc": RS.new_character({"name": "Guard", "body": 1}),
        }
    }


def test_attack_is_replayable():
    a = RS.resolve(Action("attack", "pc", {"target": "npc"}), _state(), Dice(7))
    b = RS.resolve(Action("attack", "pc", {"target": "npc"}), _state(), Dice(7))
    assert a == b


def test_attack_damage_respects_hp_floor():
    for seed in range(50):
        res = RS.resolve(Action("attack", "pc", {"target": "npc"}), _state(), Dice(seed))
        for d in res.deltas:
            assert RS.validate_delta(d, _state())


def test_test_action_schema_requires_attribute_and_accepts_optional_odds() -> None:
    test_action, *_ = RS.action_schema()["oneOf"]
    params = test_action["properties"]["params"]
    assert params["required"] == ["attribute"]
    assert set(params["properties"]) == {"attribute", "odds"}
    assert params["properties"]["odds"] == {
        "enum": ["easier", "normal", "harder"],
        "default": "normal",
    }


@pytest.mark.parametrize(
    ("charm", "odds", "pool", "hits"),
    [
        (2, None, 2, 1),
        (2, "normal", 2, 1),
        (2, "easier", 3, 1),
        (2, "harder", 1, 0),
        (1, "harder", 1, 0),
    ],
)
def test_odds_change_pool_and_one_hit_succeeds(
    charm: int, odds: str | None, pool: int, hits: int
) -> None:
    state = _state()
    state["entities"]["pc"]["charm"] = charm
    params = {"attribute": "charm"}
    if odds is not None:
        params["odds"] = odds
    dice = Dice(1)  # 2, 5, 1
    result = RS.resolve(Action("test", "pc", params), state, dice)

    assert len(dice.log) == 1 and len(dice.log[0].results) == pool
    assert result.success == (hits > 0)
    assert result.details["hits"] == hits
    assert f"{odds or 'normal'} odds" in result.summary


@pytest.mark.parametrize("odds", ["hard", None, 2, ["harder"], {"value": "easier"}])
def test_unknown_odds_resolve_like_normal(odds: object) -> None:
    state = _state()
    dice = Dice(1)
    normal_dice = Dice(1)
    params: JSON = {"attribute": "charm"}
    result = RS.resolve(Action("test", "pc", {**params, "odds": odds}), state, dice)
    normal = RS.resolve(Action("test", "pc", {**params, "odds": "normal"}), state, normal_dice)

    assert result == normal
    assert dice.log == normal_dice.log
    assert result.details["odds"] == "normal"


def test_summary_reports_the_number_of_hits() -> None:
    action = Action("test", "pc", {"attribute": "reflex"})
    result = RS.resolve(action, _state(), Dice(5))

    assert result.details["hits"] == 3
    assert result.summary == "Ash passes a reflex test (normal odds, 3 hits)"


def test_invalid_delta_rejected():
    assert not RS.validate_delta(StateDelta("set", "pc", "hp", -1), _state())
    assert not RS.validate_delta(StateDelta("set", "pc", "body", 9), _state())


# Combat (D-033)


def _fight_state(**goblin: object) -> JSON:
    state = _state()
    state["entities"]["goblin"] = {"kind": "character", "label": "goblin", **goblin}
    return state


def _apply(state: JSON, resolution: Resolution) -> JSON:
    for d in resolution.deltas:
        assert RS.validate_delta(d, state), d
        state["entities"][d.target][d.path] = d.value
    return state


def _attacks(state: JSON, *foes: Foe, seed: int = 1, resolution: Resolution | None = None):
    action = Action("freeform", "pc", foes=foes)
    return RS.resolve_attacks(action, resolution, state, Dice(seed))


def test_danger_words_cover_the_contract() -> None:
    assert tuple(DANGER) == DANGER_WORDS


@pytest.mark.parametrize("word", DANGER_WORDS)
def test_first_fight_rolls_hp_in_the_danger_range_and_saves_it(word: str) -> None:
    low, high = DANGER[word].hp
    seen = set()
    for seed in range(40):
        result = _attacks(_fight_state(), Foe("goblin", word), seed=seed)
        goblin = _apply(_fight_state(), result)["entities"]["goblin"]
        assert goblin["danger"] == word and goblin["attack"] == DANGER[word].attack
        assert low <= goblin["max_hp"] <= high
        seen.add(goblin["max_hp"])
    assert seen == set(range(low, high + 1))  # two of the same kind can differ


def test_first_fight_numbers_are_kept_whatever_a_later_word_says() -> None:
    state = _fight_state(hp=7, max_hp=8, attack=3, danger="tough")
    result = _attacks(state, Foe("goblin", "weak"))
    assert not [d for d in result.deltas if d.target == "goblin"]


def test_missing_or_unknown_danger_word_means_normal() -> None:
    for danger in (None, "deadly"):
        result = _attacks(_fight_state(), Foe("goblin", danger))
        goblin = _apply(_fight_state(), result)["entities"]["goblin"]
        assert goblin["danger"] == "normal" and goblin["attack"] == DANGER["normal"].attack


def test_a_character_hurt_before_its_first_fight_keeps_its_hp() -> None:
    result = _attacks(_fight_state(hp=4), Foe("goblin", "weak"))
    goblin = _apply(_fight_state(hp=4), result)["entities"]["goblin"]
    assert goblin["hp"] == 4 and goblin["max_hp"] == 10 and goblin["attack"] == 1


def test_attacks_are_replayable_and_hits_lower_the_players_hp() -> None:
    state = _fight_state(hp=5, max_hp=5, attack=6, danger="tough")
    a, b = _attacks(state, Foe("goblin")), _attacks(state, Foe("goblin"))
    assert a == b
    (attack,) = a.details["attacks"]
    assert attack["hit"] and attack["damage"] > 0
    assert StateDelta("set", "pc", "hp", 10 - attack["damage"]) in a.deltas
    assert f"goblin attacks Ash: hit for {attack['damage']} damage." in RS.narration_brief(a)


def test_a_downed_foe_does_not_attack_and_the_brief_says_so() -> None:
    state = _fight_state(hp=0, max_hp=3, attack=1, danger="weak")
    result = _attacks(state, Foe("goblin"))
    assert result.details["attacks"] == [] and result.deltas == []
    assert "goblin is down" in RS.narration_brief(result)


def test_players_attack_uses_the_foes_first_fight_numbers() -> None:
    action = Action("attack", "pc", {"target": "goblin"}, foes=(Foe("goblin", "weak"),))
    for seed in range(30):
        result = RS.resolve(action, _fight_state(), Dice(seed))
        goblin = _apply(_fight_state(), result)["entities"]["goblin"]
        assert goblin["max_hp"] <= 3 and goblin["hp"] == max(
            0, goblin["max_hp"] - result.details["damage"]
        )


def test_an_unlisted_target_gets_fight_numbers_before_the_blow() -> None:
    attack = Action("attack", "pc", {"target": "goblin"})  # not listed as a foe
    for seed in range(30):
        result = RS.resolve(attack, _fight_state(), Dice(seed))
        goblin = _apply(_fight_state(), result)["entities"]["goblin"]
        low, high = DANGER["normal"].hp
        assert low <= goblin["max_hp"] <= high and goblin["danger"] == "normal"
        assert goblin["hp"] == max(0, goblin["max_hp"] - result.details["damage"])

        later = RS.resolve_attacks(
            Action("freeform", "pc", foes=(Foe("goblin", "tough"),)),
            None,
            _fight_state(**goblin),
            Dice(seed),
        )
        assert not [d for d in later.deltas if d.target == "goblin"]


@pytest.mark.parametrize("kind", ["place", "item", "faction"])
def test_attacking_a_thing_gives_it_no_fight_numbers(kind: str) -> None:
    state = _state()
    state["entities"]["door"] = {"kind": kind, "label": "door"}
    for seed in range(10):
        result = RS.resolve(Action("attack", "pc", {"target": "door"}), state, Dice(seed))
        assert {d.path for d in result.deltas} <= {"hp"}


def test_attacking_yourself_gives_you_no_fight_numbers() -> None:
    result = RS.resolve(Action("attack", "pc", {"target": "pc"}), _state(), Dice(1))
    assert {d.path for d in result.deltas} <= {"hp"}


def test_the_player_at_0_hp_is_defeated_and_comes_to_with_1_hp() -> None:
    state = _fight_state(hp=5, max_hp=5, attack=6, danger="tough")
    state["entities"]["pc"]["hp"] = 1
    state["entities"]["orc"] = {"kind": "character", "name": "Grut", "hp": 5, "attack": 6}
    result = _attacks(state, Foe("goblin"), Foe("orc"))
    assert result.details["defeated"]
    assert len(result.details["attacks"]) == 1  # the player is out; nobody else attacks
    assert _apply(state, result)["entities"]["pc"]["hp"] == 1
    brief = RS.narration_brief(result)
    assert "Ash is defeated" in brief and "comes to later with 1 HP" in brief


def test_successful_flee_stops_the_attacks_and_failed_flee_does_not() -> None:
    state = _fight_state(hp=5, max_hp=5, attack=6, danger="tough")
    flee = Action("flee", "pc", {"odds": "normal"}, foes=(Foe("goblin"),))
    outcomes = set()
    for seed in range(20):
        fled = RS.resolve(flee, state, Dice(seed))
        after = RS.resolve_attacks(flee, fled, state, Dice(seed))
        outcomes.add(fled.success)
        assert bool(after.details["attacks"]) != fled.success
        if fled.success:
            assert "No attacks follow." in RS.narration_brief(after)
    assert outcomes == {True, False}


def test_rest_restores_hp_only_when_nobody_fights() -> None:
    state = _fight_state(hp=2, max_hp=3, attack=1, danger="weak")
    state["entities"]["pc"]["hp"] = 3
    calm = RS.resolve(Action("rest", "pc"), state, Dice(1))
    assert calm.success and calm.deltas == [StateDelta("set", "pc", "hp", 10)]

    fighting = RS.resolve(Action("rest", "pc", foes=(Foe("goblin"),)), state, Dice(1))
    assert not fighting.success and fighting.deltas == []

    state["entities"]["goblin"]["hp"] = 0  # a downed foe doesn't stop a rest
    assert RS.resolve(Action("rest", "pc", foes=(Foe("goblin"),)), state, Dice(1)).success


def test_attacks_keep_the_players_deltas_first() -> None:
    action = Action("attack", "pc", {"target": "npc"}, foes=(Foe("npc"),))
    for seed in range(10):
        own = RS.resolve(action, _state(), Dice(seed))
        full = RS.resolve_attacks(action, own, _apply(_state(), own), Dice(seed))
        assert full.deltas[: len(own.deltas)] == own.deltas
        assert full.summary == own.summary and full.success == own.success


def test_health_reports_current_and_max_hp() -> None:
    assert RS.health(RS.new_character({"name": "A", "body": 3})) == (12, 12)
    assert RS.health({"name": "Guard", "hp": 4}) == (4, 10)
    assert RS.health({"name": "Stranger"}) is None


def test_combat_stats_are_validated() -> None:
    for path, bad in (("max_hp", 0), ("attack", 0), ("danger", "deadly"), ("hp", True)):
        assert not RS.validate_delta(StateDelta("set", "x", path, bad), _state())
