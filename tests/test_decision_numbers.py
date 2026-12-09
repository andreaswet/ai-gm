"""Decision numbers stay unique, and every cited decision exists (#247)."""

import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DECISIONS = ROOT / "docs" / "decisions"
NUMBER = re.compile(r"\bD-(\d{3})\b")
SEARCHED = ("src", "prompts", "tests", "docs", "scripts", "playtests")
TOP_FILES = ("AGENTS.md", "CLAUDE.md", "README.md")
TEXT = {".py", ".md", ".toml", ".txt", ".json", ".html", ".js", ".css", ".yml", ".yaml"}


def _decision_files() -> dict[str, list[str]]:
    files: dict[str, list[str]] = defaultdict(list)
    for path in sorted(DECISIONS.glob("D-*.md")):
        match = NUMBER.match(path.name)
        assert match, f"{path.name} doesn't start with D-NNN"
        files[match.group(1)].append(path.name)
    return files


def _texts() -> list[Path]:
    paths = [ROOT / name for name in TOP_FILES if (ROOT / name).exists()]
    for folder in SEARCHED:
        paths += [p for p in sorted((ROOT / folder).rglob("*")) if p.suffix in TEXT]
    return [p for p in paths if p.is_file()]


def test_no_two_decisions_share_a_number() -> None:
    clashes = {n: names for n, names in _decision_files().items() if len(names) > 1}
    assert not clashes, (
        f"Decision numbers used twice: {clashes}. The one merged second takes the next free "
        "number (docs/decisions/README.md)."
    )


def test_every_cited_decision_exists() -> None:
    known = _decision_files()
    missing = []
    for path in _texts():
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for number in NUMBER.findall(line):
                if number not in known:
                    missing.append(f"{path.relative_to(ROOT)}:{line_no} cites D-{number}")
    assert not missing, "Cited decisions with no file in docs/decisions:\n" + "\n".join(missing)
