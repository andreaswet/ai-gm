"""Developer notes from inside the game: a note and a picture of the page go to a private
GitHub repository, where a Claude session picks them up (D-188). Off unless configured."""

import base64
import json
import logging
import os
import re
import secrets
import urllib.error
import urllib.request
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime

NoteStore = Callable[[str, dict[str, object], bytes | None], None]
"""Saves ``(note id, note record, JPEG picture or None)``."""
NOTE_LIMIT = 1900
PICTURE_LIMIT = 5_000_000
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
RECENT_ERRORS = 20


class NoteError(RuntimeError):
    """The note could not be saved."""


def store_from_env() -> NoteStore | None:
    """The GitHub store when ``AIGM_DEVNOTES_TOKEN`` and ``AIGM_DEVNOTES_REPO`` are both set."""
    token = os.environ.get("AIGM_DEVNOTES_TOKEN", "").strip()
    repo = os.environ.get("AIGM_DEVNOTES_REPO", "").strip()
    if not token or not repo:
        return None
    if REPO.fullmatch(repo) is None:
        raise RuntimeError("Set AIGM_DEVNOTES_REPO as owner/name, for example me/ai-gm-devnotes.")
    return github_store(repo, token)


def github_store(repo: str, token: str) -> NoteStore:
    """Commits ``notes/<id>.jpg`` (if any) and then ``notes/<id>.json`` to ``repo``."""

    def put(path: str, content: bytes, message: str) -> None:
        request = urllib.request.Request(
            f"https://api.github.com/repos/{repo}/contents/{path}",
            data=json.dumps(
                {"message": message, "content": base64.b64encode(content).decode()}
            ).encode(),
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "User-Agent": "aigm-devnotes",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            method="PUT",
        )
        try:
            with urllib.request.urlopen(request, timeout=30):
                pass
        except OSError as exc:  # HTTPError and URLError are OSErrors
            raise NoteError(str(exc)) from exc

    def save(note_id: str, record: dict[str, object], picture: bytes | None) -> None:
        if picture is not None:
            put(f"notes/{note_id}.jpg", picture, f"Picture for note {note_id}")
        body = json.dumps(record, indent=2, ensure_ascii=False).encode() + b"\n"
        put(f"notes/{note_id}.json", body, f"Note {note_id}")

    return save


def new_note_id(now: datetime | None = None) -> str:
    """A sortable, unique file name: UTC time plus four random hex digits."""
    stamp = (now or datetime.now(UTC)).strftime("%Y-%m-%dT%H-%M-%SZ")
    return f"{stamp}-{secrets.token_hex(2)}"


class RecentErrors(logging.Handler):
    """Keeps the last few warnings and errors the server logged, for the next note."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.lines: deque[str] = deque(maxlen=RECENT_ERRORS)

    def emit(self, record: logging.LogRecord) -> None:
        stamp = datetime.fromtimestamp(record.created, UTC).strftime("%H:%M:%S")
        line = f"{stamp} {record.levelname} {record.name}: {record.getMessage()}"
        if record.exc_info and record.exc_info[1] is not None:
            line += f" ({type(record.exc_info[1]).__name__}: {record.exc_info[1]})"
        self.lines.append(line[:500])


RECENT = RecentErrors()


def watch_errors() -> None:
    """Start keeping recent server errors (once per process)."""
    # uvicorn's loggers don't pass records to the root, and its own log has the tracebacks
    # of requests that failed.
    for logger in (logging.getLogger(), logging.getLogger("uvicorn")):
        if RECENT not in logger.handlers:
            logger.addHandler(RECENT)


def browser_errors(raw: str) -> list[str]:
    """The page's own recent script errors, sent as a JSON list of strings."""
    try:
        items = json.loads(raw or "[]")
    except ValueError:
        return []
    if not isinstance(items, list):
        return []
    return [str(item)[:500] for item in items if isinstance(item, str)][-RECENT_ERRORS:]
