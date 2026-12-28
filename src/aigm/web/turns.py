"""Playing a turn for a web request: the same checks and words for the pages and the data
interface (D-408). A refusal is an ``HTTPException`` whose detail is a line for the player."""

import logging
from collections.abc import Collection, Iterator, Sequence
from contextlib import contextmanager

from fastapi import HTTPException

from aigm.session import (
    WAITING_MESSAGE,
    CampaignEndedError,
    CampaignSession,
    IntentError,
    RollView,
    TurnChangedError,
    TurnView,
    TurnWaitingError,
    WaitingView,
)

LOG = logging.getLogger(__name__)
BAD_PICK_MESSAGE = "Pick one of the options, or write the short answer asked for, then try again."
Result = TurnView | WaitingView


def lead_orders(session: CampaignSession, orders: Sequence[tuple[str, str]]) -> tuple[str, str]:
    """The Orders drawer: one order per hero, sent as one turn (#181). Returns the turn's
    text and the first hero with an order, who leads: the story labels the turn with them."""
    names = {pc: name for pc, name, _ in session.summary().party}
    given = [(pc, " ".join(text.split())) for pc, text in orders if pc in names and text.strip()]
    if session.in_fight():  # in a fight each hero acts at their card
        raise HTTPException(409, "Orders are for turns outside a fight.")
    if not given:
        raise HTTPException(400, "Write an order for at least one hero.")
    return "\n".join(f"{names[pc]}: {text}" for pc, text in given), given[0][0]


def write_turn(
    session: CampaignSession,
    action: str,
    actor: str,
    heroes: Collection[str] | None = None,
    throwing: bool = False,
) -> Result:
    """A turn from the player's own words. ``heroes`` are the ones they may act for;
    ``None`` for all. With ``throwing`` it stops for each throw of a hero's (D-412)."""
    text = action.strip()
    if not 1 <= len(text) <= 8000:
        raise HTTPException(400, "Enter an action of up to 8,000 characters.")
    with _refusals(session):
        return session.start_turn(text, _hero(session, actor), heroes, throwing=throwing)


def press_button(
    session: CampaignSession,
    button: str,
    option: str,
    actor: str,
    heroes: Collection[str] | None = None,
    throwing: bool = False,
) -> Result:
    """A turn from a button; it goes straight to the ruleset (D-035)."""
    with _refusals(session):
        try:
            return session.press_turn(
                button, option or None, _hero(session, actor), heroes, throwing=throwing
            )
        except IntentError as exc:
            raise HTTPException(400, str(exc)) from exc


def settle_roll(session: CampaignSession, choice: str, option: str, text: str) -> Result | None:
    """Go on from a waiting roll with a choice, or with none to take the roll (D-038).
    ``None`` when nothing waits, as after a second press."""
    with _refusals(session):
        try:
            return session.choose(choice or None, option or None, text)
        except LookupError:
            return None
        except IntentError as exc:
            raise HTTPException(400, BAD_PICK_MESSAGE) from exc


def throw_dice(session: CampaignSession, throw_id: str) -> tuple[Result, RollView]:
    """Throw the dice a turn waits for (D-412), and what they showed."""
    with _refusals(session):
        try:
            return session.throw(throw_id)
        except LookupError as exc:
            lost = session.dropped()
            line = lost.line if lost else "Those dice are already thrown."
            raise HTTPException(409, line) from exc


def undo_turn(session: CampaignSession, turn: int, waiting: bool = False) -> None:
    """Take back the latest turn (D-085), or drop the ``waiting`` one (D-412). ``turn`` names
    it, so a second press of the same button can't undo the turn before it."""
    if waiting:
        try:
            return session.drop_waiting(turn)
        except LookupError as exc:
            raise HTTPException(409, "That turn is no longer waiting.") from exc
    try:
        session.undo_turn(turn)
    except TurnWaitingError as exc:
        raise HTTPException(409, WAITING_MESSAGE) from exc
    except LookupError as exc:
        raise HTTPException(409, "That turn is already undone.") from exc


@contextmanager
def _refusals(session: CampaignSession) -> Iterator[None]:
    try:
        yield
    except HTTPException:
        raise
    except TurnWaitingError as exc:
        raise HTTPException(409, WAITING_MESSAGE) from exc
    except (CampaignEndedError, TurnChangedError) as exc:
        raise HTTPException(409, str(exc)) from exc
    except Exception as exc:
        # Provider SDK failures can also cross this request boundary.
        LOG.warning("Turn failed for campaign %s: %s", session.path.stem, exc)
        raise HTTPException(503, "The turn could not be completed. Try again.") from exc


def _hero(session: CampaignSession, actor: str) -> str | None:
    return actor if actor in {pc for pc, _, _ in session.summary().party} else None
