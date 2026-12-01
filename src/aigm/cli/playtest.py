"""Play scripted scenarios through the same sessions used for interactive play."""

import json
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from aigm.session import (
    CampaignSession,
    ProvidersFactory,
    RoleCost,
    SceneView,
    config_path,
    fake_providers,
    live_providers,
)

from .playtest_scenario import CheckResult, Scenario, evaluate_checks, load_scenarios

DEFAULT_MAX_TURNS = 150
DEFAULT_OUT = Path("playtest-report")


@dataclass(frozen=True)
class TurnReport:
    turn: int
    player_input: str
    narration: str
    scene_now: SceneView
    cost_usd: float
    cost_by_role: tuple[RoleCost, ...]
    checks: tuple[CheckResult, ...]


@dataclass(frozen=True)
class Totals:
    turns: int
    checks_passed: int
    checks_total: int
    total_cost_usd: float
    average_cost_usd: float


@dataclass(frozen=True)
class RunReport:
    scenario: str
    scenario_file: str
    run: int
    turns: tuple[TurnReport, ...]
    totals: Totals


@dataclass(frozen=True)
class Report:
    runs: tuple[RunReport, ...]
    totals: Totals


def playtest(path: Path, *, runs: int, config: Path | None, out: Path, max_turns: int) -> None:
    if runs < 1 or max_turns < 1:
        raise ValueError("--runs and --max-turns must be positive")
    scenarios = load_scenarios(path)
    planned_turns = runs * sum(len(scenario.turns) for scenario in scenarios)
    if planned_turns > max_turns:
        raise ValueError(
            f"Play-test needs {planned_turns} turns, exceeding --max-turns {max_turns}"
        )

    factory = _provider_factory(config if config is not None else config_path())
    completed_runs = tuple(
        _run(scenario, run, factory) for scenario in scenarios for run in range(1, runs + 1)
    )
    report = Report(
        runs=completed_runs,
        totals=_totals(tuple(turn for run in completed_runs for turn in run.turns)),
    )
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(
        json.dumps(asdict(report), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (out / "report.md").write_text(_markdown(report), encoding="utf-8")
    print(f"Play-test reports written to {out}")


def _provider_factory(config: Path) -> ProvidersFactory:
    with config.open("rb") as source:
        options = tomllib.load(source).get("playtest", {})
    if not isinstance(options, dict) or type(options.get("fake", False)) is not bool:
        raise ValueError(f"{config}: [playtest].fake must be a boolean")
    if options.get("fake"):
        return fake_providers
    providers = live_providers(config)
    return lambda _line: providers


def _run(scenario: Scenario, run: int, factory: ProvidersFactory) -> RunReport:
    with TemporaryDirectory(prefix="aigm-playtest-") as directory:
        session = CampaignSession.create(
            Path(directory) / "campaign.sqlite3",
            scenario.ruleset,
            scenario.player,
            scenario.seed,
            providers_factory=factory,
        )
        turns = []
        for turn in scenario.turns:
            result = session.play_turn(turn.say)
            scene = session.scene_snapshot()
            turns.append(
                TurnReport(
                    result.turn,
                    result.player_input,
                    result.narration,
                    scene.display(),
                    result.cost_usd,
                    result.cost_by_role,
                    evaluate_checks(turn.checks, scene),
                )
            )
    return RunReport(scenario.name, scenario.path.name, run, tuple(turns), _totals(tuple(turns)))


def _totals(turns: tuple[TurnReport, ...]) -> Totals:
    checks = tuple(check for turn in turns for check in turn.checks)
    cost = sum(turn.cost_usd for turn in turns)
    return Totals(
        len(turns), sum(check.passed for check in checks), len(checks), cost, cost / len(turns)
    )


def _markdown(report: Report) -> str:
    sections = ["# Play-test report"]
    for run in report.runs:
        sections.extend(
            (
                f"## {run.scenario} · Run {run.run}\n\nScenario file: {run.scenario_file}",
                *(_turn_markdown(turn) for turn in run.turns),
                f"**Run totals** · {_totals_line(run.totals)}",
            )
        )
    sections.append(f"## Totals\n\n{_totals_line(report.totals)}")
    return "\n\n".join(sections) + "\n"


def _turn_markdown(turn: TurnReport) -> str:
    scene = turn.scene_now
    present = ", ".join(scene.present) or "Nobody"
    roles = ", ".join(f"{role.role} ${role.cost_usd:.6f}" for role in turn.cost_by_role)
    text = (
        f"### Turn {turn.turn}\n\n"
        f"**Player**\n\n{_quote(turn.player_input)}\n\n"
        f"**Narration**\n\n{_quote(turn.narration)}\n\n"
        f"**Scene now**\n\n- Location: {scene.location or 'Unknown'}\n- Present: {present}\n\n"
        f"**Cost (USD)**: ${turn.cost_usd:.6f} ({roles or 'no model calls'})"
    )
    if not turn.checks:
        return text
    checks = [
        f"- {'PASS' if check.passed else 'FAIL'} · {check.kind}: {check.text}"
        for check in turn.checks
    ]
    return text + "\n\n**Checks**\n\n" + "\n".join(checks)


def _quote(text: str) -> str:
    return "\n".join(f"> {line}" for line in text.split("\n"))


def _totals_line(totals: Totals) -> str:
    return (
        f"{totals.checks_passed}/{totals.checks_total} checks passed over {totals.turns} turns. "
        f"Total: ${totals.total_cost_usd:.6f} USD. "
        f"Average per turn: ${totals.average_cost_usd:.6f} USD."
    )
