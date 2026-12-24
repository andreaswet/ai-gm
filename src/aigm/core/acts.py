"""What happened in a fight on a board, in order, for a view that acts it out (D-236, D-254).

A ruleset looks at the fight before and after each thing that happens and says who attacked
whom; the rest (who walked where, fell, left) is read from the difference between two looks.
The list is saved with the turn, so it is the same whenever it is read, and a replay from the
same seed makes it again. Each act is plain JSON, squares by name:

- ``move``: ``who`` walked along ``path``, start and end included.
- ``climb``: ``who`` went up or down ``path``, two squares, ``by`` a ladder or stairs if any.
- ``attack``: ``who`` attacked ``target`` in a way (``how``) the ruleset names, with ``hit``
  and ``damage``.
- ``hurt``: ``who`` took ``damage`` from anything else, such as a spell or a fall.
- ``fall``: ``who`` lies down now, ``how``: ``prone``, ``down`` (out of the fight) or ``dead``.
- ``rise``: ``who`` is on their feet again.
- ``join`` and ``leave``: ``who`` came into the fight ``at`` a square, or is gone from it.
- a lasting change to the board by its own word (:data:`aigm.core.board.CHANGES`), such as
  ``opened`` or ``broken``, ``at`` a square or a line between two.
"""

from __future__ import annotations

from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass, field

from aigm.core.board import Board, Square, Ways, path, square_name

JSON = dict[str, object]

BEFORE, OWN, UPKEEP, AFTER = "acts_before", "acts", "acts_upkeep", "acts_after"
"""Where a resolution's details keep them: the foes who went first, the actor's own action,
what every turn brings (a poison, a death roll), and the rest of the round."""

HURT = "hurt"
"""Whom an action cost HP, in its details, for rules that keep it."""

PRONE, DOWN, DEAD = "prone", "down", "dead"


@dataclass(frozen=True)
class Look:
    """A fight on a board at one moment. Whoever the party hasn't noticed is left out."""

    board: Board
    at: Mapping[str, Square]
    """Where everyone is, those lying on the ground too."""
    party: Collection[str]
    bars: Collection[str]
    """Those the other side can't walk past."""
    hp: Mapping[str, int] = field(default_factory=dict)
    lying: Mapping[str, str] = field(default_factory=dict)
    """How each who lies on the ground does: prone, down or dead."""


class Watch:
    """Writes down what happens in a fight. Without a board (``None``) it writes nothing."""

    def __init__(self, ways: Ways, look: Look | None) -> None:
        self.acts: list[JSON] = []
        self._ways, self._last = ways, look
        self._struck: dict[str, int] = {}

    def attack(self, who: str, target: str, hit: bool, damage: int, how: str = "strike") -> None:
        """An attack made since the last look, before what it brought about is looked at."""
        if self._last is None:
            return
        damage = damage if hit else 0
        self.acts.append(
            {"do": "attack", "who": who, "target": target, "how": how, "hit": hit, "damage": damage}
        )
        self._struck[target] = self._struck.get(target, 0) + damage

    def see(self, now: Look | None) -> None:
        """Write down everything that changed since the last look."""
        was = self._last
        if was is None or now is None:
            return
        for change in now.board.changes:
            if change not in was.board.changes:
                self.acts.append({"do": change.what, "at": change.at})
        for who, square in now.at.items():
            if who not in was.at:
                self.acts.append({"do": "join", "who": who, "at": square_name(square)})
            elif was.at[who] != square:
                self.acts.extend(self._walk(was, who, square))
        for who, left in now.hp.items():
            lost = was.hp.get(who, left) - left - self._struck.get(who, 0)
            if lost > 0:
                self.acts.append({"do": "hurt", "who": who, "damage": lost})
        for who in now.at:
            how = now.lying.get(who)
            if how and how != was.lying.get(who):
                self.acts.append({"do": "fall", "who": who, "how": how})
            elif not how and who in was.lying:
                self.acts.append({"do": "rise", "who": who})
        self.acts.extend({"do": "leave", "who": who} for who in was.at if who not in now.at)
        # A blow told already whose harm hasn't landed yet waits for it.
        self._struck = {e: n for e, n in self._struck.items() if now.hp.get(e) == was.hp.get(e)}
        self._last = now

    def only_moved(self, now: Look | None, who: str) -> bool:
        """Whether nothing but ``who`` walking has changed since the last look."""
        was = self._last
        if was is None or now is None:
            return True
        others = {e for e in {*was.at, *now.at} if was.at.get(e) != now.at.get(e)} - {who}
        return not others and dict(was.lying) == dict(now.lying)

    def _walk(self, was: Look, who: str, end: Square) -> Iterator[JSON]:
        start, side = was.at[who], who in was.party
        barred = {was.at[e] for e in was.bars if e in was.at and (e in was.party) != side}
        # Someone thrown over what bars the way has no path: straight there.
        way = path(was.board, start, {end}, barred, self._ways) or [end]
        walked = [start]
        for a, b in zip([start, *way], way, strict=False):
            link = next((k.name for k in was.board.links if {k.a, k.b} == {a, b}), None)
            if link is None and abs(was.board.level(a) - was.board.level(b)) <= 1:
                walked.append(b)
                continue
            if len(walked) > 1:
                yield {"do": "move", "who": who, "path": [square_name(sq) for sq in walked]}
            by = {"by": link} if link else {}
            yield {"do": "climb", "who": who, "path": [square_name(a), square_name(b)], **by}
            walked = [b]
        if len(walked) > 1:
            yield {"do": "move", "who": who, "path": [square_name(sq) for sq in walked]}


def acts_in(details: Mapping[str, object]) -> list[JSON]:
    """Everything a saved turn's details say happened, in order."""
    others = details.get("also")
    rows = [details.get(BEFORE), details.get(OWN)]
    rows += [row.get(OWN) for row in others or () if isinstance(row, dict)]  # type: ignore[attr-defined]
    rows += [details.get(UPKEEP), details.get(AFTER)]
    return [act for row in rows if isinstance(row, list) for act in row]
