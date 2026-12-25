"""The library of ready-made looks for player characters (D-358, #1149).

A look is ``<data dir>/looks/<look id>/``: ``look.json`` and one ``portrait`` picture. It
belongs to no campaign, so it stays when a hero dies or a campaign is deleted. A character
only holds its ID, under :data:`~aigm.core.state.LOOK_ID`."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from aigm.session.portraits import PORTRAIT_LIMIT, PortraitError, picture_suffix, picture_type

LOOK = "library_look"
"""The creator page's ID, and where the pick is kept with the unfinished character."""
GROUP_LIMIT, WORDS_LIMIT = 24, 160
_ID = re.compile(r"[0-9a-f]{12}")


@dataclass(frozen=True)
class Look:
    id: str
    ruleset: str
    """The game it fits."""
    words: str
    """What is seen, for the GM and for screen readers; never a name."""
    group: str
    """What the picker filters by."""
    added: int


def _root(data_dir: Path) -> Path:
    return data_dir / "looks"


def _portrait(folder: Path) -> Path | None:
    files = (p for p in sorted(folder.glob("portrait.*")) if picture_type(p.suffix))
    return next((p for p in files if p.is_file() and not p.is_symlink()), None)


def _read(folder: Path) -> Look | None:
    """The look in ``folder``, or ``None`` when it can't be shown."""
    if _ID.fullmatch(folder.name) is None or folder.is_symlink() or _portrait(folder) is None:
        return None
    try:
        row = json.loads((folder / "look.json").read_text(encoding="utf-8"))
        return Look(
            folder.name, str(row["ruleset"]), str(row["words"]), str(row["group"]), row["added"]
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None


def list_looks(data_dir: Path, ruleset: str | None = None) -> tuple[Look, ...]:
    """The library's looks, for one game or all of them, group by group and oldest first."""
    try:
        found = [look for folder in _root(data_dir).iterdir() if (look := _read(folder))]
    except OSError:
        return ()
    kept = [look for look in found if ruleset in (None, look.ruleset)]
    return tuple(sorted(kept, key=lambda look: (look.group.lower(), look.added, look.id)))


def add_look(data_dir: Path, ruleset: str, words: str, group: str, picture: bytes) -> str:
    """Put a look in the library and return its ID. The same picture for the same game is the
    same look, with the newer words. Raises :class:`PortraitError` when it can't be used."""
    words, group = " ".join(words.split()), " ".join(group.split())
    if not words or len(words) > WORDS_LIMIT:
        raise PortraitError(f"Say what is seen in 1 to {WORDS_LIMIT} characters.")
    if len(group) > GROUP_LIMIT:
        raise PortraitError(f"Keep the group to {GROUP_LIMIT} characters.")
    if len(picture) > PORTRAIT_LIMIT:
        raise PortraitError("The picture must be 2 MB or smaller.")
    suffix = picture_suffix(picture)
    if suffix is None:
        raise PortraitError("Choose a PNG, JPEG or WebP picture.")
    look = hashlib.sha256(ruleset.encode() + b"\0" + picture).hexdigest()[:12]
    root = _root(data_dir)
    if root.is_symlink():
        raise OSError("The looks folder must not be a symbolic link.")
    root.mkdir(parents=True, exist_ok=True)
    row = {"ruleset": ruleset, "words": words, "group": group, "added": time.time_ns()}
    if (old := _read(root / look)) is not None:
        row["added"] = old.added
    made = Path(tempfile.mkdtemp(dir=root, prefix=".new-"))
    try:
        (made / f"portrait{suffix}").write_bytes(picture)
        (made / "look.json").write_text(json.dumps(row, ensure_ascii=False), encoding="utf-8")
        if (root / look).exists():
            shutil.rmtree(root / look)
        made.rename(root / look)
    except BaseException:
        shutil.rmtree(made, ignore_errors=True)
        raise
    return look


def remove_look(data_dir: Path, look: str) -> None:
    """Take a look out of the library. Heroes who had it show their initial again."""
    if _ID.fullmatch(look) and not (_root(data_dir) / look).is_symlink():
        shutil.rmtree(_root(data_dir) / look, ignore_errors=True)


def read_look_picture(data_dir: Path, look: str) -> tuple[bytes, str] | None:
    """The portrait's bytes and media type, or ``None`` when there is none."""
    folder = _root(data_dir) / look
    if _ID.fullmatch(look) is None or folder.is_symlink():
        return None
    path = _portrait(folder)
    if path is None:
        return None
    data = path.read_bytes()
    return (data, picture_type(path.suffix)) if picture_suffix(data) == path.suffix else None
