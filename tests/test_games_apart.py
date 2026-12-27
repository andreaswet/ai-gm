"""The platform knows no game, and the games don't know each other (D-399)."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from aigm import registry

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src" / "aigm"
GAMES = SOURCE / "rulesets"
NAMES = re.compile(rf"\b({'|'.join([*registry.available(), 'pirate borg', 'dragonbane'])})\b", re.I)


def _imports(path: Path, text: str) -> set[str]:
    """The full names of everything a file imports, relative imports included."""
    package = ("aigm", *path.relative_to(SOURCE).parent.parts)
    found: set[str] = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else ()
            module = ".".join([*base, *([node.module] if node.module else [])])
            found |= {f"{module}.{a.name}" for a in node.names}
    return found


def _games_in(path: Path, text: str) -> set[str]:
    """The games a file imports from."""
    return {
        game
        for game in registry.available()
        for name in _imports(path, text)
        if f"{name}.".startswith(f"aigm.rulesets.{game}.")
    }


def _platform() -> list[Path]:
    return [p for p in sorted(SOURCE.rglob("*.py")) if GAMES not in p.parents]


def test_the_platform_imports_no_game() -> None:
    assert _platform()
    for path in _platform():
        assert not _games_in(path, path.read_text(encoding="utf-8")), path


def test_the_platform_names_no_game() -> None:
    for path in [*_platform(), *sorted((ROOT / "prompts").glob("*.v*.md"))]:
        named = NAMES.search(path.read_text(encoding="utf-8"))
        assert named is None, f"{path} names {named}"


@pytest.mark.parametrize("game", registry.available())
def test_a_game_imports_no_other_game(game: str) -> None:
    for path in sorted((GAMES / game).rglob("*.py")):
        assert _games_in(path, path.read_text(encoding="utf-8")) <= {game}, path


@pytest.mark.parametrize(
    "line",
    [
        "import aigm.rulesets.d20.pack",
        "from aigm.rulesets import d20",
        "from aigm.rulesets.d20 import pack",
        "from ..d20 import pack",
        "from .. import d20",
    ],
)
def test_every_way_to_import_a_game_is_seen(line: str) -> None:
    assert _games_in(GAMES / "d20_dr" / "new.py", line) == {"d20"}
