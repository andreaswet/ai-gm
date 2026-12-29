"""The check that a pull request says how it was reviewed, or why it needs no review (D-435)."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HEAD = "a3b424a0c39de40bf46706ca83720a1bd88e094e"


def _check(body: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_review.py")],
        env={**os.environ, "PR_BODY": body},
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize(
    "line",
    [
        f"Reviewer: PASS at {HEAD}",
        f"- Reviewer: PASS at {HEAD[:12]}",
        f"**Reviewer:** PASS at `{HEAD}`",
        f"Reviewer: checked twice at {HEAD}, left: the pier floats at low tide",
        "Reviewer: not needed: a small fix Andreas asked for",
    ],
)
def test_a_filled_in_line_goes_through(line: str) -> None:
    result = _check(f"Closes #1\r\n\r\n{line}\r\n\r\n## Notes")
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    ("body", "why"),
    [
        ("", "has 0"),
        (f"<!-- Reviewer: PASS at {HEAD} -->", "has 0"),
        (f"Reviewer: PASS at {HEAD}\nReviewer: FIX FIRST at {HEAD}", "has 2"),
        ("Reviewer:\n\nPASS", "must say"),
        (f"Reviewer: FIX FIRST at {HEAD}", "must say"),
        (f"Reviewer: PASS at {HEAD} but FIX FIRST", "must say"),
        (f"Reviewer: not yet, will PASS at {HEAD}", "must say"),
        ("Reviewer: PASS", "must say"),
        (f"Reviewer: PASS at {HEAD[:7]}", "must say"),
        (f"Reviewer: checked twice at {HEAD}", "must say"),
        (f"Reviewer: checked twice at {HEAD}, left:", "must say"),
        ("Reviewer: not needed", "must say"),
        ("Reviewer: not needed:", "must say"),
        ("Reviewer: not needed: <why>", "must say"),
        (f"Reviewer: checked twice at {HEAD}, left: <what>", "must say"),
    ],
)
def test_anything_else_is_stopped(body: str, why: str) -> None:
    result = _check(body)
    assert result.returncode != 0
    assert why in result.stderr


def test_the_template_alone_is_stopped() -> None:
    template = (ROOT / ".github" / "pull_request_template.md").read_text(encoding="utf-8")
    assert "must say" in _check(template).stderr
