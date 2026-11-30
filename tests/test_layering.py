"""Golden rule 2: engine packages never import a concrete ruleset."""

import ast
from importlib.util import resolve_name
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "aigm"
ENGINE = ["core", "memory", "llm", "pipeline", "session"]


def _imports(path: Path) -> list[str]:
    package = ".".join(("aigm", *path.parent.relative_to(SRC).parts))
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            module = resolve_name("." * node.level + (node.module or ""), package)
            names.append(module)
            names += [f"{module}.{a.name}" for a in node.names]
    return names


@pytest.mark.parametrize("pkg", ENGINE)
def test_engine_does_not_import_rulesets(pkg):
    for py in (SRC / pkg).rglob("*.py"):
        for name in _imports(py):
            assert not name.startswith("aigm.rulesets"), f"{py} imports {name}"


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
