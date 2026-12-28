"""The players the owner has invited, and the heroes each controls (D-410).

They are in ``players.json`` in the data directory. A player signs in with a key, which is
long and random, so the file keeps only its hash. While the file can't be read nobody but
the owner is signed in, and nothing is written over it.
"""

import json
import logging
import os
import secrets
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from threading import Lock

LOG = logging.getLogger(__name__)


class PlayersFileError(RuntimeError):
    """``players.json`` is damaged or can't be opened."""


@dataclass
class Player:
    id: str
    name: str
    key_hash: str
    seats: dict[str, list[str]] = field(default_factory=dict)
    """The heroes they control, by campaign. With an empty list they only watch."""


class Players:
    def __init__(self, data_dir: Path) -> None:
        self._path = data_dir / "players.json"
        self._lock = Lock()

    def all(self) -> list[Player]:
        """Every player; raises :class:`PlayersFileError` when the file can't be read."""
        with self._lock:
            return list(self._read().values())

    def by_id(self, pid: str) -> Player | None:
        return next((p for p in self._readable() if p.id == pid), None)

    def by_key(self, key: str) -> Player | None:
        hashed = _hash(key)
        return next(
            (p for p in self._readable() if secrets.compare_digest(p.key_hash, hashed)), None
        )

    def add(self, name: str) -> tuple[Player, str]:
        """A new player and their key, which can't be read again."""
        key = secrets.token_urlsafe(24)
        with self._change() as players:
            player = Player(secrets.token_hex(8), name, _hash(key))
            players[player.id] = player
        return player, key

    def new_key(self, pid: str) -> str:
        """Replace a player's key. Every device signed in with the old one is signed out."""
        key = secrets.token_urlsafe(24)
        with self._change() as players:
            players[pid].key_hash = _hash(key)
        return key

    def remove(self, pid: str) -> None:
        with self._change() as players:
            del players[pid]

    def seat(self, pid: str, campaign: str, heroes: Sequence[str] | None) -> None:
        """Give the player these heroes in a campaign, taking them from whoever had them;
        ``None`` takes the player out of it."""
        with self._change() as players:
            players[pid].seats.pop(campaign, None)
            if heroes is None:
                return
            for other in players.values():
                if campaign in other.seats:
                    left = [pc for pc in other.seats[campaign] if pc not in heroes]
                    other.seats[campaign] = left
            players[pid].seats[campaign] = list(dict.fromkeys(heroes))

    def forget_campaign(self, campaign: str) -> None:
        """Free its seats, so that a later campaign of the same name starts without any."""
        if not any(campaign in player.seats for player in self.all()):
            return
        with self._change() as players:
            for player in players.values():
                player.seats.pop(campaign, None)

    def _readable(self) -> list[Player]:
        try:
            return self.all()
        except PlayersFileError:
            LOG.exception("Nobody but the owner can sign in")
            return []

    @contextmanager
    def _change(self) -> Iterator[dict[str, Player]]:
        with self._lock:
            players = self._read()
            yield players
            partial = self._path.with_suffix(".partial")
            partial.write_text(_dump(players), encoding="utf-8")
            os.replace(partial, self._path)

    def _read(self) -> dict[str, Player]:
        try:
            rows = json.loads(self._path.read_text(encoding="utf-8"))
            return {
                pid: Player(
                    pid,
                    str(row["name"]),
                    str(row["key_hash"]),
                    {str(c): [str(pc) for pc in pcs] for c, pcs in row["seats"].items()},
                )
                for pid, row in rows.items()
            }
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            raise PlayersFileError("players.json can't be read") from exc


def _dump(players: Mapping[str, Player]) -> str:
    rows = {
        p.id: {"name": p.name, "key_hash": p.key_hash, "seats": p.seats} for p in players.values()
    }
    return json.dumps(rows, ensure_ascii=False, indent=1)


def _hash(key: str) -> str:
    return sha256(key.encode(errors="replace")).hexdigest()
