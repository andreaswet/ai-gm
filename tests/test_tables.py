"""Encounter and omen tables from a setting pack (D-128). No book text: made-up rows."""

from __future__ import annotations

import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.prepared import Goal
from aigm.pipeline.tables import MADE_UP, TABLE, Row, encounter, omen_mark, omen_open, roll_row
from aigm.ruleset import ClockUnit
from aigm.session.settings import SettingPackError, load_setting_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "settings" / "brackenreach"
USAGE = Usage(0, 0, 0.0)
ROWS = (Row("A pedlar with a lame mule.", 2), Row("A heron-masked hunter."))
OMENS = (Row("The river runs red."), Row("Crows fall silent."))
UNITS = (ClockUnit("hour", 1), ClockUnit("day", 24))


def _state(location: str = "alderbank") -> GameState:
    return GameState(
        entities={
            "pc": Entity(
                "pc", "character", registry.load("simple_d6").new_character({"name": "Ash"})
            ),
            "mereward": Entity("mereward", "place", {"name": "Mereward", "scale": "region"}),
            "alderbank": Entity(
                "alderbank",
                "place",
                {"name": "Alderbank", "scale": "location", "inside": "mereward"},
            ),
            "lone": Entity("lone", "place", {"name": "Lone Hill", "scale": "location"}),
        },
        scene=Scene(location=location, present=["pc"]),
    )


def test_a_row_is_picked_by_weight_with_seeded_dice() -> None:
    picks = [roll_row(ROWS, Dice(seed), "t") for seed in range(60)]
    assert picks == [roll_row(ROWS, Dice(seed), "t") for seed in range(60)]
    assert picks.count(ROWS[0].text) > picks.count(ROWS[1].text) > 0


def test_an_encounter_is_from_the_regions_table_about_half_the_time() -> None:
    sources = [encounter(_state(), {"mereward": ROWS}, Dice(seed)) for seed in range(60)]
    assert sources == [encounter(_state(), {"mereward": ROWS}, Dice(seed)) for seed in range(60)]
    from_table = [row for source, row in sources if source == TABLE]
    assert 15 < len(from_table) < 45 and set(from_table) <= {r.text for r in ROWS}
    assert all(row is None for source, row in sources if source == MADE_UP)


def test_a_region_without_a_table_always_makes_one_up() -> None:
    dice = Dice(3)
    assert encounter(_state("lone"), {"mereward": ROWS}, dice) == (MADE_UP, None)
    assert encounter(_state(), {}, dice) == (MADE_UP, None)
    assert dice.log == []


def test_one_omen_a_day_until_the_goal_is_reached() -> None:
    goal = Goal("crown piece", 2, ("alderbank", "lone"), given=1)
    state = _state()
    state.campaign = {"goal": {"sites": ["lone"], "found": []}}
    assert omen_open(state, OMENS, goal, UNITS)
    state.campaign = omen_mark(state, UNITS).value
    assert not omen_open(state, OMENS, goal, UNITS)  # a second omen the same day
    state.clock = 24
    assert omen_open(state, OMENS, goal, UNITS)  # the next day
    state.campaign["goal"]["found"] = ["lone"]
    assert not omen_open(state, OMENS, goal, UNITS)  # the goal ends them
    assert not omen_open(_state(), (), None, UNITS)
    assert omen_open(_state(), OMENS, None, ())


def _pack(tmp_path: Path, extra: str) -> Path:
    pack = tmp_path / "data" / "settings" / "brackenreach"
    shutil.copytree(SAMPLE, pack)
    with (pack / "setting.toml").open("a") as file:
        file.write("\n" + extra)
    return pack


TABLES = """
[[encounters]]
region = "mereward"
rows = [{ text = "A pedlar with a lame mule.", weight = 2 }, { text = "A heron-masked hunter." }]

[[omens]]
text = "The river runs red."
"""


def test_the_pack_reads_encounter_and_omen_tables(tmp_path: Path) -> None:
    pack = load_setting_pack(_pack(tmp_path, TABLES))
    assert pack.encounters == {"mereward": ROWS}
    assert pack.omens == (Row("The river runs red."),)


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ('region = "mereward"', 'region = "alderbank"', "region must name a region"),
        ("weight = 2", "weight = 0", "weight must be a whole number"),
        ('text = "The river runs red."', 'text = "' + "w " * 151 + '"', "at most 150 words"),
        ('text = "The river runs red."', 'tale = "x"', "unknown fields tale"),
    ],
)
def test_bad_tables_are_refused(tmp_path: Path, old: str, new: str, problem: str) -> None:
    with pytest.raises(SettingPackError, match=problem):
        load_setting_pack(_pack(tmp_path, TABLES.replace(old, new)))


class _Meets:
    """simple_d6, but every test also rolls an encounter (as the D-119 rules do)."""

    def __init__(self) -> None:
        self._rules = registry.load("simple_d6")

    def __getattr__(self, name: str) -> object:
        return getattr(self._rules, name)

    def resolve(self, action, state, dice):  # type: ignore[no-untyped-def]
        result = self._rules.resolve(action, state, dice)
        return replace(result, details={**result.details, "encounter": True})


class _Coined(_Meets):
    """A ruleset with coins and a clock, as d20 has: the omen's day uses the clock."""

    def coin_units(self) -> dict[str, int]:
        return {"silver": 1, "gold": 10}

    def clock_units(self) -> tuple[ClockUnit, ...]:
        return UNITS


def _turn(
    seed: int, intent: dict, state: GameState, rules: object = None, **tables: object
) -> tuple[str, object]:
    narrator = FakeProvider([Completion("Something stirs.", USAGE)])
    providers = Providers(
        FakeProvider([Completion(json.dumps(intent), USAGE)]),
        narrator,
        FakeProvider([Completion('{"deltas": []}', USAGE)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(rules or _Meets(), providers, memory, TurnPrompts.load(), "pc")
        for key, value in tables.items():
            setattr(pipeline, key, value)
        result = pipeline.run("I walk on.", state, seed)
    return narrator.calls[0].messages[-1]["content"], result


def test_the_brief_and_details_say_where_an_encounter_came_from() -> None:
    test = {"kind": "test", "actor": "pc", "params": {"attribute": "body"}}
    seen = set()
    for seed in range(12):
        sent, result = _turn(seed, test, _state(), encounters={"mereward": ROWS})
        source = result.event.resolution.details["encounter_source"]
        seen.add(source)
        assert ("setting's encounter table" in sent) == (source == TABLE)
        again, replayed = _turn(seed, test, _state(), encounters={"mereward": ROWS})
        assert (again, replayed.event.resolution.details) == (sent, result.event.resolution.details)
    assert seen == {TABLE, MADE_UP}


def test_the_gm_may_ask_for_one_omen_and_a_second_is_refused() -> None:
    ask = {"kind": "freeform", "omen": {"reason": "the mood darkens"}}
    sent, result = _turn(1, ask, _state(), omens=OMENS)
    assert "A dark omen happens now" in sent
    assert any(text in sent for text in (r.text for r in OMENS))
    assert result.state.campaign == {"omen_day": 0}
    sent, _ = _turn(2, ask, result.state, omens=OMENS)  # no clock: one day, one omen
    assert "A dark omen happens now" not in sent


def test_an_omen_under_a_ruleset_with_coins_marks_the_clock_day() -> None:
    ask = {"kind": "freeform", "omen": {"reason": "the mood darkens"}}
    sent, result = _turn(1, ask, _state(), _Coined(), omens=OMENS)
    assert "A dark omen happens now" in sent
    assert result.state.campaign == {"omen_day": 0}
