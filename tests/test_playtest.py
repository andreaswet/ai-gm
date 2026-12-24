import json
import subprocess
import sys
from pathlib import Path

import pytest

from aigm.cli.playtest import playtest
from aigm.cli.playtest_scenario import (
    Check,
    CheckResult,
    evaluate_checks,
    load_scenario,
    load_scenarios,
)
from aigm.cli.playtest_style import STYLE_KINDS, evaluate_style, repeated_phrases
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.pipeline import Providers, turn_seed
from aigm.session import EntityView, SceneSnapshot

PLAYTESTS = Path(__file__).resolve().parents[1] / "playtests"
SMOKE = PLAYTESTS / "smoke.toml"
HEADER = 'name = "Cellar"\nruleset = "simple_d6"\nplayer = "Ash"\nseed = 3\n'


def cli(tmp_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "aigm.cli", "playtest", *args],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=10,
    )


def test_loads_scenarios_in_filename_order(tmp_path: Path) -> None:
    turns = """
[[turns]]
say = "Speak to Ines."
location = "Cellar"
present = ["Ines", { any = ["Ash", "the player"] }]
absent = "Guard"
exists = ["Cellar", "Door"]

[[turns]]
say = "Wait."
"""
    for file in ("z.toml", "a.toml", "ignored.txt"):
        (tmp_path / file).write_text(HEADER + turns, encoding="utf-8")

    first, second = load_scenarios(tmp_path)
    assert (first.path.name, second.path.name) == ("a.toml", "z.toml")
    assert (first.name, first.ruleset, first.player, first.seed) == (
        "Cellar",
        "simple_d6",
        "Ash",
        3,
    )
    assert first.turns[0].say == "Speak to Ines."
    assert first.turns[0].checks == (
        Check("location", "Cellar"),
        Check("present", "Ines"),
        Check("present", ("Ash", "the player")),
        Check("absent", "Guard"),
        Check("exists", "Cellar"),
        Check("exists", "Door"),
    )
    assert first.turns[1].checks == ()


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("this is not TOML", "Expected"),
        (HEADER, "at least one"),
        (HEADER + "[[turns]]\nsay = '  '\n", "turn 1: say"),
        (HEADER + "[[turns]]\nsay = 'Wait.'\npresent = [1]\n", "turn 1: present"),
        (
            HEADER + "[[turns]]\nsay = 'Wait.'\npresent = { any = [] }\n",
            "turn 1: present.any",
        ),
        (
            HEADER + "[[turns]]\nsay = 'Wait.'\npresent = { any = ['waiter', true] }\n",
            "turn 1: present.any",
        ),
        (
            HEADER + "[[turns]]\nsay = 'Wait.'\nrolled = 'false'\n",
            "turn 1: rolled must be a boolean",
        ),
        (HEADER + "[[turns]]\nsay = 'Wait.'\nrolled = 1\n", "turn 1: rolled must be a boolean"),
        (HEADER + "[[turns]]\nsay = 'Wait.'\ninside = ['cellar']\n", "inside must be a pair"),
        (
            HEADER + "[[turns]]\nsay = 'Wait.'\ninside = ['cellar', { any = [] }]\n",
            "inside.any must be a non-empty list",
        ),
        (HEADER + "[[turns]]\nsay = 'Wait.'\nlocaton = 'cellar'\n", "locaton"),
        (HEADER + "[[turns]]\nsay = 'Wait.'\nsites = -1\n", "sites must be a non-negative"),
        (HEADER + "[[turns]]\nsay = 'Wait.'\nway = 1\n", "way must be a boolean"),
        (HEADER.replace('"simple_d6"', '"missing"'), "unknown ruleset"),
        (HEADER.replace("seed = 3", "seed = true"), "seed must be an integer"),
    ],
)
def test_rejects_bad_scenario_files(tmp_path: Path, source: str, message: str) -> None:
    bad = tmp_path / "bad.toml"
    bad.write_text(source, encoding="utf-8")

    with pytest.raises(ValueError, match=message) as error:
        load_scenario(bad)
    assert str(error.value).startswith(f"{bad}:")


def test_roll_checks_compare_the_actual_roll_to_the_expected_boolean() -> None:
    scenario = load_scenario(PLAYTESTS / "rolls.toml")
    _, attack, sneak, sit = scenario.turns
    assert attack.checks == sneak.checks == (Check("rolled", True),)
    assert sit.checks == (Check("rolled", False),)
    scene = SceneSnapshot(turn=1, location=None, present=(), entities=())
    checks = attack.checks + sit.checks

    assert evaluate_checks(checks, scene, rolled=True) == (
        CheckResult("rolled", "true", True),
        CheckResult("rolled", "false", False),
    )
    assert evaluate_checks(checks, scene, rolled=False) == (
        CheckResult("rolled", "true", False),
        CheckResult("rolled", "false", True),
    )


@pytest.mark.parametrize("role", ["barkeep", "innkeeper", "bartender", "guest"])
def test_arrival_accepts_any_role_behind_the_bar(role: str) -> None:
    scenario = load_scenario(PLAYTESTS / "arrival.toml")
    npc = EntityView("npc_1", label=f"the {role}")
    tavern = EntityView("tavern", label="the common taproom")
    scene = SceneSnapshot(2, tavern, (npc,), (npc, tavern))
    for turn in scenario.turns[1:]:
        assert evaluate_checks(turn.checks, scene, rolled=False) == (
            CheckResult("within", "tavern or inn", True),
            CheckResult("present", "barkeep or innkeeper or bartender", role != "guest"),
        )


@pytest.mark.parametrize(
    ("narration", "passed"),
    [
        ("A brow streaked with ash dips.", True),
        ("Corwin's cloak catches on a hook.", False),
        ("The Corwinson family waits.", True),
        ("Someone wrote corwin on the wall.", True),
        ('She says, "Corwin, wait!" and reaches for you.', True),
        ("“Corwin, wait!” she says and reaches for you.", True),
        ("A voice says ‘Corwin’s here.’ You look back.", True),
        ('The smith says "Wait!" as Corwin turns away.', False),
        ("You see the smith's hand as Corwin walks away.", False),
    ],
)
def test_point_of_view_checks_capitalised_name_outside_quotes(narration: str, passed: bool) -> None:
    scene = SceneSnapshot(1, None, (), ())
    check = evaluate_style(narration, "Corwin", scene, set()).checks[0]
    assert check == CheckResult("point of view", "" if passed else "Corwin", passed)


def test_repeated_phrases_keep_shorter_matches_with_more_turns() -> None:
    phrases = repeated_phrases(
        (
            'The old bellows wheezes, then falls silent. "Go now," says the smith.',
            "THE OLD BELLOWS WHEEZES — then falls silent! You wait.",
            "The old bellows wheezes then falls silent amid smoke.",
            "You wait. The old bellows wheezes. You wait. The old bellows wheezes.",
        )
    )
    assert phrases == {
        "the old bellows wheezes": 4,
        "the old bellows wheezes then falls silent": 3,
    }
    assert repeated_phrases(("The old bellows wheezes. " * 4,)) == {}


def test_repeated_phrases_drop_overlapping_slices_with_the_same_count() -> None:
    narrations = (
        "The bellows breathe in and out behind her. You wait.",
        "Heat rises. The bellows breathe in and out behind her!",
        "She pauses. The bellows breathe in and out behind her.",
    )
    assert repeated_phrases(narrations) == {"the bellows breathe in and out behind her": 3}


def test_report_records_rolls_odds_and_repeat_seeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scenario = tmp_path / "cellar.toml"
    scenario.write_text(
        HEADER
        + """
[[turns]]
say = "Look around."
rolled = false

[[turns]]
say = "Swing at the guard."
rolled = true

[[turns]]
say = "Try to sneak past the guard."
rolled = true

[[turns]]
say = "Try to pick the lock."
rolled = true
""",
        encoding="utf-8",
    )
    config = tmp_path / "models.toml"
    config.touch()
    usage = Usage(1, 1, 0)
    freeform = Completion('{"kind":"freeform"}', usage)
    attack = Completion('{"kind":"attack","actor":"player","params":{"target":"guard"}}', usage)
    sneak = Completion(
        '{"kind":"test","actor":"player","params":{"attribute":"reflex","odds":"easier"}}', usage
    )
    pick_lock = Completion('{"kind":"test","actor":"player","params":{"attribute":"mind"}}', usage)
    guard = Completion(
        '{"deltas":[{"op":"create","target":"guard","value":{"kind":"character","label":"guard"}}]}',
        usage,
    )
    empty = Completion('{"deltas":[]}', usage)
    narration = Completion("The old bellows wheezes.", usage)
    providers = Providers(
        intent=FakeProvider([freeform, attack, sneak, pick_lock] * 2),
        narrator=FakeProvider([narration] * 8),
        extractor=FakeProvider([guard, empty, empty, empty] * 2),
    )
    monkeypatch.setattr("aigm.cli.playtest.live_providers", lambda _: providers)

    out = tmp_path / "report"
    playtest(scenario, runs=2, config=config, out=out, max_turns=8)

    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert [run["seed"] for run in report["runs"]] == [3, 4]
    attack_dice = []
    for run in report["runs"]:
        first, second, third, fourth = run["turns"]
        assert first["dice"] is None
        assert run["repeated_phrases"] == {"the old bellows wheezes": 4}
        assert run["totals"]["checks_passed"] == 4
        assert run["totals"]["odds_counts"] == {"normal": 1, "easier": 1}
        for turn, action, attribute, odds, pool in (
            (second, "attack", "reflex", "normal", 2),
            (third, "test", "reflex", "easier", 3),
            (fourth, "test", "mind", "normal", 2),
        ):
            seeded = Dice(turn_seed(run["seed"], turn["turn"]))
            if action == "attack":
                seeded.roll(1, 4)  # the guard's first-fight HP, normal danger (D-033)
            expected_dice = seeded.roll(pool, 6)
            dice = turn["dice"]
            assert (dice["action"], dice["attribute"], dice["odds"]) == (action, attribute, odds)
            assert dice["rolls"][-1]["results"] == list(expected_dice)
            assert dice["result"]
        attack_dice.append(second["dice"]["rolls"][-1]["results"])
    assert attack_dice[0] != attack_dice[1]
    assert report["totals"]["odds_counts"] == {"normal": 2, "easier": 2}
    assert report["scenarios"][0]["totals"] == report["totals"]

    markdown = (out / "report.md").read_text(encoding="utf-8")
    assert "Seed: 3" in markdown and "Seed: 4" in markdown
    assert "**Dice** · attack · reflex · normal · 1d4" in markdown
    assert "**Result** · Ash attacks guard" in markdown
    assert "**Test odds used** · easier 2, normal 2." in markdown
    assert "- the old bellows wheezes (4 turns)" in markdown


@pytest.mark.parametrize("finished_turns", [0, 3])
def test_model_failure_leaves_partial_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, finished_turns: int
) -> None:
    scenario = tmp_path / "cellar.toml"
    scenario.write_text(HEADER + "\n[[turns]]\nsay = 'Wait.'\n" * 2, encoding="utf-8")
    config = tmp_path / "models.toml"
    config.touch()
    usage = Usage(1, 1, 0.01)
    providers = Providers(
        intent=FakeProvider([Completion('{"kind":"freeform"}', usage)] * 6),
        narrator=FakeProvider([Completion("The door opens.", usage)] * finished_turns),
        extractor=FakeProvider([Completion('{"deltas":[]}', usage)] * finished_turns),
    )
    monkeypatch.setattr("aigm.cli.playtest.live_providers", lambda _: providers)

    out = tmp_path / "report"
    error = "FakeProvider has no scripted completion left"
    with pytest.raises(RuntimeError, match=error):
        playtest(scenario, runs=3, config=config, out=out, max_turns=6)

    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    completed_runs, remaining_turns = divmod(finished_turns, 2)
    assert [len(run["turns"]) for run in report["runs"]] == [2] * completed_runs + [remaining_turns]
    assert [run["error"] for run in report["runs"]] == [None] * completed_runs + [
        f"RuntimeError: {error}"
    ]
    assert report["totals"]["turns"] == finished_turns
    assert report["totals"]["total_cost_usd"] == pytest.approx(0.03 * finished_turns)
    assert all(run["average_cost_turns_1_10_usd"] is None for run in report["runs"])
    assert all(run["average_cost_turns_51_60_usd"] is None for run in report["runs"])
    assert all(run["entity_count"] == 1 for run in report["runs"])
    assert report["style_totals"]["length_runs_total"] == completed_runs
    assert len(providers.narrator.calls) == finished_turns + 1
    markdown = (out / "report.md").read_text(encoding="utf-8")
    assert f"**Stopped** · Cellar · Run {completed_runs + 1}" in markdown
    assert error in markdown
    assert markdown.count("### Turn ") == finished_turns


@pytest.mark.parametrize("scenario", sorted(PLAYTESTS.glob("*.toml")), ids=lambda path: path.name)
def test_committed_scenarios_run_offline(
    tmp_path: Path, scenario: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("AIGM_DATA_DIR", raising=False)
    config = tmp_path / "fake.toml"
    config.write_text("[playtest]\nfake = true\n", encoding="utf-8")
    loaded = load_scenario(scenario)
    assert all(turn.checks for turn in loaded.turns)

    out = tmp_path / "report"
    playtest(scenario, runs=1, config=config, out=out, max_turns=len(loaded.turns))

    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["totals"]["turns"] == len(loaded.turns)
    assert report["totals"]["checks_total"] == sum(len(turn.checks) for turn in loaded.turns)
    assert all(
        len(turn["style"]["checks"]) == len(STYLE_KINDS) for turn in report["runs"][0]["turns"]
    )


def test_smoke_cli_offline_writes_both_reports_when_checks_fail(tmp_path: Path) -> None:
    config = tmp_path / "fake.toml"
    config.write_text("[playtest]\nfake = true\n", encoding="utf-8")
    result = cli(tmp_path, str(SMOKE), "--config", str(config), "--runs", "2")
    assert result.returncode == 0, result.stderr

    out = tmp_path / "playtest-report"
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert [run["run"] for run in report["runs"]] == [1, 2]
    assert [run["seed"] for run in report["runs"]] == [
        load_scenario(SMOKE).seed + i for i in range(2)
    ]
    assert report["runs"][0]["turns"] == report["runs"][1]["turns"]
    assert report["totals"] == {
        "turns": 6,
        "checks_passed": 8,
        "checks_total": 16,
        "total_cost_usd": 0.0,
        "average_cost_usd": 0.0,
        "odds_counts": {},
        "facts_saved": 0,
        "new_places_without_description": 0,
        "rejected": 0,
    }
    markdown = (out / "report.md").read_text(encoding="utf-8")
    assert "FAIL · within: tavern or inn" in markdown
    assert "PASS · missing: cellar" in markdown
    assert "PASS · present: corwin" in markdown
    assert "4/8 checks passed over 3 turns" in markdown
    assert "8/16 checks passed over 6 turns" in markdown
    (scenario,) = report["scenarios"]
    assert scenario["style_totals"] == report["style_totals"]
    assert scenario["style_totals"]["length_runs_total"] == 2


def test_places_scenario_checks_hierarchy_and_counts_saved_facts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    usage = Usage(0, 0, 0)

    def create(target: str, **attrs: str) -> dict:
        return {"op": "create", "target": target, "value": {"kind": "place", **attrs}}

    cellar = create(
        "cellar", scale="area", inside="inn", description="A storehouse under the inn. " * 8
    )
    door = {"op": "create", "target": "door", "value": {"kind": "scenery"}}
    script = [
        (
            "thornby",
            [
                create("thornby", name="Thornby", inside="vale", description="A quiet village."),
                create("vale", name="Alderhush Valley", scale="region"),
            ],
        ),
        ("inn", [create("inn", name="the Thorn Branch", description="A roadside tavern.")]),
        ("cellar", [cellar]),
        ("thornby", [door]),
    ]
    runs = 3
    providers = Providers(
        intent=FakeProvider([Completion('{"kind":"freeform"}', usage)] * (len(script) * runs)),
        narrator=FakeProvider([Completion("You move on.", usage)] * (len(script) * runs)),
        extractor=FakeProvider(
            [
                Completion(
                    json.dumps({"deltas": deltas, "scene": {"location": place, "came_along": []}}),
                    usage,
                )
                for place, deltas in script * runs
            ]
        ),
    )
    monkeypatch.setattr("aigm.cli.playtest.live_providers", lambda _: providers)
    config = tmp_path / "models.toml"
    config.touch()
    playtest(
        PLAYTESTS / "places.toml",
        runs=runs,
        config=config,
        out=tmp_path,
        max_turns=len(script) * runs,
    )

    report = json.loads((tmp_path / "report.json").read_text())
    assert len(report["runs"]) == runs
    run = report["runs"][0]
    assert all(other["turns"] == run["turns"] for other in report["runs"][1:])
    assert [turn["facts_saved"] for turn in run["turns"]] == [7, 3, 0, 0]
    assert [turn["scene_now"]["location"] for turn in run["turns"]] == [
        "Thornby · Alderhush Valley",
        "the Thorn Branch · Thornby · Alderhush Valley",
        "the Thorn Branch · Thornby · Alderhush Valley",
        "Thornby · Alderhush Valley",
    ]
    assert [turn["new_places_without_description"] for turn in run["turns"]] == [1, 0, 0, 0]
    assert [turn["rejected"] for turn in run["turns"]] == [
        [],
        [],
        [
            {"proposal": cellar, "reason": "cannot apply: an area cannot contain another area"},
            {
                "proposal": {
                    "op": "set",
                    "target": "@scene",
                    "path": "location",
                    "value": "cellar",
                },
                "reason": "cannot apply: no entity 'cellar' for the location",
            },
        ],
        [{"proposal": door, "reason": "cannot apply: entity kind 'scenery' is not allowed"}],
    ]
    assert [turn["location_description"] for turn in run["turns"]] == [
        "A quiet village.",
        "A roadside tavern.",
        "A roadside tavern.",
        "A quiet village.",
    ]
    assert run["totals"]["facts_saved"] == 10
    assert run["totals"]["new_places_without_description"] == 1
    assert run["totals"]["rejected"] == 3
    assert run["totals"]["checks_passed"] == run["totals"]["checks_total"] == 9
    for totals in (report["scenarios"][0]["totals"], report["totals"]):
        assert totals["facts_saved"] == 10 * runs
        assert totals["new_places_without_description"] == runs
        assert totals["rejected"] == 3 * runs
        assert totals["checks_passed"] == totals["checks_total"] == 9 * runs
    markdown = (tmp_path / "report.md").read_text()
    assert "**Facts saved** · 7" in markdown and "**Facts saved** · 10" in markdown
    assert "- Description: A roadside tavern." in markdown
    assert "**New places without a description** · 1" in markdown
    assert "**Rejected**\n\nNone" in markdown
    assert '**Rejected**\n\n- `{"op":"create","target":"cellar","value":{' in markdown
    assert "…` · cannot apply: an area cannot contain another area" in markdown
    assert "cannot apply: no entity 'cellar' for the location" in markdown
    assert "**Rejected** · 3" in markdown
    assert "PASS · inside: tavern or inn → thornby" in markdown
    assert "PASS · within: tavern or inn" in markdown
    assert "PASS · missing: cellar" in markdown
    assert "PASS · outside: tavern or inn" in markdown
    assert "PASS · absent: innkeeper or barkeep" in markdown


def test_map_scenario_checks_setting_travel_and_region_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    usage = Usage(0, 0, 0)
    script = [
        {"deltas": []},
        {
            "deltas": [
                {
                    "op": "create",
                    "target": "other_region",
                    "value": {"kind": "place", "scale": "region", "description": "Rolling hills."},
                },
            ],
            "scene": {"location": "reedcross", "came_along": []},
        },
        {
            "deltas": [
                {
                    "op": "create",
                    "target": "lantern_mill",
                    "value": {
                        "kind": "place",
                        "name": "Lantern Mill",
                        "scale": "area",
                        "description": "The scent of flour fills the mill.",
                    },
                },
            ],
            "scene": {"location": "lantern_mill", "came_along": []},
        },
    ]
    providers = Providers(
        intent=FakeProvider([Completion('{"kind":"freeform"}', usage)] * 3),
        narrator=FakeProvider([Completion("You look around.", usage)] * 3),
        extractor=FakeProvider([Completion(json.dumps(response), usage) for response in script]),
    )
    monkeypatch.delenv("AIGM_DATA_DIR", raising=False)
    monkeypatch.setattr("aigm.cli.playtest.live_providers", lambda _: providers)
    config = tmp_path / "models.toml"
    config.touch()
    playtest(PLAYTESTS / "map.toml", runs=1, config=config, out=tmp_path, max_turns=3)

    report = json.loads((tmp_path / "report.json").read_text())
    (run,) = report["runs"]
    assert run["totals"]["checks_passed"] == run["totals"]["checks_total"] == 9
    assert [turn["scene_now"]["location"] for turn in run["turns"]] == [
        "Alderbank · Mereward",
        "Reedcross · Mereward",
        "Lantern Mill · Reedcross · Mereward",
    ]
    (rejection,) = run["turns"][1]["rejected"]
    assert "a mapped setting cannot add a region" in rejection["reason"]
    assert run["turns"][0]["facts_saved"] == 0


def test_location_is_the_place_itself_and_within_its_ancestors_too() -> None:
    green = EntityView("thornby_green", label="the village green")
    town = EntityView("settlement", name="Thornby")
    words = ("thornby", "green", "vill", "thornby_green")
    checks = tuple(Check("within", word) for word in words)
    unlinked = SceneSnapshot(1, green, (), (green, town), place_chain=(green,))
    linked = SceneSnapshot(1, green, (), (green, town), place_chain=(green, town))

    assert [check.passed for check in evaluate_checks(checks, unlinked, rolled=False)] == [
        False,
        True,
        False,
        True,
    ]
    assert [check.passed for check in evaluate_checks(checks, linked, rolled=False)] == [
        True,
        True,
        False,
        True,
    ]
    strict = tuple(Check("location", word) for word in words)
    assert [check.passed for check in evaluate_checks(strict, linked, rolled=False)] == [
        False,  # the hero is on the green, inside Thornby
        True,
        False,
        True,
    ]
    nowhere = SceneSnapshot(1, None, (), (green, town))
    assert not any(c.passed for c in evaluate_checks(strict, nowhere, rolled=False))


@pytest.mark.parametrize("name", ["evening", "evening-d20"])
def test_an_evening_stuck_on_the_dock_fails_its_village_turns(name: str) -> None:
    dock, village = EntityView("east_landing", name="East Landing"), EntityView("alderbank")
    stuck = SceneSnapshot(36, dock, (), (dock, village), place_chain=(dock, village))
    lane = [t for t in load_scenario(PLAYTESTS / f"{name}.toml").turns if "lane" in t.say]
    assert lane
    for turn in lane:
        where = tuple(c for c in turn.checks if c.kind in ("location", "within", "outside"))
        passed = [c.passed for c in evaluate_checks(where, stuck, rolled=False)]
        assert all(passed) == any(c.value == "east landing" and c.kind == "location" for c in where)


@pytest.mark.parametrize(
    ("place", "parents", "passed"),
    [
        ("inn", (), False),
        ("cellar", ("inn", "town"), False),
        ("cellar", ("tavern", "town"), False),
        ("inn_green", ("town",), True),
    ],
)
def test_places_exit_rejects_the_inn_and_its_cellar(
    place: str, parents: tuple[str, ...], passed: bool
) -> None:
    turn = load_scenario(PLAYTESTS / "places.toml").turns[3]
    places = {
        "inn": EntityView("inn", label="The Thorn Branch"),
        "tavern": EntityView("the_thorn_branch", label="The Thorn Branch Tavern"),
        "cellar": EntityView("cellar"),
        "inn_green": EntityView("inn_green", label="The village green"),
        "town": EntityView("thornby"),
    }
    location = places[place]
    chain = (location, *(places[parent] for parent in parents)) if parents else ()
    scene = SceneSnapshot(4, location, (), tuple(places.values()), place_chain=chain)

    results = evaluate_checks(turn.checks, scene, rolled=False)

    assert [result for result in results if result.kind == "outside"] == [
        CheckResult("outside", "tavern or inn", passed)
    ]


def test_inside_matches_indirect_ancestors_and_missing_checks_all_entities() -> None:
    region, town, cellar, door, barkeep = map(
        EntityView, ("vale", "thornby", "cellar", "front_door", "barkeep")
    )
    scene = SceneSnapshot(
        3,
        cellar,
        (),
        (region, town, cellar, door, barkeep),
        place_ancestors={"thornby": ("vale",), "cellar": ("tavern", "thornby", "vale")},
    )
    checks = (
        Check("inside", ("cellar", "VALE")),
        Check("inside", ("vale", "cellar")),
        Check("inside", ("door", "vale")),
        Check("missing", "door"),
        Check("missing", "bar"),
    )
    assert [result.passed for result in evaluate_checks(checks, scene, rolled=False)] == [
        True,
        False,
        False,
        False,
        True,
    ]


def test_reports_checks_on_committed_entities_style_and_model_costs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scenario = tmp_path / "cellar.toml"
    scenario.write_text(
        HEADER.replace('"Ash"', '"Ash Grey"')
        + """
[[turns]]
say = "Enter the cellar and greet the innkeeper."
location = "wine CELLAR"
present = ["NPC_2", "inNKEEPER", "sTraSSE host"]
absent = "npc_2"
exists = "cold anvil"
named = ["strasse host", "wine cellar", "cold anvil"]

[[turns]]
say = "Say goodbye to the innkeeper."
present = "innkeeper"
absent = "Straße host"
exists = "npc_2"
named = ["wine cellar"]
""",
        encoding="utf-8",
    )
    config = tmp_path / "models.toml"
    config.touch()
    enter = {
        "deltas": [
            {
                "op": "create",
                "target": "room_1",
                "value": {"kind": "place", "label": "Wine Cellar"},
            },
            {
                "op": "create",
                "target": "npc_2",
                "value": {"kind": "character", "name": "Ina Innkeeper", "label": "Straße Host"},
            },
            {
                "op": "create",
                "target": "item_3",
                "value": {"kind": "place", "label": "Cold Anvil"},
            },
        ],
        "scene": {"location": "room_1", "came_along": [], "arrived": ["npc_2"]},
    }
    leave = {
        "deltas": [{"op": "create", "target": "room_1", "path": "name", "value": "The Cellar"}],
        "scene": {"left": ["npc_2"]},
    }
    first_narration = (
        "Ashen bricks frame the steps. You hear the bell ring.\n\n"
        "The forge burns hot beneath the chimney. The forge burns hot beneath the chimney.\n\n"
        'She says only one thing: "Welcome."\n\n'
        "The Straße Host (softly): “Welcome, Ash Grey!”\n\n"
        'Innkeeper: "Would you care for a drink?"'
    )
    second_narration = (
        "THE FORGE burns hot, beneath the chimney! You hear the bell ring.\n\n"
        'Ash Grey says only one thing: "Leave."\n\n'
        "Where do you look next?\n\n\n\n"
        'You (shouting): "Come back!"\n\n'
        'you: "Wait!"\n\n'
        'Ash: "Come back!"\n\n'
        'Innkeeper: "One moment!"'
    )
    providers = Providers(
        intent=FakeProvider([Completion('{"kind":"freeform"}', Usage(1, 2, 0.001))] * 2),
        narrator=FakeProvider(
            [
                Completion(first_narration, Usage(3, 4, 0.02)),
                Completion(second_narration, Usage(5, 6, 0.03)),
            ]
        ),
        extractor=FakeProvider(
            [
                Completion(json.dumps(enter), Usage(7, 8, 0.003)),
                Completion(json.dumps(leave), Usage(9, 10, 0.004)),
            ]
        ),
    )
    monkeypatch.setattr("aigm.cli.playtest.live_providers", lambda _: providers)

    out = tmp_path / "reports"
    playtest(scenario, runs=1, config=config, out=out, max_turns=2)

    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    (run,) = report["runs"]
    first, second = run["turns"]
    assert first["player_input"] == "Enter the cellar and greet the innkeeper."
    assert first["narration"] == first_narration
    assert first["scene_now"] == {
        "turn": 1,
        "location": "Wine Cellar",
        "present": ["Ash Grey (player)", "Ina Innkeeper (npc_2)"],
    }
    assert second["scene_now"]["present"] == ["Ash Grey (player)"]
    assert [check["passed"] for check in first["checks"]] == [
        True,
        True,
        True,
        True,
        False,
        True,
        True,
        False,
        False,
    ]
    assert [check["passed"] for check in second["checks"]] == [False, True, True, True]
    assert all(check["passed"] for check in first["style"]["checks"])
    second_style = [c for c in second["style"]["checks"] if c["kind"] in STYLE_KINDS[:4]]
    assert {check["kind"]: check["text"] for check in second_style} == {
        "point of view": "Ash Grey",
        "ending": "",
        "repetition": "the forge burns hot beneath the chimney",
        "speaker": "You, you, Ash, Innkeeper",
    }
    assert all(not check["passed"] for check in second_style)
    assert {item["role"]: item["cost_usd"] for item in first["cost_by_role"]} == {
        "intent": 0.001,
        "narrator": 0.02,
        "extractor": 0.003,
    }
    assert first["cost_usd"] == pytest.approx(0.024)
    assert run["totals"] == report["totals"]
    assert report["totals"]["checks_passed"] == 9
    assert report["totals"]["total_cost_usd"] == pytest.approx(0.059)
    assert report["totals"]["average_cost_usd"] == pytest.approx(0.0295)

    markdown = (out / "report.md").read_text(encoding="utf-8")
    for line in (
        "> Enter the cellar and greet the innkeeper.",
        "> Ashen bricks frame the steps.",
        "**Scene now**",
        "**State checks**",
        "**Narrator style**",
        "FAIL · speaker: You, you, Ash, Innkeeper",
        "Wine Cellar",
        "narrator $0.020000",
        "9/13 checks passed",
        "Total: $0.059000 USD",
        "Average per turn: $0.029500 USD",
    ):
        assert line in markdown


@pytest.mark.parametrize(
    ("name", "smith_passed"),
    [(None, False), ("Smith", False), ("Master Smith", False), ("Brenna Goldsmith", True)],
)
def test_named_distinguishes_the_smith_from_the_smithy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str | None, smith_passed: bool
) -> None:
    scenario = tmp_path / "smithy.toml"
    scenario.write_text(
        HEADER
        + """
[[turns]]
say = "Ask the smith what she and her smithy are called."
named = ["SMITH", "smithy"]
""",
        encoding="utf-8",
    )
    config = tmp_path / "models.toml"
    config.touch()
    smith = {"kind": "character", "label": "the village smith"}
    if name is not None:
        smith["name"] = name
    extraction = {
        "deltas": [
            {
                "op": "create",
                "target": "village_smithy",
                "value": {"kind": "place", "label": "workshop", "name": "The Cold Anvil"},
            },
            {"op": "create", "target": "npc_1", "value": smith},
        ],
    }
    usage = Usage(0, 0, 0.0)
    providers = Providers(
        intent=FakeProvider([Completion('{"kind":"freeform"}', usage)]),
        narrator=FakeProvider([Completion("The smith points to the sign.", usage)]),
        extractor=FakeProvider([Completion(json.dumps(extraction), usage)]),
    )
    monkeypatch.setattr("aigm.cli.playtest.live_providers", lambda _: providers)

    playtest(scenario, runs=1, config=config, out=tmp_path, max_turns=1)

    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    checks = report["runs"][0]["turns"][0]["checks"]
    assert [check["passed"] for check in checks] == [smith_passed, True]


@pytest.mark.parametrize(
    ("counts", "expected_length_passes"),
    [
        ([80, 200, 80, 200, 351], 1),
        ([80, 200, 79, 201, 350], 0),
        ([80] * 6 + [79], 1),
        ([80] * 5 + [79] * 2, 0),
    ],
)
def test_style_length_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, counts: list[int], expected_length_passes: int
) -> None:
    scenario = tmp_path / "length.toml"
    scenario.write_text(HEADER + ("\n[[turns]]\nsay = 'Wait.'\n" * len(counts)), encoding="utf-8")
    config = tmp_path / "models.toml"
    config.touch()
    usage = Usage(0, 0, 0.0)
    providers = Providers(
        intent=FakeProvider([Completion('{"kind":"freeform"}', usage)] * len(counts)),
        narrator=FakeProvider(
            Completion(" ".join(["word"] * count) + ".", usage) for count in counts
        ),
        extractor=FakeProvider([Completion('{"deltas": []}', usage)] * len(counts)),
    )
    monkeypatch.setattr("aigm.cli.playtest.live_providers", lambda _: providers)

    playtest(scenario, runs=1, config=config, out=tmp_path, max_turns=len(counts))

    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    (run,) = report["runs"]
    styles = [turn["style"] for turn in run["turns"]]
    assert [style["words"] for style in styles] == counts
    assert [style["over_limit"] for style in styles] == [count > 350 for count in counts]
    assert run["style_totals"]["length_runs_passed"] == expected_length_passes
    assert run["style_totals"]["average_words"] == pytest.approx(sum(counts) / len(counts))
    assert run["style_totals"]["longest_words"] == max(counts)
    assert report["totals"]["checks_total"] == 0


def test_default_turn_cap_refuses_to_start_before_loading_config(tmp_path: Path) -> None:
    result = cli(tmp_path, str(SMOKE), "--runs", "51", "--config", "missing.toml")
    assert result.returncode != 0
    assert "153 turns, exceeding --max-turns 150" in result.stderr
    assert not (tmp_path / "playtest-report").exists()


def test_turn_cap_counts_all_scenarios_and_repeats(tmp_path: Path) -> None:
    scenarios = tmp_path / "scenarios"
    scenarios.mkdir()
    turn = "\n[[turns]]\nsay = 'Wait.'\n"
    for filename, count in (("one.toml", 1), ("two.toml", 2)):
        (scenarios / filename).write_text(HEADER + turn * count, encoding="utf-8")
    config = tmp_path / "fake.toml"
    config.write_text("[playtest]\nfake = true\n", encoding="utf-8")

    args = (str(scenarios), "--runs", "2", "--config", str(config), "--out", "custom")
    denied = cli(tmp_path, *args, "--max-turns", "5")
    assert denied.returncode != 0
    assert "6 turns, exceeding --max-turns 5" in denied.stderr
    assert not (tmp_path / "custom").exists()

    allowed = cli(tmp_path, *args, "--max-turns", "6")
    assert allowed.returncode == 0, allowed.stderr
    report = json.loads((tmp_path / "custom" / "report.json").read_text(encoding="utf-8"))
    assert [len(run["turns"]) for run in report["runs"]] == [1, 1, 2, 2]
    assert report["totals"]["turns"] == 6
    assert [
        (scenario["scenario_file"], scenario["totals"]["turns"]) for scenario in report["scenarios"]
    ] == [("one.toml", 2), ("two.toml", 4)]


def test_hurt_and_down_checks_read_hp_from_the_ruleset() -> None:
    goblin = EntityView("goblin", label="scrawny goblin", health=(0, 3))
    bear = EntityView("bear", label="brown bear", health=(4, 7))
    checks = (Check("hurt", True), Check("down", "goblin"), Check("down", "bear"))
    for player, hurt in (
        (EntityView("player", "Mira", health=(7, 10)), True),
        (EntityView("player", "Mira", health=(10, 10)), False),
        (None, False),
    ):
        scene = SceneSnapshot(1, None, (), (goblin, bear), player=player)
        assert [r.passed for r in evaluate_checks(checks, scene, rolled=False)] == [
            hurt,
            True,
            False,
        ]


def test_hurt_must_be_a_boolean(tmp_path: Path) -> None:
    bad = tmp_path / "bad.toml"
    bad.write_text(HEADER + "[[turns]]\nsay = 'Wait.'\nhurt = 'yes'\n", encoding="utf-8")
    with pytest.raises(ValueError, match="turn 1: hurt must be a boolean"):
        load_scenario(bad)


@pytest.mark.parametrize("earlier", [0, 2, True])
def test_returning_must_reference_an_earlier_turn(tmp_path: Path, earlier: int | bool) -> None:
    scenario = tmp_path / "bad.toml"
    scenario.write_text(
        HEADER
        + "[[turns]]\nsay = 'Wait.'\n"
        + "[[turns]]\nsay = 'Greet the smith.'\n"
        + f'returning = {{ turn = {json.dumps(earlier)}, match = "smith" }}\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="turn 2: returning.turn must be an earlier turn number"):
        load_scenario(scenario)


@pytest.mark.parametrize("duplicate", [False, True])
@pytest.mark.parametrize("danger", ["weak", "normal"])
def test_evening_reports_returning_identity_and_cost_growth(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, duplicate: bool, danger: str
) -> None:
    def character(eid: str, **attrs: str) -> dict:
        return {"op": "create", "target": eid, "value": {"kind": "character", **attrs}}

    moves = {
        11: "east_landing",
        17: "reedcross",
        31: "east_landing",
        36: "alderbank",
        47: "east_landing",
        51: "reedcross",
        56: "east_landing",
        59: "alderbank",
    }
    goblin = character("goblin", label="scrawny goblin")
    intents, narrations, extractions = [], [], []
    for turn in range(1, 61):
        intent = {"kind": "freeform"}
        scene = {"came_along": []}
        deltas = []
        if turn in moves:
            scene["location"] = moves[turn]
        if turn == 4:
            # A place named after her is not a second Brenna.
            forge = {"kind": "place", "name": "Brenna's Forge", "scale": "location"}
            deltas.append({"op": "create", "target": "brenna_forge", "value": forge})
            scene["arrived"] = ["brenna_smith"]  # the pack's smith (#924)
        if turn == 22:
            deltas.append(goblin)
            scene["arrived"] = ["goblin"]
        if turn in (23, 24) or (turn == 25 and danger == "normal"):
            intent = {
                "kind": "attack",
                "params": {"target": "goblin"},
                "foes": [{"id": "goblin", "danger": danger}],
            }
        if turn == 26:
            intent = {"kind": "rest"}
        if turn == 40:
            scene["arrived"] = ["brenna_smith"]
            if duplicate:
                # The original is present, so a simple presence check would pass.
                deltas.append(character("smith_2", label="smith with the burned hand"))
                scene["arrived"].append("smith_2")
        intents.append(Completion(json.dumps(intent), Usage(1, 1, 0.001)))
        recall = {40: "Your key hangs on her nail.", 42: "Apples, she says.", 49: "Evening, Mira."}
        text = recall.get(turn, "Time passes.")
        narrations.append(Completion(text, Usage(1, 1, 0.006 if turn <= 50 else 0.016)))
        extractions.append(
            Completion(json.dumps({"deltas": deltas, "scene": scene}), Usage(1, 1, 0.003))
        )
    providers = Providers(
        FakeProvider(intents), FakeProvider(narrations), FakeProvider(extractions)
    )
    monkeypatch.setattr("aigm.cli.playtest.live_providers", lambda _: providers)
    monkeypatch.delenv("AIGM_DATA_DIR", raising=False)
    config = tmp_path / "models.toml"
    config.touch()
    out = tmp_path / "report"
    playtest(PLAYTESTS / "evening.toml", runs=1, config=config, out=out, max_turns=60)

    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    (run,) = report["runs"]
    assert run["error"] is None and len(run["turns"]) == 60
    assert run["turns"][59]["cost_usd"] == pytest.approx(0.02)
    assert {check["kind"]: check["passed"] for check in run["turns"][3]["checks"]} == {
        "within": True,
        "outside": True,
        "present": True,
        "named": True,
    }
    *_, returning, mentions = run["turns"][39]["checks"]
    assert mentions == {"kind": "mentions", "text": "key", "passed": True}
    assert returning["kind"] == "returning" and returning["passed"] is not duplicate
    assert "from turn 4 · then brenna_smith" in returning["text"]
    assert ("smith_2" in returning["text"]) is duplicate
    assert run["totals"]["checks_passed"] == run["totals"]["checks_total"] - int(duplicate)
    assert run["average_cost_turns_1_10_usd"] == pytest.approx(0.01)
    assert run["average_cost_turns_51_60_usd"] == pytest.approx(0.02)
    assert run["cost_share_by_role_percent"] == pytest.approx(
        {"intent": 100 * 0.06 / 0.7, "narrator": 100 * 0.46 / 0.7, "extractor": 100 * 0.18 / 0.7}
    )
    assert run["entity_count"] == 10 + int(duplicate)  # the pack's three people, the forge
    markdown = (out / "report.md").read_text(encoding="utf-8")
    assert "| Turns 1–10 | Turns 51–60 |" in markdown
    assert "| $0.010000 | $0.020000 |" in markdown
    assert "**Share of total cost** · intent 8.6%, narrator 65.7%, extractor 25.7%" in markdown
    assert f"**Entities at end** · {run['entity_count']}" in markdown


def _combat_providers(foe: str, danger: str) -> Providers:
    """Answers an ideal AI would give in combat.toml or combat-bear.toml, for every run.
    The foe is set up by the setting's start (D-077), so the extractor adds nothing."""
    usage = Usage(1, 1, 0)
    foes = [{"id": foe, "danger": danger}]
    hit = {"kind": "attack", "actor": "player", "params": {"target": foe}, "foes": foes}
    if foe == "goblin":
        intents = [*[hit] * 4, {"kind": "rest", "actor": "player", "params": {}, "foes": []}]
    else:
        intents = [hit, hit, {"kind": "flee", "actor": "player", "params": {}, "foes": foes}]
    empty = {"deltas": [], "scene": {"came_along": []}}
    complete = lambda items: [Completion(json.dumps(item), usage) for item in items] * 5  # noqa: E731
    return Providers(
        intent=FakeProvider(complete(intents)),
        narrator=FakeProvider([Completion("Steel flashes.", usage)] * 50),
        extractor=FakeProvider(complete([empty] * len(intents))),
    )


@pytest.mark.parametrize(
    ("scenario", "foe", "danger", "checks"),
    [
        ("combat.toml", "goblin", "weak", 8),
        ("combat.toml", "goblin", "normal", 8),
        ("combat-bear.toml", "bear", "tough", 5),
        ("combat-bear.toml", "bear", "normal", 5),
    ],
)
def test_combat_scenario_dice_allow_every_check(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    scenario: str,
    foe: str,
    danger: str,
    checks: int,
) -> None:
    """If this fails after the combat numbers change, pick a new seed for the scenario."""
    config = tmp_path / "models.toml"
    config.touch()
    providers = _combat_providers(foe, danger)
    monkeypatch.setattr("aigm.cli.playtest.live_providers", lambda _: providers)

    out = tmp_path / "report"
    playtest(PLAYTESTS / scenario, runs=5, config=config, out=out, max_turns=50)

    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    totals = report["totals"]
    assert totals["checks_passed"] == totals["checks_total"] == 5 * checks
    first = report["runs"][0]["turns"]
    assert first[0]["dice"]["action"] == "attack"


def test_rolled_check_ignores_foes_attacks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    scenario = tmp_path / "fight.toml"
    scenario.write_text(
        HEADER
        + "[[turns]]\nsay = 'Look.'\n\n[[turns]]\nsay = 'Wait.'\nrolled = false\nhurt = true\n"
        + "\n[[turns]]\nsay = 'Rest.'\nrolled = false\nhurt = true\n",
        encoding="utf-8",
    )
    config = tmp_path / "models.toml"
    config.touch()
    usage = Usage(1, 1, 0)
    guard = '{"deltas":[],"scene":{"came_along":[],"arrived":["guard"]}}'
    create = (
        '{"deltas":[{"op":"create","target":"guard","path":"",'
        '"value":{"kind":"character","label":"guard"}}],' + guard[len('{"deltas":[],') :]
    )
    providers = Providers(
        intent=FakeProvider(
            [
                Completion('{"kind":"freeform","foes":[]}', usage),
                Completion('{"kind":"freeform","foes":[{"id":"guard","danger":"tough"}]}', usage),
                Completion('{"kind":"rest","foes":[{"id":"guard","danger":"tough"}]}', usage),
            ]
        ),
        narrator=FakeProvider([Completion("The guard swings.", usage)] * 3),
        extractor=FakeProvider(
            [Completion(create, usage), *[Completion('{"deltas":[]}', usage)] * 2]
        ),
    )
    monkeypatch.setattr("aigm.cli.playtest.live_providers", lambda _: providers)

    out = tmp_path / "report"
    playtest(scenario, runs=1, config=config, out=out, max_turns=3)

    (run,) = json.loads((out / "report.json").read_text(encoding="utf-8"))["runs"]
    _, wait, rest = run["turns"]
    assert [check["passed"] for check in wait["checks"]] == [True, True]
    # A failed rest rolls nothing for the player; only the guard's attack rolls.
    assert [check["passed"] for check in rest["checks"]] == [True, True]
    assert rest["dice"]["action"] == "rest"
    assert [roll["label"] for roll in rest["dice"]["rolls"]] == ["guard attack"]
    assert "can't rest while fighting guard" in rest["dice"]["result"]
    assert wait["dice"]["action"] is None and "guard attack" in [
        roll["label"] for roll in wait["dice"]["rolls"]
    ]
    assert "**Dice** · No player action" in (out / "report.md").read_text(encoding="utf-8")


def test_a_scenario_start_needs_a_setting(tmp_path: Path) -> None:
    path = tmp_path / "s.toml"
    path.write_text(HEADER + 'start = "x"\n[[turns]]\nsay = "Look."\n', encoding="utf-8")
    with pytest.raises(ValueError, match="a start needs a setting"):
        load_scenario(path)
    assert load_scenario(PLAYTESTS / "combat.toml").start == "goblin_ambush"


def test_mentions_checks_the_narration_and_rejects_the_players_own_words(tmp_path: Path) -> None:
    scenario = tmp_path / "memory.toml"
    scenario.write_text(
        HEADER + "[[turns]]\nsay = 'I ask what I left.'\nmentions = { any = ['key', 'keys'] }\n",
        encoding="utf-8",
    )
    (turn,) = load_scenario(scenario).turns
    scene = SceneSnapshot(turn=1, location=None, present=(), entities=())
    for narration, passed in (("Your key is safe.", True), ("A monkey grins.", False)):
        assert evaluate_checks(turn.checks, scene, rolled=False, narration=narration) == (
            CheckResult("mentions", "key or keys", passed),
        )
    scenario.write_text(HEADER + "[[turns]]\nsay = 'Where is my key?'\nmentions = 'key'\n")
    with pytest.raises(ValueError, match="mentions 'key' is already in this turn's say"):
        load_scenario(scenario)


def test_a_refusal_and_a_result_with_no_dice_are_in_the_report() -> None:
    """#837: a held or refused action is visible in the report, not silent."""
    from aigm.cli.playtest import TurnReport, _turn_markdown
    from aigm.cli.playtest_style import TurnStyle
    from aigm.session.campaign import SceneView

    turn = TurnReport(
        26,
        "I strike at it once more.",
        "You swing.",
        SceneView(26, "Dock", ("Mira",)),
        0.0,
        (),
        (),
        TurnStyle(2, False, False, ()),
        None,
        None,
        0,
        0,
        (),
        refused="Not possible now. This action is only for time outside a fight.",
        result="Mira has already used their action this turn.",
    )
    markdown = _turn_markdown(turn)
    assert "**Result** · Mira has already used their action this turn." in markdown
    assert "**Refused** · Not possible now. This action is only for time" in markdown


def test_a_question_code_asked_for_is_no_failed_ending(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The narrator ends every turn with a question, and code asked for the fourth (D-201)."""
    turns = 5
    (tmp_path / "wait.toml").write_text(HEADER + '\n[[turns]]\nsay = "I wait."\n' * turns)
    mill = {"kind": "place", "name": "Mill", "scale": "area", "description": "A water mill."}
    made = [{"op": "create", "target": "mill", "value": mill}]
    usage, scene = Usage(0, 0, 0.0), {"location": "mill", "came_along": []}
    texts = [json.dumps({"deltas": d, "scene": scene}) for d in (made, *[[]] * (turns - 1))]
    calm = json.dumps({"kind": "freeform", "quiet": True, "talking": False})
    providers = Providers(
        intent=FakeProvider([Completion(calm, usage)] * turns),
        narrator=FakeProvider([Completion("The wheel turns.\n\nWho built it?", usage)] * turns),
        extractor=FakeProvider([Completion(text, usage) for text in texts]),
    )
    monkeypatch.setattr("aigm.cli.playtest.live_providers", lambda _: providers)
    config = tmp_path / "models.toml.cfg"
    config.touch()
    playtest(tmp_path / "wait.toml", runs=1, config=config, out=tmp_path, max_turns=turns)

    (run,) = json.loads((tmp_path / "report.json").read_text())["runs"]
    endings = [
        next(c["passed"] for c in turn["style"]["checks"] if c["kind"] == "ending")
        for turn in run["turns"]
    ]
    assert endings == [False, False, False, True, False]
