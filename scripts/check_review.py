"""Fail unless the pull request text has the reviewer's PASS for its latest commit (D-401)."""

import os
import re
import sys

VERDICT = re.compile(r"^[-* ]*Reviewer:[* ]*(.*?)\s*$", re.MULTILINE)
PASS = re.compile(r"PASS at `?([0-9a-f]{12,40})`?$")


def problem(body: str, head: str) -> str | None:
    """What stops this pull request, or None when the reviewer passed `head`."""
    visible = re.sub(r"<!--.*?-->", "", body.replace("\r\n", "\n"), flags=re.DOTALL)
    verdicts = VERDICT.findall(visible)
    if len(verdicts) != 1:
        return f"The text needs one 'Reviewer:' line, and has {len(verdicts)}."
    passed = PASS.match(verdicts[0])
    if not passed:
        return f"The 'Reviewer:' line doesn't say just 'PASS at {head}'."
    if not head.startswith(passed[1]):
        return f"The reviewer passed {passed[1][:12]}, but the latest commit is {head[:12]}."
    return None


if __name__ == "__main__":
    found = problem(os.environ["PR_BODY"], os.environ["HEAD_SHA"])
    if found:
        sys.exit(f"{found} See 'The reviewer' in docs/workflow.md.")
    print("The reviewer passed the latest commit.")
