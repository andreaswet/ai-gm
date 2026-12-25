"""What the pirate rules offer the pirate world beyond the engine's own interfaces (D-383).

The world's steps ask for them as the engine does: with ``isinstance``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from aigm.dice import Dice
from aigm.ruleset import JSON, Passage, StateDelta

if TYPE_CHECKING:
    from aigm.core.terrain import Terrain
    from aigm.rulesets.d20_dr.decks import Lashed


@runtime_checkable
class Keepsakes(Protocol):
    """Optional: beaten foes who now and then carry one personal thing the GM names (D-291)."""

    def keepsakes(self, state: JSON) -> tuple[str, ...]:
        """The beaten in the scene whose personal thing has no name yet."""
        ...

    def name_keepsake(self, holder: object, item: object, state: JSON) -> list[StateDelta]:
        """Lay the thing the GM named on ``holder``. Raises :class:`IntentError` with the
        reason when it isn't an ordinary thing, or not theirs to have."""
        ...


@runtime_checkable
class Reckoned(Protocol):
    """Optional: what others at sea see of the party, for how captains weigh it (D-369)."""

    def reckoned(self, state: JSON) -> tuple[int, float, int]:
        """The size of the party's ship (0 for none, to 3 for a great one), how well it is
        manned from 0 to 1, and the party's name at sea from 0 to 100."""
        ...


@dataclass(frozen=True)
class Coming:
    """Somebody with a ship of their own who meets the party at sea (D-374)."""

    text: str
    """Who and why, for the GM."""
    size: int
    """The size of their ship, 1 to 3, as :meth:`Reckoned.reckoned` counts it."""
    manned: float
    """How well it is manned, from 0 to 1."""
    fights: bool
    """Whether they hunt the party, or only come up with it to talk."""
    ship: str | None = None
    """The place ID of the ship they had when last met, or ``None``."""


@dataclass(frozen=True)
class Vessel:
    """What has become of a ship met at sea, once the party is done with it (D-374)."""

    manned: float
    """How well it is manned, from 0 to 1."""
    beaten: bool = False
    """Whether its crew has given up."""
    lost: str = ""
    """``sunk``, ``taken`` (by the party) or empty."""


@runtime_checkable
class CaptainShips(Protocol):
    """Optional: captains of the campaign can be met at sea in ships of their own (D-374). For
    rules that are also :class:`aigm.ruleset.Sails`."""

    def sail_to(self, state: JSON, course: JSON, chart: Terrain, seed: int, until: int | None,
                coming: Coming) -> Passage:  # fmt: skip
        """:meth:`aigm.ruleset.Sails.sail`, on which ``coming`` is what the party meets on the
        first day that has room for it. The resolution's ``came`` is then their ship's place ID."""
        ...

    def vessel(self, state: JSON, ship: str) -> Vessel | None:
        """That ship now, or ``None`` when there is no such ship."""
        ...


@dataclass(frozen=True)
class Payday:
    """What a captain shared out in port (D-382)."""

    earned: int
    """What the ship had earned, in silver."""
    share: int
    """Each hero's part, already in their purse."""
    captain: int
    """The captain's part, for the world to keep."""
    deltas: list[StateDelta]


@runtime_checkable
class Berths(Protocol):
    """Optional: the heroes can be hands on a captain's ship (D-382). For rules that are also
    :class:`CaptainShips`."""

    def sign_on(self, state: JSON, captain: str, size: int, manned: float, ship: str | None,
                dice: Dice) -> tuple[str, list[StateDelta]]:  # fmt: skip
        """The captain's ship, moored where the party is, with the party as hands: the one last
        seen, or a new one of ``size``. Raises :class:`IntentError` when no ship can lie here."""
        ...

    def pay_off(self, state: JSON, ship: str) -> Payday | None:
        """What the captain does with the ship and her takings in port, or ``None`` when there
        is nothing to do or she is at sea."""
        ...

    def sign_off(self, state: JSON, ship: str) -> list[StateDelta]:
        """The party are no hands on it any more, and it goes its own way."""
        ...


@runtime_checkable
class Pursuers(Protocol):
    """Optional: ships that won't let the party's sail on (D-298)."""

    def pursuers(self, state: JSON) -> tuple[str, ...]:
        """The place IDs of those alongside, outside a fight."""
        ...

    def let_go(self, ship: str, state: JSON) -> list[StateDelta]:
        """One of them gives up on the party."""
        ...


@runtime_checkable
class Boardings(Protocol):
    """Two ships lashed together, so that a fight that begins now goes on across both their
    decks (D-261)."""

    def lashed_ships(self, state: JSON, actor: str) -> Lashed | None:
        """The two ships when ``actor`` is aboard one of them, else ``None``."""
        ...
