"""Telling every open screen that its campaign changed (D-411)."""

import asyncio
import re
from collections import Counter
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import contextmanager

from starlette.concurrency import run_in_threadpool

LOOK = 0.25
"""Seconds between looks for a change. A look only compares two numbers in memory."""
BEAT = 15.0
"""Seconds of quiet before a line that keeps the connection open."""
_CAMPAIGN = re.compile(r"(?:/api/v1)?/campaigns/([^/]+)/.+")
_TURN = re.compile(r"(?:/api/v1)?/campaigns/([^/]+)/(?:turn|press|throw|choose)")


class Live:
    """How many times each campaign has changed since the server started. One process serves
    every screen, so this is all they need to share."""

    def __init__(self) -> None:
        self._changes: Counter[str] = Counter()
        self._telling: Counter[str] = Counter()

    def changed(self, campaign: str) -> None:
        self._changes[campaign] += 1

    def after(self, method: str, path: str) -> None:
        """Count a finished request, from the pages or the interface, that may have changed
        a campaign. One change too many only makes the screens look again."""
        if method not in ("GET", "HEAD") and (found := _CAMPAIGN.fullmatch(path)):
            self.changed(found[1])

    @contextmanager
    def telling(self, method: str, path: str) -> Iterator[None]:
        """While a request plays a turn, which can take a minute, the other screens know."""
        found = _TURN.fullmatch(path) if method == "POST" else None
        if found is None:
            yield
            return
        self._telling[found[1]] += 1
        try:
            yield
        finally:
            self._telling[found[1]] -= 1

    async def events(self, campaign: str, may_watch: Callable[[], bool]) -> AsyncIterator[str]:
        """Server-sent events: ``changed`` at once, so that a screen that was away catches up,
        then after every change. It says nothing of what changed: the screen asks for the
        state, which holds only what its player may see. ``telling`` is 1 while a turn is being
        played and 0 after. It ends when they may not watch."""
        told, quiet, telling = None, 0.0, False
        while True:
            if (self._telling[campaign] > 0) != telling:
                telling = not telling
                yield f"event: telling\ndata: {int(telling)}\n\n"
            now = self._changes[campaign]
            if now != told or quiet >= BEAT:
                if not await run_in_threadpool(may_watch):
                    return
                yield f"event: changed\ndata: {now}\n\n" if now != told else ": quiet\n\n"
                told, quiet = now, 0.0
            await asyncio.sleep(LOOK)
            quiet += LOOK
