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
from .playtest_style import STYLE_KINDS, TurnStyle, evaluate_style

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
    style: TurnStyle


@dataclass(frozen=True)
class Totals:
    turns: int
    checks_passed: int
    checks_total: int
    total_cost_usd: float
    average_cost_usd: float


@dataclass(frozen=True)
class StyleTotals:
    average_words: float
    longest_words: int
    turns_in_range: int
    turns_over_limit: int
    length_runs_passed: int
    length_runs_total: int
    checks_passed: dict[str, int]


@dataclass(frozen=True)
class RunReport:
    scenario: str
    scenario_file: str
    run: int
    turns: tuple[TurnReport, ...]
    totals: Totals
    style_totals: StyleTotals


@dataclass(frozen=True)
class ScenarioTotals:
    scenario: str
    scenario_file: str
    totals: Totals
    style_totals: StyleTotals


@dataclass(frozen=True)
class Report:
    runs: tuple[RunReport, ...]
    scenarios: tuple[ScenarioTotals, ...]
    totals: Totals
    style_totals: StyleTotals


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
    scenario_runs = tuple(
        tuple(_run(scenario, run, factory) for run in range(1, runs + 1)) for scenario in scenarios
    )
    completed_runs = tuple(run for group in scenario_runs for run in group)
    report = Report(
        runs=completed_runs,
        scenarios=tuple(_scenario_totals(group) for group in scenario_runs),
        totals=_totals(tuple(turn for run in completed_runs for turn in run.turns)),
        style_totals=_style_totals(tuple(run.turns for run in completed_runs)),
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
        earlier_sentences: set[str] = set()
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
                    evaluate_checks(
                        turn.checks, scene, rolled=any(r.results for r in result.rolls)
                    ),
                    evaluate_style(result.narration, scenario.player, scene, earlier_sentences),
                )
            )
    run_turns = tuple(turns)
    return RunReport(
        scenario.name,
        scenario.path.name,
        run,
        run_turns,
        _totals(run_turns),
        _style_totals((run_turns,)),
    )


def _scenario_totals(runs: tuple[RunReport, ...]) -> ScenarioTotals:
    return ScenarioTotals(
        runs[0].scenario,
        runs[0].scenario_file,
        _totals(tuple(turn for run in runs for turn in run.turns)),
        _style_totals(tuple(run.turns for run in runs)),
    )


def _totals(turns: tuple[TurnReport, ...]) -> Totals:
    checks = tuple(check for turn in turns for check in turn.checks)
    cost = sum(turn.cost_usd for turn in turns)
    return Totals(
        len(turns), sum(check.passed for check in checks), len(checks), cost, cost / len(turns)
    )


def _style_totals(runs: tuple[tuple[TurnReport, ...], ...]) -> StyleTotals:
    styles = tuple(turn.style for run in runs for turn in run)
    checks_passed = dict.fromkeys(STYLE_KINDS, 0)
    for style in styles:
        for check in style.checks:
            checks_passed[check.kind] += check.passed
    return StyleTotals(
        average_words=sum(style.words for style in styles) / len(styles),
        longest_words=max(style.words for style in styles),
        turns_in_range=sum(style.in_range for style in styles),
        turns_over_limit=sum(style.over_limit for style in styles),
        length_runs_passed=sum(
            5 * sum(turn.style.in_range for turn in run) >= 4 * len(run) for run in runs
        ),
        length_runs_total=len(runs),
        checks_passed=checks_passed,
    )


def _markdown(report: Report) -> str:
    sections = ["# Play-test report"]
    for run in report.runs:
        sections.extend(
            (
                f"## {run.scenario} · Run {run.run}\n\nScenario file: {run.scenario_file}",
                *(_turn_markdown(turn) for turn in run.turns),
                f"**Run totals**\n\n{_totals_markdown(run.totals, run.style_totals)}",
            )
        )
    for scenario in report.scenarios:
        sections.append(
            f"## {scenario.scenario} · Scenario totals\n\n"
            f"{_totals_markdown(scenario.totals, scenario.style_totals)}"
        )
    sections.append(f"## Totals\n\n{_totals_markdown(report.totals, report.style_totals)}")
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
    if turn.checks:
        text += "\n\n**State checks**\n\n" + "\n".join(map(_check_line, turn.checks))
    style = turn.style
    length_status = "in range" if style.in_range else "outside 80–200"
    if style.over_limit:
        length_status = "over 350"
    return (
        text
        + f"\n\n**Narrator style**\n\n- Length: {style.words} words ({length_status})\n"
        + "\n".join(map(_check_line, style.checks))
    )


def _check_line(check: CheckResult) -> str:
    detail = f": {check.text}" if check.text else ""
    return f"- {'PASS' if check.passed else 'FAIL'} · {check.kind}{detail}"


def _quote(text: str) -> str:
    return "\n".join(f"> {line}" for line in text.split("\n"))


def _totals_markdown(totals: Totals, style: StyleTotals) -> str:
    rates = ", ".join(
        f"{kind} {passed}/{totals.turns}" for kind, passed in style.checks_passed.items()
    )
    return (
        f"**State and cost** · "
        f"{totals.checks_passed}/{totals.checks_total} checks passed over {totals.turns} turns. "
        f"Total: ${totals.total_cost_usd:.6f} USD. "
        f"Average per turn: ${totals.average_cost_usd:.6f} USD.\n\n"
        f"**Narrator style** · {style.length_runs_passed}/{style.length_runs_total} runs passed "
        f"length ({style.turns_in_range}/{totals.turns} turns at 80–200 words, "
        f"{style.turns_over_limit} over 350). Average: {style.average_words:.1f} words. "
        f"Longest: {style.longest_words} words. Checks passed: {rates}."
    )
