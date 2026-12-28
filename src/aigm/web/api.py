"""The data interface that the browser and desktop screens use (D-402, D-408).

JSON in and out. A refusal has a status code and ``{"detail": "a line for the player"}``.
Signing in sets the same cookie as the pages. A request that changes something must say it
is JSON: another website can't send that without the server's leave, so it needs no token.
"""

import os
import secrets
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel
from starlette.responses import JSONResponse

from aigm.session import CampaignSession, portrait_ids

from .auth import Auth
from .screen_data import JSON, campaign_state, turn_data, turn_notice
from .turns import lead_orders, press_button, settle_roll, undo_turn, write_turn

PREFIX = "/api"
VERSION = 1
PUBLIC_API = frozenset({"/api/version", "/api/v1/login"})
STORY_PAGE = 50


class Login(BaseModel):
    password: str


class Order(BaseModel):
    hero: str
    text: str


class Words(BaseModel):
    """A turn in the player's words: ``text`` for ``hero``, or one order per hero."""

    text: str = ""
    hero: str = ""
    orders: list[Order] = []


class Press(BaseModel):
    button: str
    option: str = ""
    hero: str = ""


class Settle(BaseModel):
    """No ``choice`` takes the waiting roll as it fell. ``hero`` is whose buttons to give
    in the answer."""

    choice: str = ""
    option: str = ""
    text: str = ""
    hero: str = ""


class Undo(BaseModel):
    turn: int
    hero: str = ""


def refuse(request: Request) -> Response | None:
    """The answer to an interface request that may not go on, else ``None``."""
    path = request.scope["path"]
    if path not in PUBLIC_API and not request.session.get("authenticated"):
        return JSONResponse({"detail": "Sign in first."}, status_code=401)
    kind = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if request.method not in ("GET", "HEAD") and kind != "application/json":
        return JSONResponse({"detail": "Send JSON."}, status_code=415)
    return None


async def unreadable(request: Request, exc: RequestValidationError) -> Response:
    """One line for the player, where FastAPI would list each wrong field."""
    if not request.scope["path"].startswith(PREFIX + "/"):
        return await request_validation_exception_handler(request, exc)
    line = "The app sent something the server could not read. Update the app or try again."
    return JSONResponse({"detail": line}, status_code=422)


def api_router(
    *,
    auth: Auth,
    data_dir: Path,
    saved_campaigns: Callable[[], list[tuple[str, str]]],
    campaign_path: Callable[[str], Path],
    open_campaign: Callable[[Path], AbstractContextManager[CampaignSession]],
    no_room: Callable[[], HTTPException | None],
) -> APIRouter:
    router = APIRouter(prefix=PREFIX)

    def state(request: Request, name: str, session: CampaignSession, hero: str = "") -> JSON:
        faces = portrait_ids(data_dir, name)

        def face(eid: str) -> str | None:
            if eid not in faces:
                return None
            return request.url_for("portrait", name=name, character=eid).path

        def art(board: str) -> str:
            return request.url_for("board_picture", name=name, board=board).path

        return {"campaign": name, "notice": None, **campaign_state(session, hero, face, art)}

    def play(
        request: Request, name: str, hero: str, run: Callable[[CampaignSession], object]
    ) -> JSON:
        """Play a turn and give the new state."""
        path = campaign_path(name)
        if (problem := no_room()) is not None:
            raise problem
        with open_campaign(path) as session:
            if session.creating() is not None:
                raise HTTPException(409, "Finish making the heroes first.")
            result = run(session)
            notice = turn_notice(session, result)
            return {**state(request, name, session, hero), "notice": notice}

    @router.get("/version")
    def version() -> JSON:
        """Read before signing in, so an old app can ask its player to update it."""
        return {"interface": VERSION, "server": os.environ.get("FLY_IMAGE_REF") or None}

    @router.post("/v1/login")
    def login(request: Request, body: Login) -> JSON:
        if not auth.check_password(body.password):
            raise HTTPException(401, "Incorrect password.")
        request.session.clear()
        # The token is for the pages, which the same cookie opens.
        request.session.update(authenticated=True, csrf=secrets.token_urlsafe(32))
        return {"signed_in": True}

    @router.post("/v1/logout")
    def logout(request: Request) -> JSON:
        request.session.clear()
        return {"signed_in": False}

    @router.get("/v1/campaigns")
    def campaigns() -> JSON:
        return {"campaigns": [{"id": name, "note": note} for name, note in saved_campaigns()]}

    @router.get("/v1/campaigns/{name}")
    def campaign(request: Request, name: str, hero: str = "") -> JSON:
        with open_campaign(campaign_path(name)) as session:
            return state(request, name, session, hero)

    @router.get("/v1/campaigns/{name}/story")
    def story(name: str, page: int = 1) -> JSON:
        """The whole story, newest turn first; page 1 is the newest."""
        with open_campaign(campaign_path(name)) as session:
            found = session.story(max(page, 1), STORY_PAGE)
            if found.page > found.pages:
                found = session.story(found.pages, STORY_PAGE)
            return {
                "page": found.page,
                "pages": found.pages,
                "total_turns": found.total_turns,
                "turns": [turn_data(turn) for turn in found.turns],
            }

    @router.post("/v1/campaigns/{name}/turn")
    def turn(request: Request, name: str, body: Words) -> JSON:
        def run(session: CampaignSession) -> object:
            text, hero = body.text, body.hero
            if body.orders:
                text, hero = lead_orders(session, [(o.hero, o.text) for o in body.orders])
            return write_turn(session, text, hero)

        return play(request, name, body.hero, run)

    @router.post("/v1/campaigns/{name}/press")
    def press(request: Request, name: str, body: Press) -> JSON:
        return play(
            request,
            name,
            body.hero,
            lambda session: press_button(session, body.button, body.option, body.hero),
        )

    @router.post("/v1/campaigns/{name}/choose")
    def choose(request: Request, name: str, body: Settle) -> JSON:
        return play(
            request,
            name,
            body.hero,
            lambda session: settle_roll(session, body.choice, body.option, body.text),
        )

    @router.post("/v1/campaigns/{name}/undo")
    def undo(request: Request, name: str, body: Undo) -> JSON:
        with open_campaign(campaign_path(name)) as session:
            undo_turn(session, body.turn)
            return state(request, name, session, body.hero)

    return router
