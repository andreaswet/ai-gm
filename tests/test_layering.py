"""Golden rule 2: engine packages never import a concrete ruleset."""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "aigm"
ENGINE = ["core", "memory", "llm", "pipeline"]


def _imports(path: Path) -> list[str]:
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
            names += [f"{node.module}.{a.name}" for a in node.names]
    return names


@pytest.mark.parametrize("pkg", ENGINE)
def test_engine_does_not_import_rulesets(pkg):
    for py in (SRC / pkg).rglob("*.py"):
        for name in _imports(py):
            assert not name.startswith("aigm.rulesets"), f"{py} imports {name}"
