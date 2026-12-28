"""Golden rule 2: the platform imports and names no game, and games never import each other."""

import ast
import re
from importlib.util import resolve_name
from pathlib import Path

import pytest

from aigm import registry

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "aigm"
GAMES = SRC / "rulesets"
PLATFORM = [p for p in sorted(SRC.rglob("*.py")) if GAMES not in p.parents]
NAMES = re.compile(r"\b(d20|d20_dr|simple_d6|pirate borg|dragonbane)\b", re.I)


def _imports(path: Path, text: str | None = None) -> list[str]:
    package = ".".join(("aigm", *path.parent.relative_to(SRC).parts))
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8") if text is None else text)):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            module = resolve_name("." * node.level + (node.module or ""), package)
            names.append(module)
            names += [f"{module}.{a.name}" for a in node.names]
    return names


def _games(names: list[str]) -> set[str]:
    """The games that imported names belong to."""
    return {n.split(".")[2] for n in names if n.startswith("aigm.rulesets.")}


def test_the_platform_imports_no_game() -> None:
    assert PLATFORM
    for path in PLATFORM:
        assert not _games(_imports(path)), path


def test_the_platform_names_no_game() -> None:
    for path in [*PLATFORM, *sorted((ROOT / "prompts").glob("*.v*.md"))]:
        named = NAMES.search(path.read_text(encoding="utf-8"))
        assert named is None, f"{path} names {named}"


@pytest.mark.parametrize("game", registry.available())
def test_a_game_imports_no_other_game(game: str) -> None:
    for path in sorted((GAMES / game).rglob("*.py")):
        assert _games(_imports(path)) <= {game}, path


@pytest.mark.parametrize(
    "line",
    [
        "import aigm.rulesets.other.pack",
        "from aigm.rulesets import other",
        "from aigm.rulesets.other import pack",
        "from ..other import pack",
        "from .. import other",
    ],
)
def test_every_way_to_import_a_game_is_seen(line: str) -> None:
    assert _games(_imports(GAMES / "mine" / "new.py", line)) == {"other"}


FRONT_ENDS = ("aigm.cli", "aigm.web", "fastapi", "starlette", "uvicorn")


def test_session_does_not_import_front_ends():
    for py in (SRC / "session").rglob("*.py"):
        for name in _imports(py):
            assert not any(name == front or name.startswith(front + ".") for front in FRONT_ENDS), (
                f"{py} imports {name}"
            )


def test_web_only_imports_game_code_through_session_and_registry():
    allowed = ("aigm.web", "aigm.session", "aigm.registry")
    for py in (SRC / "web").rglob("*.py"):
        for name in _imports(py):
            if name.startswith("aigm."):
                assert any(name == pkg or name.startswith(pkg + ".") for pkg in allowed), (
                    f"{py} imports {name}"
                )
