"""The data interface that the browser and desktop screens use (D-402, D-408).

JSON in and out. A refusal has a status code and ``{"detail": "a line for the player"}``.
Signing in sets the same cookie as the pages. A request that changes something must say it
is JSON: another website can't send that without the server's leave, so it needs no token.
"""

import os
import re
import secrets
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel
from starlette.responses import JSONResponse, StreamingResponse

from aigm.session import CampaignSession, RollView, portrait_ids

from .auth import Auth
from .journal import find_turns
from .live import Live
from .players import Player, Players
from .screen_data import JSON, campaign_state, roll_data, turn_data, turn_notice
from .turns import lead_orders, press_button, settle_roll, throw_dice, undo_turn, write_turn

PREFIX = "/api"
MAX_NAME = 40
NOT_YOURS = "That hero isn't yours."
VERSION = 1
PUBLIC_API = frozenset({"/api/version", "/api/v1/login"})
STORY_PAGE = 50
_PICTURE = re.compile(r"/campaigns/([^/]+)/(?:portrait/[^/]+|board/[^/]+/picture)")


class Login(BaseModel):
    """The owner's ``password``, or the ``key`` the owner gave a player (D-410)."""

    password: str = ""
    key: str = ""


class NewPlayer(BaseModel):
    name: str


class Seat(BaseModel):
    """``heroes`` are the ones the player controls: none to only watch, and ``null`` to
    leave the campaign."""

    campaign: str
    heroes: list[str] | None


class Nothing(BaseModel):
    pass


@dataclass(frozen=True)
class Reader:
    """Who sent a request: the owner, who may do everything, or an invited player."""

    player: Player | None = None

    def sees(self, campaign: str) -> bool:
        return self.player is None or campaign in self.player.seats

    def controls(self, campaign: str) -> list[str] | None:
        """The heroes they may act for, or ``None`` for all."""
        return None if self.player is None else self.player.seats.get(campaign, [])


class Order(BaseModel):
    hero: str
    text: str


class Words(BaseModel):
    """A turn in the player's words: ``text`` for ``hero``, or one order per hero. With
    ``throws`` the turn stops for each throw of a player's hero (D-412)."""

    text: str = ""
    hero: str = ""
    orders: list[Order] = []
    throws: bool = False


class Press(BaseModel):
    button: str
    option: str = ""
    hero: str = ""
    throws: bool = False


class Throw(BaseModel):
    """``id`` is the waiting throw's own, so a second or late press throws nothing."""

    id: str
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
    waiting: bool = False
    hero: str = ""


def reader_of(request: Request, players: Players) -> Reader | None:
    """Who is signed in, if anybody. A replaced key or a removed player signs out at once."""
    if request.session.get("authenticated"):
        return Reader()
    pid = request.session.get("player")
    player = players.by_id(pid) if pid else None
    if player is None or request.session.get("key") != player.key_hash:
        return None
    return Reader(player)


def may_load_picture(request: Request, reader: Reader | None) -> bool:
    """Players get the pictures a campaign's state points at, and no other page."""
    found = _PICTURE.fullmatch(request.scope["path"])
    return reader is not None and found is not None and reader.sees(found[1])


def refuse(request: Request, reader: Reader | None) -> Response | None:
    """The answer to an interface request that may not go on, else ``None``."""
    path = request.scope["path"]
    if path not in PUBLIC_API and reader is None:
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


def no_players(request: Request, exc: Exception) -> Response:
    line = "The list of players can't be read. It is players.json in the data folder."
    return JSONResponse({"detail": line}, status_code=500)


def _player(player: Player) -> JSON:
    seats = [{"campaign": name, "heroes": pcs} for name, pcs in player.seats.items()]
    return {"id": player.id, "name": player.name, "seats": seats}


def api_router(
    *,
    auth: Auth,
    players: Players,
    live: Live,
    data_dir: Path,
    saved_campaigns: Callable[[], list[tuple[str, str]]],
    campaign_path: Callable[[str], Path],
    open_campaign: Callable[..., AbstractContextManager[CampaignSession]],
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

        controls = request.state.reader.controls(name)
        shown = campaign_state(session, hero, face, art, controls)
        return {"campaign": name, "notice": None, **shown}

    def path_of(request: Request, name: str) -> Path:
        """The campaign's file, if the reader has a seat there."""
        path = campaign_path(name)
        if not request.state.reader.sees(name):
            raise HTTPException(404, "Campaign not found.")
        return path

    def owner_only(request: Request) -> None:
        if request.state.reader.player is not None:
            raise HTTPException(403, "Only the owner of this server can do that.")

    def player_of(request: Request, pid: str) -> Player:
        owner_only(request)
        if (player := players.by_id(pid)) is None:
            raise HTTPException(404, "Player not found.")
        return player

    def acts_as(request: Request, name: str, session: CampaignSession, hero: str) -> str:
        """The hero the reader acts for. A player acts for their own, and in a fight only
        when it is that hero's turn."""
        mine = request.state.reader.controls(name)
        if mine is None:
            return hero
        names = {card.id: card.name for card in session.summary().sheets}
        hero = session.turn_of() or hero or next((pc for pc in names if pc in mine), "")
        if hero not in mine or hero not in names:
            line = f"It is {names[hero]}'s turn." if session.turn_of() else NOT_YOURS
            raise HTTPException(403, line)
        return hero

    def play(
        request: Request, name: str, hero: str, run: Callable[[CampaignSession], object]
    ) -> JSON:
        """Play a turn and give the new state."""
        path = path_of(request, name)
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
        if body.key:
            player = players.by_key(body.key)
            if not auth.check_key(player is not None) or player is None:
                raise HTTPException(401, "This invitation no longer works. Ask for a new one.")
            request.session.clear()
            request.session.update(player=player.id, key=player.key_hash)
            return {"signed_in": True}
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

    @router.get("/v1/me")
    def me(request: Request) -> JSON:
        player = request.state.reader.player
        if player is None:
            return {"owner": True, "id": None, "name": None}
        return {"owner": False, "id": player.id, "name": player.name}

    @router.get("/v1/players")
    def list_players(request: Request) -> JSON:
        owner_only(request)
        return {"players": [_player(player) for player in players.all()]}

    @router.post("/v1/players")
    def invite(request: Request, body: NewPlayer) -> JSON:
        """Add a player. The key is shown this once: they sign in with it."""
        owner_only(request)
        name = " ".join(body.name.split())
        if not 1 <= len(name) <= MAX_NAME:
            raise HTTPException(400, f"Enter a name of up to {MAX_NAME} characters.")
        player, key = players.add(name)
        return {"player": _player(player), "key": key}

    @router.post("/v1/players/{pid}/key")
    def renew(request: Request, pid: str, body: Nothing) -> JSON:
        """A new key; the old one, and every device signed in with it, stops working."""
        player = player_of(request, pid)
        return {"player": _player(player), "key": players.new_key(pid)}

    @router.post("/v1/players/{pid}/remove")
    def remove(request: Request, pid: str, body: Nothing) -> JSON:
        player_of(request, pid)
        players.remove(pid)
        return {"players": [_player(player) for player in players.all()]}

    @router.post("/v1/players/{pid}/seat")
    def seat(request: Request, pid: str, body: Seat) -> JSON:
        player_of(request, pid)
        with open_campaign(campaign_path(body.campaign)) as session:
            party = {card.id for card in session.summary().sheets}
        if not set(body.heroes or ()) <= party:
            raise HTTPException(400, "Pick heroes from this campaign.")
        players.seat(pid, body.campaign, body.heroes)
        live.changed(body.campaign)
        return {"players": [_player(player) for player in players.all()]}

    @router.get("/v1/campaigns")
    def campaigns(request: Request) -> JSON:
        sees = request.state.reader.sees
        rows = [{"id": name, "note": note} for name, note in saved_campaigns() if sees(name)]
        return {"campaigns": rows}

    @router.get("/v1/campaigns/{name}")
    def campaign(request: Request, name: str, hero: str = "") -> JSON:
        with open_campaign(path_of(request, name)) as session:
            return state(request, name, session, hero)

    @router.get("/v1/campaigns/{name}/live")
    def watch(request: Request, name: str) -> Response:
        """Stays open and says when to ask for the state again (D-411)."""
        path = path_of(request, name)
        if not path.is_file():
            raise HTTPException(404, "Campaign not found.")

        def may_watch() -> bool:
            reader = reader_of(request, players)
            return reader is not None and reader.sees(name) and path.is_file()

        return StreamingResponse(live.events(name, may_watch), media_type="text/event-stream")

    @router.get("/v1/campaigns/{name}/story")
    def story(
        request: Request,
        name: str,
        page: int = 1,
        find: Annotated[str, Query(max_length=80)] = "",
        since: int = 0,
    ) -> JSON:
        """The whole story, newest turn first; page 1 is the newest. With ``find``, only the
        turns that hold every word of it, each with an ``excerpt``. With ``since``, every turn
        from that one on, in one page. It never waits for a turn that is being played."""
        with open_campaign(path_of(request, name), reading=True) as session:
            page = max(page, 1)
            if since > 0:
                turns = [turn_data(t) for t in reversed(session.history()) if t.turn >= since]
                return {"page": 1, "pages": 1, "total_turns": len(turns), "turns": turns}
            if find.strip():
                turns = find_turns(map(turn_data, reversed(session.history())), find)
                return {
                    "page": page,
                    "pages": max(1, -(-len(turns) // STORY_PAGE)),
                    "total_turns": len(turns),
                    "turns": turns[(page - 1) * STORY_PAGE : page * STORY_PAGE],
                }
            found = session.story(page, STORY_PAGE)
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
            mine = request.state.reader.controls(name)
            if body.orders:
                if mine is not None and not {o.hero for o in body.orders} <= set(mine):
                    raise HTTPException(403, NOT_YOURS)
                text, hero = lead_orders(session, [(o.hero, o.text) for o in body.orders])
            hero = acts_as(request, name, session, hero)
            return write_turn(session, text, hero, mine, body.throws)

        return play(request, name, body.hero, run)

    @router.post("/v1/campaigns/{name}/press")
    def press(request: Request, name: str, body: Press) -> JSON:
        return play(
            request,
            name,
            body.hero,
            lambda session: press_button(
                session,
                body.button,
                body.option,
                acts_as(request, name, session, body.hero),
                request.state.reader.controls(name),
                body.throws,
            ),
        )

    @router.post("/v1/campaigns/{name}/throw")
    def throw(request: Request, name: str, body: Throw) -> JSON:
        """Any player at the table may throw, so the game goes on when someone has left: the
        numbers are the same whoever does it."""
        thrown: list[RollView] = []

        def run(session: CampaignSession) -> object:
            result, roll = throw_dice(session, body.id)
            thrown.append(roll)
            return result

        return {**play(request, name, body.hero, run), "thrown": roll_data(thrown[0])}

    @router.post("/v1/campaigns/{name}/choose")
    def choose(request: Request, name: str, body: Settle) -> JSON:
        def run(session: CampaignSession) -> object:
            mine, waiting = request.state.reader.controls(name), session.waiting()
            if waiting is not None and waiting.throw is not None:
                raise HTTPException(409, "The dice must be thrown first.")
            if mine is not None and waiting is not None:
                picked = [c for c in waiting.choices if c.id == body.choice]
                if not body.choice:  # going on does what the default choice does, if any
                    picked = [c for c in waiting.choices if c.default] or list(waiting.choices)
                whose = {hero for choice in picked for hero in choice.heroes}
                if body.option in whose:  # each of them answers for themselves
                    whose = {body.option}
                if whose and whose.isdisjoint(mine):
                    raise HTTPException(403, "That roll is another player's.")
            return settle_roll(session, body.choice, body.option, body.text)

        return play(request, name, body.hero, run)

    @router.post("/v1/campaigns/{name}/undo")
    def undo(request: Request, name: str, body: Undo) -> JSON:
        owner_only(request)  # it takes back what others did too
        with open_campaign(path_of(request, name)) as session:
            undo_turn(session, body.turn, body.waiting)
            return state(request, name, session, body.hero)

    return router
