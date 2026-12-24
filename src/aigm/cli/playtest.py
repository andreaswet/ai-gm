"""Play scripted scenarios through the same sessions used for interactive play."""

import json
import tomllib
from collections import Counter
from dataclasses import asdict, dataclass, replace
from inspect import signature
from itertools import groupby, product
from pathlib import Path
from tempfile import TemporaryDirectory

from aigm.coins import COINS
from aigm.core import Event
from aigm.memory import MemoryStore
from aigm.pipeline import DroppedDelta, TurnPrompts
from aigm.pipeline.details import last_asked
from aigm.pipeline.items import ITEMS
from aigm.session import (
    CampaignSession,
    EntityView,
    ProvidersFactory,
    RoleCost,
    RollView,
    SceneView,
    TurnView,
    config_path,
    data_directory,
    fake_providers,
    live_providers,
)

from .playtest_scenario import CheckResult, Scenario, evaluate_checks, load_scenarios
from .playtest_sites import QuestPlace, map_checks, quest_places, spark_picks, variety
from .playtest_style import STYLE_KINDS, TurnStyle, evaluate_style, repeated_phrases

DEFAULT_MAX_TURNS = 150
DEFAULT_OUT = Path("playtest-report")


@dataclass(frozen=True)
class DiceReport:
    action: str | None
    attribute: str | None
    odds: str
    rolls: tuple[RollView, ...]
    result: str | None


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
    dice: DiceReport | None
    location_description: str | None
    facts_saved: int
    new_places_without_description: int
    rejected: tuple[DroppedDelta, ...]
    health: tuple[str, ...] = ()
    """HP of the player and of everyone present who has HP, as "Name (id) 7/10"."""
    refused: str | None = None
    """Why the rules refused or held the player's action, as the player is told (#837)."""
    result: str | None = None
    """The rules' result on a turn with no dice, such as an action already used (#837)."""
    sparks: tuple[str, ...] = ()
    """The quest kind and setting code leaned the AI towards this turn (D-225, #857)."""


@dataclass(frozen=True)
class Totals:
    turns: int
    checks_passed: int
    checks_total: int
    total_cost_usd: float
    average_cost_usd: float
    odds_counts: dict[str, int]
    facts_saved: int
    new_places_without_description: int
    rejected: int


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
    seed: int
    turns: tuple[TurnReport, ...]
    totals: Totals
    style_totals: StyleTotals
    repeated_phrases: dict[str, int]
    error: str | None
    average_cost_turns_1_10_usd: float | None
    average_cost_turns_51_60_usd: float | None
    cost_share_by_role_percent: dict[str, float]
    entity_count: int
    quest_places: tuple[QuestPlace, ...] = ()
    """Places code put on the map in play (D-217, #857)."""
    variety: dict[str, object] | None = None
    """How varied the made-up quests were, when any were made or sparked (#857)."""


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
    narrator: int | None = None
    """The narrator prompt version played, so versions can be compared (D-071)."""


def playtest(
    path: Path,
    *,
    runs: int,
    config: Path | None,
    out: Path,
    max_turns: int,
    narrator: int | None = None,
) -> None:
    if runs < 1 or max_turns < 1:
        raise ValueError("--runs and --max-turns must be positive")
    scenarios = load_scenarios(path)
    planned_turns = runs * sum(len(scenario.turns) for scenario in scenarios)
    if planned_turns > max_turns:
        raise ValueError(
            f"Play-test needs {planned_turns} turns, exceeding --max-turns {max_turns}"
        )

    factory = _provider_factory(config if config is not None else config_path())
    prompts = TurnPrompts.load() if narrator is None else TurnPrompts.load(narrator=narrator)
    attempted_runs = []
    error = None
    for scenario, repeat in product(scenarios, range(1, runs + 1)):
        run, error = _run(scenario, repeat, factory, prompts)
        attempted_runs.append(run)
        if error is not None:
            break
    scenario_runs = groupby(attempted_runs, key=lambda run: run.scenario_file)
    report = Report(
        runs=tuple(attempted_runs),
        scenarios=tuple(_scenario_totals(tuple(group)) for _, group in scenario_runs),
        totals=_totals(tuple(turn for run in attempted_runs for turn in run.turns)),
        style_totals=_style_totals(
            tuple(run.turns for run in attempted_runs), stopped=error is not None
        ),
        narrator=narrator or signature(TurnPrompts.load).parameters["narrator"].default,
    )
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(
        json.dumps(asdict(report), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (out / "report.md").write_text(_markdown(report), encoding="utf-8")
    print(f"Play-test reports written to {out}")
    if error is not None:
        raise error


def _provider_factory(config: Path) -> ProvidersFactory:
    with config.open("rb") as source:
        options = tomllib.load(source).get("playtest", {})
    if not isinstance(options, dict) or type(options.get("fake", False)) is not bool:
        raise ValueError(f"{config}: [playtest].fake must be a boolean")
    if options.get("fake"):
        return fake_providers
    providers = live_providers(config)
    return lambda _line: providers


def _equip(session: CampaignSession, scenario: Scenario) -> None:
    """Make the scenario's hero with the creator, then give the items and coins its story
    assumes (#834), all before turn 1."""
    if scenario.hero is not None and (pc := session.creating()) is not None:
        for step, choice in scenario.hero:
            session.create_step(pc, "choose", step, choice)
        session.create_step(pc, "roll_rest")
        session.create_step(pc, "finish")
    if not scenario.items and not scenario.coins:
        return
    state = session._state
    attrs = state.entities[session._player_id].attrs
    for key, more in ((ITEMS, scenario.items), (COINS, scenario.coins)):
        held = attrs.setdefault(key, {})
        for name, count in (more or {}).items():
            held[name] = held.get(name, 0) + count
    with session._open() as store:
        store.replace_initial_state(state)


def _run(
    scenario: Scenario, run: int, factory: ProvidersFactory, prompts: TurnPrompts | None = None
) -> tuple[RunReport, Exception | None]:
    seed = scenario.seed + run - 1
    error = None
    with TemporaryDirectory(prefix="aigm-playtest-") as directory:
        session = CampaignSession.create(
            Path(directory) / "campaign.sqlite3",
            scenario.ruleset,
            scenario.player,
            seed,
            providers_factory=factory,
            setting_id=scenario.setting,
            rules_pack=scenario.rules,
            data_dir=data_directory(default=scenario.path.parent),
            start=scenario.start,
            build=scenario.hero is not None,
        )
        _equip(session, scenario)
        if prompts is not None:
            session._prompts = prompts
        turns = []
        known_ids = {entity.id for entity in session.scene_snapshot().entities}
        earlier_cast: dict[int, tuple[EntityView, ...]] = {}
        earlier_sentences: set[str] = set()
        spent: dict[str | None, set[str]] = {}
        first_seen: dict[str, int] = {}
        sparks: list[str] = []
        atlas = session.setting.atlas if session.setting is not None else None
        for turn in scenario.turns:
            try:
                result = session.play_turn(turn.say)
            except Exception as exc:
                # Provider SDK errors can propagate without a CompletionError wrapper.
                error = exc
                break
            scene = session.scene_snapshot()
            location = " · ".join(place.title for place in scene.place_chain) or None
            missing_descriptions = sum(
                entity.id not in known_ids and entity.scale is not None and not entity.description
                for entity in scene.entities
            )
            known_ids = {entity.id for entity in scene.entities}
            event = _latest_event(session.path)
            state = session._state
            for entity_id in state.entities:
                first_seen.setdefault(entity_id, result.turn)
            picked = spark_picks(event.rolls)
            sparks.extend(picked)
            # `rolled` checks the player's own action; foes' attacks roll too (D-033).
            rolled = bool(result.player_rolled)
            fighters = dict.fromkeys((*((scene.player,) if scene.player else ()), *scene.present))
            turns.append(
                TurnReport(
                    result.turn,
                    result.player_input,
                    result.narration,
                    replace(scene.display(), location=location),
                    result.cost_usd,
                    result.cost_by_role,
                    evaluate_checks(
                        turn.checks,
                        scene,
                        rolled=rolled,
                        earlier_cast=earlier_cast,
                        narration=result.narration,
                    )
                    + map_checks(turn.checks, state, atlas, result.narration),
                    evaluate_style(
                        *(result.narration, scenario.player, scene, earlier_sentences, spent),
                        asked=last_asked(state).get("turn") == result.turn,
                    ),
                    _dice_report(event, result) if result.rolls else None,
                    scene.location.description if scene.location else None,
                    result.facts_saved or 0,
                    missing_descriptions,
                    result.rejected,
                    tuple(
                        f"{entity.display_name} {entity.health[0]}/{entity.health[1]}"
                        for entity in fighters
                        if entity.health is not None
                    ),
                    result.intent_error,
                    None if result.rolls else result.outcome,
                    picked,
                )
            )
            earlier_cast[scene.turn] = scene.present
        places = quest_places(session._state, first_seen)
    run_turns = tuple(turns)
    totals = _totals(run_turns)
    role_costs = dict.fromkeys(("intent", "narrator", "extractor"), 0.0)
    for turn in run_turns:
        for role in turn.cost_by_role:
            role_costs[role.role] = role_costs.get(role.role, 0.0) + role.cost_usd
    report = RunReport(
        scenario=scenario.name,
        scenario_file=scenario.path.name,
        run=run,
        seed=seed,
        turns=run_turns,
        totals=totals,
        style_totals=_style_totals((run_turns,), stopped=error is not None),
        repeated_phrases=repeated_phrases(tuple(turn.narration for turn in run_turns)),
        error=f"{type(error).__name__}: {error}" if error is not None else None,
        average_cost_turns_1_10_usd=_average_cost(run_turns, 1, 10),
        average_cost_turns_51_60_usd=_average_cost(run_turns, 51, 60),
        cost_share_by_role_percent={
            role: 100 * cost / totals.total_cost_usd if totals.total_cost_usd else 0.0
            for role, cost in role_costs.items()
        },
        entity_count=len(known_ids),
        quest_places=places,
        variety=variety(places, sparks) if places or sparks else None,
    )
    return report, error


def _average_cost(turns: tuple[TurnReport, ...], first: int, last: int) -> float | None:
    if len(turns) < last:
        return None
    return sum(turn.cost_usd for turn in turns[first - 1 : last]) / (last - first + 1)


def _latest_event(campaign: Path) -> Event:
    with MemoryStore(campaign, require_campaign=True) as store:
        (event,) = store.recent_events(1)
    return event


def _dice_report(event: Event, turn: TurnView) -> DiceReport:
    # The session view exposes the dice and outcome. The committed event also has
    # the action and the effective odds used by the ruleset.
    params = event.action.params if event.action else {}
    attribute = params.get("attribute", params.get("skill"))
    label = next((roll.label for roll in turn.rolls if roll.label.endswith((" test", " roll"))), "")
    if label:
        attribute = label.rsplit(" ", 1)[0]
    odds = event.resolution.details.get("odds", "normal") if event.resolution else "normal"
    return DiceReport(
        event.action.kind if event.action else None,
        attribute if isinstance(attribute, str) else None,
        odds,
        turn.rolls,
        turn.outcome,
    )


def _scenario_totals(runs: tuple[RunReport, ...]) -> ScenarioTotals:
    return ScenarioTotals(
        runs[0].scenario,
        runs[0].scenario_file,
        _totals(tuple(turn for run in runs for turn in run.turns)),
        _style_totals(tuple(run.turns for run in runs), stopped=runs[-1].error is not None),
    )


def _totals(turns: tuple[TurnReport, ...]) -> Totals:
    checks = tuple(check for turn in turns for check in turn.checks)
    cost = sum(turn.cost_usd for turn in turns)
    return Totals(
        turns=len(turns),
        checks_passed=sum(check.passed for check in checks),
        checks_total=len(checks),
        total_cost_usd=cost,
        average_cost_usd=cost / len(turns) if turns else 0.0,
        odds_counts=dict(
            Counter(turn.dice.odds for turn in turns if turn.dice and turn.dice.action == "test")
        ),
        facts_saved=sum(turn.facts_saved for turn in turns),
        new_places_without_description=sum(turn.new_places_without_description for turn in turns),
        rejected=sum(len(turn.rejected) for turn in turns),
    )


def _style_totals(runs: tuple[tuple[TurnReport, ...], ...], *, stopped: bool) -> StyleTotals:
    styles = tuple(turn.style for run in runs for turn in run)
    completed_runs = runs[:-1] if stopped else runs
    checks_passed = dict.fromkeys(STYLE_KINDS, 0)
    for style in styles:
        for check in style.checks:
            checks_passed[check.kind] += check.passed
    return StyleTotals(
        average_words=sum(style.words for style in styles) / len(styles) if styles else 0.0,
        longest_words=max((style.words for style in styles), default=0),
        turns_in_range=sum(style.in_range for style in styles),
        turns_over_limit=sum(style.over_limit for style in styles),
        length_runs_passed=sum(
            5 * sum(turn.style.in_range for turn in run) >= 4 * len(run) for run in completed_runs
        ),
        length_runs_total=len(completed_runs),
        checks_passed=checks_passed,
    )


def _markdown(report: Report) -> str:
    sections = ["# Play-test report"]
    if report.narrator is not None:
        sections.append(f"**Narrator prompt** · v{report.narrator}")
    stopped = report.runs[-1]
    if stopped.error is not None:
        sections.append(
            f"**Stopped** · {stopped.scenario} · Run {stopped.run}\n\n{_quote(stopped.error)}"
        )
    for run in report.runs:
        sections.append(
            f"## {run.scenario} · Run {run.run}\n\nScenario file: {run.scenario_file}  \n"
            f"Seed: {run.seed}"
        )
        sections.extend(_turn_markdown(turn) for turn in run.turns)
        if run.repeated_phrases:
            phrases = "\n".join(
                f"- {phrase} ({count} turns)" for phrase, count in run.repeated_phrases.items()
            )
            sections.append("**Repeated phrases**\n\n" + phrases)
        sections.append(f"**Run totals**\n\n{_totals_markdown(run.totals, run.style_totals)}")
        costs = (run.average_cost_turns_1_10_usd, run.average_cost_turns_51_60_usd)
        early, late = (f"${cost:.6f}" if cost is not None else "—" for cost in costs)
        shares = ", ".join(
            f"{role} {share:.1f}%" for role, share in run.cost_share_by_role_percent.items()
        )
        sections.append(
            "**Average cost per turn (USD)**\n\n"
            "| Turns 1–10 | Turns 51–60 |\n"
            "| ---: | ---: |\n"
            f"| {early} | {late} |\n\n"
            f"**Share of total cost** · {shares}\n\n"
            f"**Entities at end** · {run.entity_count}"
        )
        if run.quest_places:
            sections.append(_places_markdown(run.quest_places))
        if run.variety:
            sections.append(
                "**Variety**\n\n"
                + "\n".join(f"- {key}: {value}" for key, value in run.variety.items())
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
    description = (
        f"\n- Description: {turn.location_description}" if turn.location_description else ""
    )
    text = (
        f"### Turn {turn.turn}\n\n"
        f"**Player**\n\n{_quote(turn.player_input)}\n\n"
        f"**Narration**\n\n{_quote(turn.narration)}\n\n"
        f"**Scene now**\n\n- Location: {scene.location or 'Unknown'}{description}\n"
        f"- Present: {present}\n"
        f"- HP: {', '.join(turn.health) or 'None'}\n\n"
        f"**Cost (USD)**: ${turn.cost_usd:.6f} ({roles or 'no model calls'})\n\n"
        f"**Facts saved** · {turn.facts_saved}\n\n"
        f"**New places without a description** · {turn.new_places_without_description}"
    )
    if turn.dice:
        dice = turn.dice
        rolls = "; ".join(
            f"{len(roll.results)}d{roll.sides} [{', '.join(map(str, roll.results))}]"
            for roll in dice.rolls
        )
        text += (
            f"\n\n**Dice** · {dice.action or 'No player action'} · "
            f"{dice.attribute or 'Unknown attribute'} · {dice.odds} · {rolls}"
            f"\n\n**Result** · {dice.result or 'No recorded result'}"
        )
    elif turn.result:
        text += f"\n\n**Result** · {turn.result}"
    if turn.refused:
        text += f"\n\n**Refused** · {turn.refused}"
    if turn.sparks:
        text += f"\n\n**Sparks** · {', '.join(turn.sparks)}"
    if turn.checks:
        text += "\n\n**State checks**\n\n" + "\n".join(map(_check_line, turn.checks))
    text += "\n\n**Rejected**\n\n" + ("\n".join(map(_rejected_line, turn.rejected)) or "None")
    style = turn.style
    length_status = "in range" if style.in_range else "outside 80–200"
    if style.over_limit:
        length_status = "over 350"
    return (
        text
        + f"\n\n**Narrator style**\n\n- Length: {style.words} words ({length_status})\n"
        + "\n".join(map(_check_line, style.checks))
    )


def _places_markdown(places: tuple[QuestPlace, ...]) -> str:
    rows = "\n".join(
        f"| {p.turn or '—'} | {p.name} | {p.type or '—'} | {p.lead}{' (false)' if p.false else ''} "
        f"| {p.near or '—'} | {list(p.hex) if p.hex else '—'} | {p.told.replace('|', '/') or '—'} |"
        for p in places
    )
    return (
        "**Quest places made in play**\n\n"
        "| Turn | Name | Type | Lead | Near | Hex | Told |\n"
        "| ---: | --- | --- | --- | --- | --- | --- |\n" + rows
    )


def _rejected_line(rejection: DroppedDelta) -> str:
    proposal = json.dumps(rejection.proposal, ensure_ascii=False, separators=(",", ":"))
    if len(proposal) > 160:
        proposal = proposal[:159] + "…"
    proposal = proposal.replace("`", r"\u0060")
    return f"- `{proposal}` · {rejection.reason}"


def _check_line(check: CheckResult) -> str:
    detail = f": {check.text}" if check.text else ""
    return f"- {'PASS' if check.passed else 'FAIL'} · {check.kind}{detail}"


def _quote(text: str) -> str:
    return "\n".join(f"> {line}" for line in text.split("\n"))


def _totals_markdown(totals: Totals, style: StyleTotals) -> str:
    rates = ", ".join(
        f"{kind} {passed}/{totals.turns}" for kind, passed in style.checks_passed.items()
    )
    odds = ", ".join(f"{word} {count}" for word, count in sorted(totals.odds_counts.items()))
    return (
        f"**State and cost** · "
        f"{totals.checks_passed}/{totals.checks_total} checks passed over {totals.turns} turns. "
        f"Total: ${totals.total_cost_usd:.6f} USD. "
        f"Average per turn: ${totals.average_cost_usd:.6f} USD.\n\n"
        f"**Facts saved** · {totals.facts_saved}\n\n"
        f"**New places without a description** · {totals.new_places_without_description}\n\n"
        f"**Rejected** · {totals.rejected}\n\n"
        f"**Test odds used** · {odds or 'No tests rolled'}.\n\n"
        f"**Narrator style** · {style.length_runs_passed}/{style.length_runs_total} runs passed "
        f"length ({style.turns_in_range}/{totals.turns} turns at 80–200 words, "
        f"{style.turns_over_limit} over 350). Average: {style.average_words:.1f} words. "
        f"Longest: {style.longest_words} words. Checks passed: {rates}."
    )
