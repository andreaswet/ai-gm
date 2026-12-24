"""Load scripted play-test turns and check the committed scene."""

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from aigm import registry
from aigm.session import EntityView, SceneSnapshot

CHECK_KINDS = (
    "location",
    "within",
    "outside",
    "present",
    "absent",
    "exists",
    "missing",
    "inside",
    "named",
    "returning",
    "rolled",
    "regions",
    "hurt",
    "down",
    "mentions",
    "sites",
    "vague",
    "way",
)
FLAG_KINDS = ("rolled", "hurt", "way")
MAP_KINDS = ("sites", "vague", "way")
"""Checks on the map, evaluated from the game state by ``playtest_sites`` (#857)."""

type Phrase = str | tuple[str, ...]


@dataclass(frozen=True)
class Returning:
    turn: int
    match: Phrase


@dataclass(frozen=True)
class Check:
    kind: str
    value: Phrase | bool | int | tuple[Phrase, Phrase] | Returning


@dataclass(frozen=True)
class CheckResult:
    kind: str
    text: str
    passed: bool


@dataclass(frozen=True)
class ScenarioTurn:
    say: str
    checks: tuple[Check, ...]


@dataclass(frozen=True)
class Scenario:
    path: Path
    name: str
    ruleset: str
    player: str
    seed: int
    turns: tuple[ScenarioTurn, ...]
    setting: str | None = None
    rules: str | None = None
    """Rules pack ID, for rulesets that use one (D-024)."""
    start: str | None = None
    """A start in the setting: the place and people the GM set up before turn 1 (D-077)."""
    hero: tuple[tuple[str, str], ...] | None = None
    """Creator choices (step ID, choice) for a ruleset with a creator; the rest is rolled.
    ``None`` keeps the plain stand-in character."""
    items: Mapping[str, int] | None = None
    """What the hero carries from the start, on top of their kit (#834)."""
    coins: Mapping[str, int] | None = None
    """The hero's coins from the start, by coin name (#834)."""


def load_scenarios(path: Path) -> tuple[Scenario, ...]:
    if not path.is_dir():
        return (load_scenario(path),)
    files = sorted(file for file in path.glob("*.toml") if file.is_file())
    if not files:
        raise ValueError(f"{path}: no TOML scenarios found")
    return tuple(load_scenario(file) for file in files)


def load_scenario(path: Path) -> Scenario:
    try:
        with path.open("rb") as source:
            data = tomllib.load(source)
        _only_keys(
            data,
            (
                *("name", "ruleset", "player", "seed", "turns", "setting", "rules", "start"),
                *("hero", "items", "coins"),
            ),
        )
        name = _text(data.get("name"), "name")
        ruleset = _text(data.get("ruleset"), "ruleset")
        if ruleset not in registry.available():
            raise ValueError(f"unknown ruleset {ruleset!r}")
        player = _text(data.get("player"), "player")
        seed = data.get("seed")
        if type(seed) is not int:
            raise ValueError("seed must be an integer")
        if "start" in data and "setting" not in data:
            raise ValueError("a start needs a setting")
        turns = data.get("turns")
        if not isinstance(turns, list) or not turns:
            raise ValueError("expected at least one [[turns]] table")
        return Scenario(
            path,
            name,
            ruleset,
            player,
            seed,
            tuple(_load_turn(i, turn) for i, turn in enumerate(turns, 1)),
            _text(data["setting"], "setting").strip() if "setting" in data else None,
            _text(data["rules"], "rules").strip() if "rules" in data else None,
            _text(data["start"], "start").strip() if "start" in data else None,
            _hero(data["hero"]) if "hero" in data else None,
            _counts(data["items"], "items") if "items" in data else None,
            _counts(data["coins"], "coins") if "coins" in data else None,
        )
    except ValueError as exc:
        raise ValueError(f"{path}: {exc}") from exc


def _load_turn(number: int, data: object) -> ScenarioTurn:
    try:
        if not isinstance(data, dict):
            raise ValueError("expected a turn table")
        _only_keys(data, ("say", *CHECK_KINDS))
        say = _text(data.get("say"), "say")
        checks = []
        for kind in CHECK_KINDS:
            if kind not in data:
                continue
            value = data[kind]
            if kind in FLAG_KINDS:
                if not isinstance(value, bool):
                    raise ValueError(f"{kind} must be a boolean")
                checks.append(Check(kind, value))
                continue
            if kind in ("regions", "sites", "vague"):
                if type(value) is not int or value < 0:
                    raise ValueError(f"{kind} must be a non-negative integer")
                checks.append(Check(kind, value))
                continue
            if kind == "inside":
                if not isinstance(value, list) or len(value) != 2:
                    raise ValueError("inside must be a pair of phrases: [child, parent]")
                child, parent = value
                checks.append(Check(kind, (_load_phrase(child, kind), _load_phrase(parent, kind))))
                continue
            if kind == "returning":
                if not isinstance(value, dict):
                    raise ValueError("returning must be a table with turn and match")
                _only_keys(value, ("turn", "match"))
                earlier = value.get("turn")
                if type(earlier) is not int or not 1 <= earlier < number:
                    raise ValueError("returning.turn must be an earlier turn number")
                checks.append(
                    Check(
                        kind,
                        Returning(earlier, _load_phrase(value.get("match"), "returning.match")),
                    )
                )
                continue
            phrases = value if isinstance(value, list) else [value]
            loaded = [_load_phrase(phrase, kind) for phrase in phrases]
            if kind == "mentions":
                # A memory check: the narration must recall it, not echo the player's words.
                echoed = [
                    p
                    for phrase in loaded
                    for p in _alternatives(phrase)
                    if whole_phrase_pattern(p).search(say.casefold())
                ]
                if echoed:
                    raise ValueError(f"mentions {echoed[0]!r} is already in this turn's say")
            checks.extend(Check(kind, phrase) for phrase in loaded)
        return ScenarioTurn(say, tuple(checks))
    except ValueError as exc:
        raise ValueError(f"turn {number}: {exc}") from exc


def _load_phrase(value: object, kind: str) -> Phrase:
    if isinstance(value, dict):
        _only_keys(value, ("any",))
        options = value.get("any")
        if not isinstance(options, list) or not options:
            raise ValueError(f"{kind}.any must be a non-empty list of phrases")
        return tuple(_text(option, f"{kind}.any").strip() for option in options)
    return _text(value, kind).strip()


def _only_keys(data: dict[str, object], keys: tuple[str, ...]) -> None:
    unknown = sorted(data.keys() - set(keys))
    if unknown:
        raise ValueError(f"unexpected field(s): {', '.join(unknown)}")


def _hero(value: object) -> tuple[tuple[str, str], ...]:
    if not isinstance(value, dict) or not all(
        isinstance(k, str) and isinstance(v, str) and v.strip() for k, v in value.items()
    ):
        raise ValueError("hero must be a table of creator step = choice")
    return tuple(value.items())


def _counts(value: object, field: str) -> dict[str, int]:
    if not isinstance(value, dict) or not value:
        raise ValueError(f"{field} must be a table of name = count")
    for key, count in value.items():
        if not key.strip() or type(count) is not int or count < 1:
            raise ValueError(f"{field} counts must be whole numbers of at least 1")
    return dict(value)


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def evaluate_checks(
    checks: tuple[Check, ...],
    scene: SceneSnapshot,
    *,
    rolled: bool,
    earlier_cast: Mapping[int, tuple[EntityView, ...]] | None = None,
    narration: str = "",
) -> tuple[CheckResult, ...]:
    locations = scene.place_chain or ((scene.location,) if scene.location is not None else ())
    candidates = {
        "location": (scene.location,) if scene.location is not None else (),
        "within": locations,
        "outside": locations,
        "present": scene.present,
        "absent": scene.present,
        "exists": scene.entities,
    }
    results = []
    for check in checks:
        value = check.value
        if check.kind in MAP_KINDS:
            continue  # needs the game state: see playtest_sites.map_checks
        if isinstance(value, Returning):
            first_cast = earlier_cast.get(value.turn, ()) if earlier_cast is not None else ()
            results.append(_returning(value, first_cast, scene))
            continue
        if isinstance(value, bool):
            found = rolled if check.kind == "rolled" else _hurt(scene.player)
            results.append(CheckResult(check.kind, str(value).lower(), found == value))
            continue
        if check.kind == "regions":
            regions = sum(entity.scale == "region" for entity in scene.entities)
            results.append(
                CheckResult(check.kind, f"expected {value}, found {regions}", regions == value)
            )
            continue
        if check.kind == "inside":
            child, parent = value
            children, parents = _alternatives(child), _alternatives(parent)
            text = f"{' or '.join(children)} → {' or '.join(parents)}"
            results.append(CheckResult(check.kind, text, _inside(scene, children, parents)))
            continue
        phrases = _alternatives(value)
        if check.kind == "mentions":
            matched = any(whole_phrase_pattern(p).search(narration.casefold()) for p in phrases)
        elif check.kind in ("location", "within", "outside"):
            matched = any(
                _matches_pattern(
                    candidates[check.kind],
                    re.compile(rf"(?<!\w){re.escape(p.casefold())}(?!\w)"),
                )
                for p in phrases
            )
        elif check.kind == "down":
            matched = any(
                _matches(entity, phrase) and entity.health is not None and entity.health[0] == 0
                for phrase in phrases
                for entity in scene.entities
            )
        elif check.kind == "named":
            matched = any(_matches_named(scene.entities, phrase) for phrase in phrases)
        elif check.kind == "missing":
            matched = any(
                _matches_pattern(scene.entities, whole_phrase_pattern(phrase)) for phrase in phrases
            )
        else:
            matched = any(
                _matches(entity, phrase) for phrase in phrases for entity in candidates[check.kind]
            )
        results.append(
            CheckResult(
                check.kind,
                " or ".join(phrases),
                not matched if check.kind in ("outside", "absent", "missing") else matched,
            )
        )
    return tuple(results)


def _returning(
    check: Returning, first_cast: tuple[EntityView, ...], scene: SceneSnapshot
) -> CheckResult:
    phrases = _alternatives(check.match)
    # A returning check is about a person: a place named after them, such as "Brenna's
    # Forge", is not a second copy of them.
    original = {
        entity.id
        for entity in first_cast
        if entity.scale is None and any(_matches(entity, phrase) for phrase in phrases)
    }
    known = {
        entity.id
        for entity in scene.entities
        if entity.id in original
        or (entity.scale is None and any(_matches(entity, phrase) for phrase in phrases))
    }
    present = known.intersection(entity.id for entity in scene.present)
    text = (
        f"{' or '.join(phrases)} from turn {check.turn} · "
        f"then {', '.join(sorted(original)) or 'none'} · "
        f"present {', '.join(sorted(present)) or 'none'} · "
        f"known {', '.join(sorted(known)) or 'none'}"
    )
    return CheckResult("returning", text, len(original) == 1 and original == present == known)


def _hurt(player: EntityView | None) -> bool:
    health = player.health if player else None
    return health is not None and health[0] < health[1]


def _alternatives(phrase: Phrase) -> tuple[str, ...]:
    return (phrase,) if isinstance(phrase, str) else phrase


def _inside(scene: SceneSnapshot, children: tuple[str, ...], parents: tuple[str, ...]) -> bool:
    parent_ids = {
        entity.id
        for entity in scene.entities
        if any(_matches(entity, phrase) for phrase in parents)
    }
    return any(
        parent_ids.intersection(scene.place_ancestors.get(entity.id, ()))
        and any(_matches(entity, phrase) for phrase in children)
        for entity in scene.entities
    )


def _matches(entity: EntityView, phrase: str) -> bool:
    needle = phrase.casefold()
    return any(
        needle in value.casefold() for value in (entity.id, entity.name, entity.label) if value
    )


def whole_phrase_pattern(phrase: str) -> re.Pattern[str]:
    """Match a case-folded phrase with no letter immediately before or after it."""
    return re.compile(r"(?<![^\W\d_])" + re.escape(phrase.casefold()) + r"(?![^\W\d_])")


def _matches_pattern(entities: tuple[EntityView, ...], pattern: re.Pattern[str]) -> bool:
    return any(
        pattern.search(value.casefold())
        for entity in entities
        for value in (entity.id, entity.name, entity.label)
        if value
    )


def _matches_named(entities: tuple[EntityView, ...], phrase: str) -> bool:
    pattern = whole_phrase_pattern(phrase)
    return any(
        entity.name
        and not pattern.search(entity.name.casefold())
        and (
            pattern.search(entity.id.casefold())
            or (entity.label and pattern.search(entity.label.casefold()))
        )
        for entity in entities
    )
