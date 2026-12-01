import json
import subprocess
import sys
from pathlib import Path

import pytest

from aigm.cli.playtest import playtest
from aigm.cli.playtest_scenario import Check, load_scenario, load_scenarios
from aigm.llm import Completion, FakeProvider, Usage
from aigm.pipeline import Providers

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
present = ["Ines", "Ash"]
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
        Check("present", "Ash"),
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
        (HEADER + "[[turns]]\nsay = 'Wait.'\nlocaton = 'cellar'\n", "locaton"),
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


@pytest.mark.parametrize("scenario", sorted(PLAYTESTS.glob("*.toml")), ids=lambda path: path.name)
def test_committed_scenarios_run_offline(tmp_path: Path, scenario: Path) -> None:
    config = tmp_path / "fake.toml"
    config.write_text("[playtest]\nfake = true\n", encoding="utf-8")
    loaded = load_scenario(scenario)
    assert all(turn.checks for turn in loaded.turns)

    out = tmp_path / "report"
    playtest(scenario, runs=1, config=config, out=out, max_turns=len(loaded.turns))

    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["totals"]["turns"] == len(loaded.turns)
    assert report["totals"]["checks_total"] == sum(len(turn.checks) for turn in loaded.turns)


def test_smoke_cli_offline_writes_both_reports_when_checks_fail(tmp_path: Path) -> None:
    config = tmp_path / "fake.toml"
    config.write_text("[playtest]\nfake = true\n", encoding="utf-8")
    result = cli(tmp_path, str(SMOKE), "--config", str(config), "--runs", "2")
    assert result.returncode == 0, result.stderr

    out = tmp_path / "playtest-report"
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert [run["run"] for run in report["runs"]] == [1, 2]
    assert report["runs"][0]["turns"] == report["runs"][1]["turns"]
    assert report["totals"] == {
        "turns": 6,
        "checks_passed": 6,
        "checks_total": 16,
        "total_cost_usd": 0.0,
        "average_cost_usd": 0.0,
    }
    markdown = (out / "report.md").read_text(encoding="utf-8")
    assert "FAIL · location: cellar" in markdown
    assert "PASS · present: ash" in markdown
    assert "3/8 checks passed over 3 turns" in markdown
    assert "6/16 checks passed over 6 turns" in markdown


def test_reports_checks_on_committed_entities_and_model_costs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scenario = tmp_path / "cellar.toml"
    scenario.write_text(
        HEADER
        + """
[[turns]]
say = "Enter the cellar and greet the innkeeper."
location = "wine CELLAR"
present = ["NPC_2", "inNKEEPER", "sTraSSE host"]
absent = "npc_2"
exists = "cold anvil"

[[turns]]
say = "Say goodbye to the innkeeper."
present = "innkeeper"
absent = "Straße host"
exists = "npc_2"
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
                "value": {"kind": "npc", "name": "Innkeeper", "label": "Straße Host"},
            },
            {
                "op": "create",
                "target": "item_3",
                "value": {"kind": "thing", "label": "Cold Anvil"},
            },
        ],
        "scene": {"location": "room_1", "came_along": [], "arrived": ["npc_2"]},
    }
    leave = {"deltas": [], "scene": {"left": ["npc_2"]}}
    providers = Providers(
        intent=FakeProvider([Completion('{"kind":"freeform"}', Usage(1, 2, 0.001))] * 2),
        narrator=FakeProvider(
            [
                Completion("The innkeeper waves.", Usage(3, 4, 0.02)),
                Completion("The innkeeper leaves.", Usage(5, 6, 0.03)),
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
    assert first["narration"] == "The innkeeper waves."
    assert first["scene_now"] == {
        "turn": 1,
        "location": "Wine Cellar (room_1)",
        "present": ["Ash (player)", "Innkeeper (npc_2)"],
    }
    assert second["scene_now"]["present"] == ["Ash (player)"]
    assert [check["passed"] for check in first["checks"]] == [True, True, True, True, False, True]
    assert [check["passed"] for check in second["checks"]] == [False, True, True]
    assert {item["role"]: item["cost_usd"] for item in first["cost_by_role"]} == {
        "intent": 0.001,
        "narrator": 0.02,
        "extractor": 0.003,
    }
    assert first["cost_usd"] == pytest.approx(0.024)
    assert run["totals"] == report["totals"]
    assert report["totals"]["checks_passed"] == 7
    assert report["totals"]["total_cost_usd"] == pytest.approx(0.059)
    assert report["totals"]["average_cost_usd"] == pytest.approx(0.0295)

    markdown = (out / "report.md").read_text(encoding="utf-8")
    for line in (
        "> Enter the cellar and greet the innkeeper.",
        "> The innkeeper waves.",
        "**Scene now**",
        "Wine Cellar (room_1)",
        "narrator $0.020000",
        "7/9 checks passed",
        "Total: $0.059000 USD",
        "Average per turn: $0.029500 USD",
    ):
        assert line in markdown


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
