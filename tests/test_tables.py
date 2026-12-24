"""Encounter, omen and new-place tables from a setting pack (D-128, D-167). No book text:
made-up rows."""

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
from aigm.pipeline.tables import (
    MADE_UP,
    MET,
    TABLE,
    Asked,
    Row,
    Table,
    asked_here,
    asked_schema,
    encounter,
    encounter_mark,
    omen_mark,
    omen_open,
    roll_asked,
    roll_row,
    roll_table,
    row_key,
)
from aigm.ruleset import ClockUnit
from aigm.session.settings import SettingPackError, load_setting_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "settings" / "brackenreach"
USAGE = Usage(0, 0, 0.0)
ROWS = (Row("A pedlar with a lame mule.", 2), Row("A heron-masked hunter."))
OMENS = (Row("The river runs red."), Row("Crows fall silent."))
MEETS = {"mereward": Table(ROWS)}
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
    sources = [encounter(_state(), MEETS, Dice(seed), {}) for seed in range(60)]
    assert sources == [encounter(_state(), MEETS, Dice(seed), {}) for seed in range(60)]
    from_table = [row for source, row, _ in sources if source == TABLE]
    assert 15 < len(from_table) < 45 and set(from_table) <= {r.text for r in ROWS}
    assert all(row is None and not met for source, row, met in sources if source == MADE_UP)


def test_a_row_for_the_night_comes_up_only_then() -> None:
    rows = {"mereward": Table((Row("Owls.", when="night"), Row("Larks.", when="day")), always=True)}
    for dark, text in ((True, "Owls."), (False, "Larks.")):
        assert {encounter(_state(), rows, Dice(n), {}, dark)[1] for n in range(9)} == {text}
    assert {encounter(_state(), rows, Dice(n), {})[1] for n in range(9)} == {"Owls.", "Larks."}
    only = {"mereward": Table((Row("Owls.", when="night"),), always=True)}
    assert encounter(_state(), only, Dice(1), {}, False) == (MADE_UP, None, [])


def test_the_pack_says_when_a_row_comes_up(tmp_path: Path) -> None:
    timed = TABLES.replace("weight = 2", 'when = "night"')
    (owls, other) = load_setting_pack(_pack(tmp_path, timed)).encounters["mereward"].rows
    assert (owls.when, other.when) == ("night", "")


def test_a_region_without_a_table_always_makes_one_up() -> None:
    dice = Dice(3)
    assert encounter(_state("lone"), MEETS, dice, {}) == (MADE_UP, None, [])
    assert encounter(_state(), {}, dice, {}) == (MADE_UP, None, [])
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
    assert pack.encounters == MEETS
    assert pack.omens == (Row("The river runs red."),)


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ('region = "mereward"', 'region = "alderbank"', "region must name a region"),
        ("weight = 2", "weight = 0", "weight must be a whole number"),
        ("weight = 2", 'when = "noon"', "when is one of day, night"),
        ('"The river runs red."', '"The river runs red."\nwhen = "day"', "unknown fields when"),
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
        sent, result = _turn(seed, test, _state(), encounters=MEETS)
        source = result.event.resolution.details["encounter_source"]
        seen.add(source)
        assert ("setting's encounter table" in sent) == (source == TABLE)
        again, replayed = _turn(seed, test, _state(), encounters=MEETS)
        assert (again, replayed.event.resolution.details) == (sent, result.event.resolution.details)
    assert seen == {TABLE, MADE_UP}


def test_the_gm_may_ask_for_one_omen_and_a_second_is_refused() -> None:
    ask = {"kind": "freeform", "omen": {"reason": "the mood darkens"}}
    sent, result = _turn(1, ask, _state(), omens=OMENS)
    assert "A dark omen happens now" in sent
    assert any(text in sent for text in (r.text for r in OMENS))
    assert result.state.campaign["omen_day"] == 0
    sent, _ = _turn(2, ask, result.state, omens=OMENS)  # no clock: one day, one omen
    assert "A dark omen happens now" not in sent


def test_an_omen_under_a_ruleset_with_coins_marks_the_clock_day() -> None:
    ask = {"kind": "freeform", "omen": {"reason": "the mood darkens"}}
    sent, result = _turn(1, ask, _state(), _Coined(), omens=OMENS)
    assert "A dark omen happens now" in sent
    assert result.state.campaign["omen_day"] == 0


PLACES = {
    "space": Table((Row("Flooded hall", then=("sign",)), Row("Low cave")), then=("detail",)),
    "detail": Table((Row("Dripping water"), Row("Old bones", 3)), times=3),
    "sign": Table((Row("Claw marks"),)),
}


def test_a_table_leads_on_to_others_and_may_roll_more_than_once() -> None:
    texts = [roll_table(PLACES["space"], PLACES, Dice(seed), "new place") for seed in range(40)]
    assert texts == [roll_table(PLACES["space"], PLACES, Dice(s), "new place") for s in range(40)]
    assert any(t.startswith("Flooded hall (Claw marks; ") for t in texts)
    assert any(t.startswith("Low cave (") and "Claw" not in t for t in texts)
    counts = {t.count(";") for t in texts if t.startswith("Low cave")}
    assert counts == {0, 1, 2}  # one to three details


def test_an_always_table_never_makes_an_encounter_up() -> None:
    always = {"mereward": Table(ROWS, always=True)}
    sources = {encounter(_state(), always, Dice(seed), {})[0] for seed in range(30)}
    assert sources == {TABLE}


def test_a_book_encounter_comes_up_once_then_the_gm_makes_one_up() -> None:
    always = {"mereward": Table(ROWS, always=True)}
    state = _state()
    texts = []
    for seed in range(len(ROWS)):
        source, text, met = encounter(state, always, Dice(seed), {})
        assert source == TABLE and len(met) == 1
        texts.append(text)
        state.campaign = encounter_mark(state, met).value
    assert sorted(texts) == sorted(r.text for r in ROWS)  # each row once
    assert sorted(state.campaign[MET]) == sorted(row_key(r) for r in ROWS)
    dice = Dice(1)
    assert encounter(state, always, dice, {}) == (MADE_UP, None, [])
    assert dice.log == []


def test_a_table_rolled_more_than_once_never_repeats_a_row() -> None:
    twice = {"mereward": Table(ROWS[:1], times=2, always=True)}
    for seed in range(10):
        source, text, met = encounter(_state(), twice, Dice(seed), {})
        assert (source, text, met) == (TABLE, ROWS[0].text, [row_key(ROWS[0])])


def test_a_row_met_in_one_region_is_not_met_again_in_another() -> None:
    shared = Table(ROWS[:1], always=True)
    state = _state()
    _, _, met = encounter(state, {"mereward": shared}, Dice(1), {})
    state.campaign = encounter_mark(state, met).value
    elsewhere = {"lone": Table(ROWS[:1], always=True)}  # the same row, written again
    assert encounter(_state("lone"), elsewhere, Dice(1), {})[0] == TABLE
    lone = _state("lone")
    lone.campaign = state.campaign
    assert encounter(lone, elsewhere, Dice(1), {}) == (MADE_UP, None, [])


def test_a_turn_records_the_book_encounter_it_used() -> None:
    test = {"kind": "test", "actor": "pc", "params": {"attribute": "body"}}
    for seed in range(12):
        _, result = _turn(seed, test, _state(), encounters=MEETS)
        source = result.event.resolution.details["encounter_source"]
        met = (result.state.campaign or {}).get(MET, [])
        assert len(met) == (1 if source == TABLE else 0)


NAMED = """
[[tables]]
id = "folk"
rows = [{ text = "Eel fishers" }]
added = [{ text = "A lost bell-ringer" }]

[[tables]]
id = "space"
rows = [{ text = "Reed maze", then = ["folk"] }]
times = 2

[[encounters]]
region = "mereward"
table = "folk"
always = true

[[new_places]]
region = "mereward"
table = "space"
"""


def test_the_pack_reads_named_tables_new_places_and_shared_encounters(tmp_path: Path) -> None:
    pack = load_setting_pack(_pack(tmp_path, NAMED))
    folk = Table((Row("Eel fishers"), Row("A lost bell-ringer")))
    assert pack.tables == {"folk": folk, "space": Table((Row("Reed maze", then=("folk",)),), 2)}
    assert pack.encounters == {"mereward": replace(folk, always=True)}
    assert pack.new_places == {"mereward": pack.tables["space"]}


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ('then = ["folk"]', 'then = ["nobody"]', "then names no table 'nobody'"),
        (
            'rows = [{ text = "Eel fishers" }]',
            'rows = [{ text = "Eel fishers", then = ["space"] }]',
            "leads back to itself",
        ),
        ('table = "folk"\nalways', 'table = "gone"\nalways', "table names no table 'gone'"),
        ('table = "space"', 'table = "space"\nalways = true', "unknown fields always"),
        ("times = 2", "times = 0", "times must be a whole number"),
    ],
)
def test_bad_named_tables_are_refused(tmp_path: Path, old: str, new: str, problem: str) -> None:
    assert old in NAMED
    with pytest.raises(SettingPackError, match=problem):
        load_setting_pack(_pack(tmp_path, NAMED.replace(old, new)))


def test_the_gm_may_ask_for_a_new_place_only_where_a_table_is() -> None:
    ask = {"kind": "freeform", "new_place": {"reason": "a side passage"}}
    new_places = {"mereward": PLACES["space"]}
    sent, _ = _turn(1, ask, _state(), new_places=new_places, tables=PLACES)
    assert "comes into a new place" in sent and ("Flooded hall" in sent or "Low cave" in sent)
    again, _ = _turn(1, ask, _state(), new_places=new_places, tables=PLACES)
    assert again == sent
    sent, _ = _turn(1, ask, _state("lone"), new_places=new_places, tables=PLACES)
    assert "comes into a new place" not in sent


def test_a_new_place_leaves_no_room_for_a_companions_small_moment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calm = []

    def seen(state: GameState, said: str, still: bool, *rest: object) -> tuple[str, bool]:
        calm.append(still)
        return "", False

    monkeypatch.setattr("aigm.pipeline.turn.voices_brief", seen)
    ask = {"kind": "freeform", "new_place": {"reason": "a side passage"}}
    tables = {"new_places": {"mereward": PLACES["space"]}, "tables": PLACES}
    for intent in ({"kind": "freeform"}, ask):
        _turn(1, intent, _state(), **tables)
    assert calm == [True, False]


def test_the_new_place_field_is_offered_only_where_a_table_is() -> None:
    for where, offered in (("alderbank", True), ("lone", False)):
        intent = FakeProvider([Completion('{"kind": "freeform"}', USAGE)])
        providers = Providers(
            intent,
            FakeProvider([Completion("Mist.", USAGE)]),
            FakeProvider([Completion('{"deltas": []}', USAGE)]),
        )
        with MemoryStore(":memory:") as memory:
            pipeline = TurnPipeline(_Meets(), providers, memory, TurnPrompts.load(), "pc")
            pipeline.new_places = {"mereward": PLACES["space"]}
            pipeline.tables = PLACES
            pipeline.run("I look around.", _state(where), 1)
        schema = intent.calls[0].json_schema
        assert ("new_place" in schema["properties"]) == offered


def test_a_failed_action_brings_no_new_place() -> None:
    ask = {"kind": "test", "actor": "pc", "params": {"attribute": "body"}}
    ask["new_place"] = {"reason": "a climb into a side cave"}
    seen = set()
    for seed in range(12):
        sent, result = _turn(
            seed, ask, _state(), new_places={"mereward": PLACES["space"]}, tables=PLACES
        )
        success = result.event.resolution.success
        seen.add(success)
        assert ("comes into a new place" in sent) == success
    assert seen == {True, False}


SEARCH = {
    "search": Table((Row("A hidden cache", treasure=2), Row("A loose stone, nothing more"))),
}
ASKS = {"mereward": (Asked("search", "when the party searches with success", True),)}


def test_an_asked_table_is_offered_only_in_its_region() -> None:
    assert asked_here(_state(), ASKS) == list(ASKS["mereward"])
    assert asked_here(_state("lone"), ASKS) == []
    schema = asked_schema(asked_here(_state(), ASKS)) or {}
    assert schema["table"]["enum"] == ["search"] and "searches" in schema["table"]["description"]
    assert asked_schema([]) is None


def test_an_asked_table_rolls_its_treasure_and_waits_for_success() -> None:
    offered = ASKS["mereward"]
    rolls = {roll_asked("search", offered, SEARCH, True, Dice(seed)) for seed in range(20)}
    assert rolls == {("A hidden cache", 2), ("A loose stone, nothing more", 0)}
    assert roll_asked("search", offered, SEARCH, False, Dice(1)) is None
    assert roll_asked("search", offered, SEARCH, None, Dice(1)) is None
    assert roll_asked("vault", offered, SEARCH, True, Dice(1)) is None
    anytime = (Asked("search", "any time"),)
    assert roll_asked("search", anytime, SEARCH, False, Dice(1)) is not None


def test_a_turn_rolls_the_asked_table_for_the_narrator() -> None:
    ask = {"kind": "test", "actor": "pc", "params": {"attribute": "body"}, "table": "search"}
    seen = set()
    for seed in range(12):
        sent, result = _turn(seed, ask, _state(), asks=ASKS, tables=SEARCH)
        success = result.event.resolution.success
        seen.add(success)
        assert ("rolled on the setting's search table" in sent) == success
    assert seen == {True, False}


ASKED = (
    NAMED
    + """
[[tables]]
id = "cache"
rows = [{ text = "A hidden cache", treasure = 2 }]

[[asks]]
region = "mereward"
table = "cache"
ask = "when the party searches a room and the roll succeeds"
on_success = true
"""
)


def test_the_pack_reads_asked_tables(tmp_path: Path) -> None:
    pack = load_setting_pack(_pack(tmp_path, ASKED))
    assert pack.tables["cache"].rows == (Row("A hidden cache", treasure=2),)
    (asked,) = pack.asks["mereward"]
    assert asked == Asked("cache", "when the party searches a room and the roll succeeds", True)
    for old, new in (
        ('table = "cache"', 'table = "gone"'),
        ('region = "mereward"\ntable = "cache"', 'region = "alderbank"\ntable = "cache"'),
        ("treasure = 2", "treasure = 9"),
        ("on_success = true", "on_success = 1"),
    ):
        with pytest.raises(SettingPackError):
            load_setting_pack(_pack(tmp_path / new[:4].strip('"= '), ASKED.replace(old, new)))


def test_treasure_rows_only_where_the_gm_asks(tmp_path: Path) -> None:
    stray = NAMED.replace(
        'rows = [{ text = "Eel fishers" }]', 'rows = [{ text = "Eel fishers", treasure = 1 }]'
    )
    with pytest.raises(SettingPackError, match="treasure rows may only be"):
        load_setting_pack(_pack(tmp_path, stray))
