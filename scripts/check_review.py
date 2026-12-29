"""Fail unless the pull request text says how it was reviewed, or why it needs no review (D-435)."""

import os
import re
import sys

LINE = re.compile(r"^[-* ]*Reviewer:[* ]*(.*?)\s*$", re.MULTILINE)
COMMIT = r"`?[0-9a-f]{12,40}`?"
ANSWER = re.compile(
    rf"PASS at {COMMIT}|checked twice at {COMMIT}, left: [^<\s].*|not needed: [^<\s].*"
)


def problem(body: str) -> str | None:
    """What stops this pull request, or None when its `Reviewer:` line is filled in."""
    visible = re.sub(r"<!--.*?-->", "", body.replace("\r\n", "\n"), flags=re.DOTALL)
    lines = LINE.findall(visible)
    if len(lines) != 1:
        return f"The text needs one 'Reviewer:' line, and has {len(lines)}."
    if not ANSWER.fullmatch(lines[0]):
        return (
            "The 'Reviewer:' line must say 'PASS at <commit>', "
            "'checked twice at <commit>, left: <what>' or 'not needed: <why>'."
        )
    return None


if __name__ == "__main__":
    found = problem(os.environ["PR_BODY"])
    if found:
        sys.exit(f"{found} See 'The reviewer' in docs/workflow.md.")
    print("The review line is filled in.")
