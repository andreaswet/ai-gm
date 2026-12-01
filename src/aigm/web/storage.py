"""Local filesystem capacity and file sizes for the web app."""

from __future__ import annotations

import logging
import tomllib
from dataclasses import dataclass
from pathlib import Path
from shutil import disk_usage
from stat import S_ISDIR, S_ISREG
from threading import Lock

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class StorageLimits:
    warn_percent: float = 80
    min_free_percent: float = 5

    @classmethod
    def load(cls, path: Path) -> StorageLimits:
        try:
            with path.open("rb") as config:
                options = tomllib.load(config).get("storage", {})
        except FileNotFoundError:
            return cls()
        if not isinstance(options, dict):
            raise ValueError("[storage] must be a table")
        defaults = cls()
        return cls(
            _read_percent(options, "storage_warn_percent", defaults.warn_percent),
            _read_percent(options, "storage_min_free_percent", defaults.min_free_percent),
        )


def _read_percent(options: dict[str, object], key: str, default: float) -> float:
    value = options.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 100:
        raise ValueError(f"[storage].{key} must be a number from 0 to 100")
    return value


@dataclass(frozen=True)
class StorageUsage:
    used_bytes: int
    free_bytes: int
    used_percent: float
    free_percent: float
    warning: bool


class StorageMonitor:
    def __init__(self, path: Path, limits: StorageLimits) -> None:
        self.path = path
        self.limits = limits
        self._warning = False
        self._lock = Lock()

    def read(self) -> StorageUsage | None:
        with self._lock:
            try:
                _, used, free = disk_usage(self.path)
            except OSError:
                return None

            # Use capacity available to the app, excluding filesystem reservations.
            capacity = used + free
            if capacity <= 0:
                return None
            used_percent = 100 * used / capacity
            warning = used_percent > self.limits.warn_percent
            if warning and not self._warning:
                LOG.warning(
                    "Storage is %.1f%% used on %s (warning threshold %g%%)",
                    used_percent,
                    self.path,
                    self.limits.warn_percent,
                )
            self._warning = warning
            return StorageUsage(used, free, used_percent, 100 * free / capacity, warning)


def storage_entries(path: Path) -> tuple[dict[Path, int], dict[str, int | None]]:
    """Return top-level file sizes and folder totals, skipping lost+found and dot folders."""
    files: dict[Path, int] = {}
    folders: dict[str, int | None] = {}
    try:
        entries = sorted(path.iterdir())
    except OSError:
        return files, folders
    for entry in entries:
        try:
            info = entry.lstat()
        except FileNotFoundError:
            continue
        if S_ISREG(info.st_mode):
            files[entry] = info.st_size
        elif (
            S_ISDIR(info.st_mode) and entry.name != "lost+found" and not entry.name.startswith(".")
        ):
            folders[entry.name] = _folder_size(entry)
    return files, folders


def _walk_error(error: OSError) -> None:
    if not isinstance(error, FileNotFoundError):
        raise error


def _folder_size(folder: Path) -> int | None:
    total = 0
    try:
        for root, _, names in folder.walk(on_error=_walk_error):
            for name in names:
                try:
                    info = (root / name).lstat()
                except FileNotFoundError:
                    continue
                if S_ISREG(info.st_mode):
                    total += info.st_size
    except OSError:
        return None
    return total
