"""In-game feedback: the player's note becomes a GitHub issue (D-188)."""

import json
import os
import re
import urllib.error
import urllib.request
from collections.abc import Callable

FeedbackSender = Callable[[str, str, list[str]], int]
"""Files an issue from ``(title, body, labels)`` and returns its number."""
NOTE_LIMIT = 4000
KINDS = {"bug": ("Bug", "bug"), "idea": ("Idea", "enhancement")}
"""Form value → (word in the issue, GitHub label)."""
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
TITLE_LIMIT = 70
BACK = re.compile(r"/(?!/)[A-Za-z0-9/_.-]*")


class FeedbackError(RuntimeError):
    """The issue could not be filed."""


def sender_from_env() -> FeedbackSender | None:
    """The GitHub sender when ``AIGM_GITHUB_TOKEN`` and ``AIGM_FEEDBACK_REPO`` are set."""
    token = os.environ.get("AIGM_GITHUB_TOKEN", "").strip()
    repo = os.environ.get("AIGM_FEEDBACK_REPO", "").strip()
    if not token or not repo:
        return None
    if REPO.fullmatch(repo) is None:
        raise RuntimeError("Set AIGM_FEEDBACK_REPO as owner/name, for example me/ai-gm.")
    return github_sender(repo, token)


def github_sender(repo: str, token: str) -> FeedbackSender:
    url = f"https://api.github.com/repos/{repo}/issues"

    def send(title: str, body: str, labels: list[str]) -> int:
        request = urllib.request.Request(
            url,
            data=json.dumps({"title": title, "body": body, "labels": labels}).encode(),
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "User-Agent": "aigm-feedback",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                return int(json.load(response)["number"])
        except (OSError, ValueError, KeyError, TypeError) as exc:  # URLError is an OSError
            raise FeedbackError(str(exc)) from exc

    return send


def issue_parts(
    kind: str, note: str, context: list[tuple[str, str]]
) -> tuple[str, str, list[str]]:
    """Title, body and labels for one report. ``context`` is ``(label, value)`` rows."""
    word, label = KINDS[kind]
    first = " ".join(note.split())
    if len(first) > TITLE_LIMIT:
        first = first[: TITLE_LIMIT - 1].rstrip() + "…"
    rows = [f"- **{name}:** {' '.join(value.split())}" for name, value in context if value]
    body = f"**{word}** reported from the game.\n\n{note.strip()}\n"
    if rows:
        body += "\n**Game state when sent**\n\n" + "\n".join(rows) + "\n"
    return f"In-game: {first}", body, [label]


def safe_back(back: str) -> str:
    """A same-site path to return to; anything else goes to the campaign list."""
    return back if BACK.fullmatch(back) else "/"
