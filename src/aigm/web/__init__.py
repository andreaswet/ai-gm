"""Password-protected browser front end over the campaign session API."""

import hmac
import logging
import os
import re
import secrets
import sqlite3
from collections.abc import Awaitable, Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime
from functools import partial
from hashlib import sha256
from math import ceil
from pathlib import Path
from threading import Lock
from typing import Annotated, BinaryIO, Literal
from urllib.parse import quote, urlencode

import uvicorn
from fastapi import FastAPI, Form, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from python_multipart.exceptions import MultipartParseError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import FormData, UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.formparsers import MultiPartException
from starlette.middleware.sessions import SessionMiddleware
from starlette.types import Message

from aigm.registry import available
from aigm.session import (
    AT_SEA,
    BOND_LEVELS,
    INTENT_ERROR_MESSAGE,
    LOOK,
    MAX_PARTY,
    OPENING_SCENE,
    PAST,
    PAST_KINDS,
    PAST_MOST,
    PLOT_PACES,
    PORTRAIT_LIMIT,
    RULES_ERROR_MESSAGE,
    SETTING_UPLOAD_LIMIT,
    WAITING_MESSAGE,
    BoardView,
    CampaignBusyError,
    CampaignEndedError,
    CampaignSession,
    CreationError,
    CreationView,
    IntentError,
    Look,
    OldCampaignError,
    Order,
    Overfull,
    PortraitError,
    ProvidersFactory,
    RulesPackError,
    SettingPackError,
    SettingUploadNoSpace,
    SettingUploadTooLarge,
    SoloStartError,
    TurnView,
    TurnWaitingError,
    add_look,
    campaign_access,
    campaign_progress,
    campaign_rules_pack,
    config_path,
    data_directory,
    delete_campaign,
    delete_portraits,
    initial,
    install_rules_archive,
    install_setting_archive,
    list_looks,
    list_settings,
    live_providers,
    load_setting,
    picture_slug,
    portrait_ids,
    question_text,
    read_look_picture,
    read_portrait,
    read_rules_picture,
    remove_look,
    remove_portrait,
    rules_choices,
    rules_picture_sizes,
    rules_pictures,
    save_portrait,
)
from aigm.web.board import (
    Face,
    board_floors,
    board_legend,
    board_list,
    board_tags,
    hex_svg,
    plain_svg,
    ship_picture,
)

from . import fight3d
from .auth import COOKIE_NAME, SESSION_SECONDS, Auth
from .devnotes import (
    NOTE_LIMIT,
    PICTURE_LIMIT,
    RECENT,
    NoteError,
    NoteStore,
    browser_errors,
    new_note_id,
    store_from_env,
    watch_errors,
)
from .item_art import art_of, layers, short_names
from .markup import narration_blocks
from .storage import StorageLimits, StorageMonitor, storage_entries

ASSETS = Path(__file__).parent
PUBLIC_PATHS = frozenset(
    {
        "/login",
        "/healthz",
        "/static/theme.css",
        "/static/theme.js",
        "/static/fonts/CormorantGaramond.woff2",
        "/static/fonts/CormorantGaramond-Italic.woff2",
        "/static/fonts/SourceSerif4.woff2",
        "/static/fonts/SourceSerif4-Italic.woff2",
    }
)
CAMPAIGN_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
RECENT_TURNS = 3
TELL_ERROR_MESSAGE = "The GM could not tell it. Your moves are saved."
"""Turns shown on the play page; the rest are on the story page."""
STORY_PAGE_SIZE = 50
TESTING_COOKIE = "aigm_testing"
"""Browser cookie for testing mode (D-020): display only, for every campaign."""
SCREEN_COOKIE = "aigm_screen"
"""Browser cookie for the play screen the player picked (D-354): display only. A game whose
ruleset doesn't name that screen shows its first one."""
SCREENS = {"binnacle": "The Binnacle"}
"""The play screens: the ID a ruleset gives (and the style sheet's name) to the name the
player reads."""
TESTING_SECONDS = 365 * 24 * 60 * 60
LOG = logging.getLogger(__name__)
QUESTION_LIMIT = 2000
"""The longest question to the GM, in characters (D-223)."""
PackInstaller = Callable[..., None]
"""Installs an uploaded pack ZIP: ``(source, data_dir, *, available_bytes)``."""
Field = Annotated[str, Form()]
SETTING_FORM_LIMIT = SETTING_UPLOAD_LIMIT + 64 * 1024  # Multipart framing and CSRF field.
PORTRAIT_FORM_LIMIT = PORTRAIT_LIMIT + 64 * 1024
LOOK_FIELDS = ("csrf", "ruleset", "words", "group")
LOOK_DONE = {"added": "Figure added.", "removed": "Figure removed."}
LOOK_FILTERS_FROM = 9
"""Looks in the library before the picker offers filters (D-358)."""
DEVNOTE_FORM_LIMIT = PICTURE_LIMIT + 64 * 1024
NOTE_WAIT = 2.0
"""Seconds a developer note waits for a busy campaign before it goes without its state."""
CAMPAIGN_PAGE = re.compile(r"/campaigns/([^/]+)")
BAD_PICK_MESSAGE = "Pick one of the options, or write the short answer asked for, then try again."


def _look_seen(looks: Sequence[Look], picked: str, asked: str | None) -> int:
    """Which look the creator shows large, by its place in the list: the one asked for, else
    the one picked, else the first."""
    ids = [look.id for look in looks]
    return next((ids.index(look) for look in (asked, picked) if look in ids), 0)


def _after_pick(view: CreationView, step: str, choice: str, detail: bool) -> str:
    """Where the creator lands after a pick (D-174): the next open step on the same page, else
    the picked option's description, else the picked card."""
    steps = view.steps
    here = next((s for s in steps if s.id == step), None)
    if here is not None and here.panel:
        for other in steps:
            if other.panel == here.panel and other.id != step and other.open and other.options:
                return f"#step-{quote(other.id)}"
    if here is None or all(o.id != choice for o in here.options):
        return ""  # typed text
    return f"&pick={quote(choice)}#{'detail' if detail else 'picked'}"


def create_app(
    *, providers_factory: ProvidersFactory | None = None, note_store: NoteStore | None = None
) -> FastAPI:
    """The web app. ``note_store`` saves developer notes (D-188); by default it comes from
    the environment, and without one the note window is left out of every page."""
    password = os.environ.get("AIGM_PASSWORD")
    secret_key = os.environ.get("AIGM_SECRET_KEY")
    if not password or not secret_key:
        raise RuntimeError("Set both AIGM_PASSWORD and AIGM_SECRET_KEY before starting aigm-web.")
    auth = Auth(password)
    data_dir = data_directory()
    data_dir.mkdir(parents=True, exist_ok=True)
    config = config_path()
    storage_monitor = StorageMonitor(data_dir, StorageLimits.load(config))
    upload_lock = Lock()  # One upload checks free space and writes at a time.
    factory = providers_factory
    if note_store is None:
        note_store = store_from_env()
    if factory is None:
        providers = live_providers(config)
        factory = lambda _text: providers  # noqa: E731

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    templates = Jinja2Templates(directory=ASSETS / "templates")
    templates.env.filters["narration_blocks"] = narration_blocks
    templates.env.filters["initial"] = initial
    templates.env.globals["art_of"] = art_of
    templates.env.globals["ship_picture"] = ship_picture
    # Browsers keep static files for a day; a changed file gets a new address.
    static = ASSETS / "static"
    assets = sorted([*static.glob("*.*"), *static.glob("*/*")])
    templates.env.globals["asset_version"] = sha256(
        b"".join(asset.read_bytes() for asset in assets)
    ).hexdigest()[:8]
    templates.env.globals["devnotes"] = note_store is not None
    if note_store is not None:
        watch_errors()
        # Again once uvicorn has set up its loggers, which drops their earlier handlers.
        app.router.on_startup.append(watch_errors)
    app.mount("/static", StaticFiles(directory=ASSETS / "static"), name="static")
    view3d = fight3d.built()
    templates.env.globals["has_fight3d"] = view3d is not None
    templates.env.globals["fight3d_version"] = view3d.version if view3d is not None else ""

    @app.middleware("http")
    async def require_login(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        path = request.scope["path"]
        if path not in PUBLIC_PATHS and not request.session.get("authenticated"):
            return RedirectResponse(
                request.url_for("login").path,
                status_code=303,
                headers={"Cache-Control": "no-store"},
            )
        response = await call_next(request)
        lasting = path.startswith(("/static/", "/fight3d/"))
        if lasting and response.status_code in (200, 206, 304):
            # SessionMiddleware can attach a session cookie even to an asset response.
            response.headers["Cache-Control"] = "private, max-age=86400"
        else:
            response.headers["Cache-Control"] = "no-store"
        return response

    app.add_middleware(
        SessionMiddleware,
        secret_key=secret_key,
        session_cookie=COOKIE_NAME,
        max_age=SESSION_SECONDS,
        same_site="lax",
        https_only=True,
    )

    def campaign_path(name: str) -> Path:
        if CAMPAIGN_NAME.fullmatch(name) is None:
            raise HTTPException(400, "Use 1–64 letters, numbers, hyphens or underscores.")
        path = data_dir / f"{name}.sqlite3"
        if path.is_symlink():
            raise HTTPException(404, "Campaign not found.")
        return path

    def render(
        request: Request, template: str, *, status_code: int = 200, **context: object
    ) -> Response:
        if request.session.get("authenticated") and "storage" not in context:
            context["storage"] = storage_monitor.read()
        context.setdefault("testing", request.cookies.get(TESTING_COOKIE) == "on")
        return templates.TemplateResponse(
            request,
            template,
            {"session": request.session, **context},
            status_code=status_code,
        )

    def verify_form(request: Request, csrf: str) -> None:
        expected = request.session.get("csrf")
        if not expected or not hmac.compare_digest(expected.encode(), csrf.encode()):
            raise HTTPException(403, "Invalid form token. Reload the page and try again.")

    @app.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/login")
    def login(request: Request) -> Response:
        if request.session.get("authenticated"):
            return RedirectResponse(request.url_for("campaigns").path, status_code=303)
        if "csrf" not in request.session:
            request.session["csrf"] = secrets.token_urlsafe(32)
        return render(request, "login.html")

    @app.post("/login")
    def sign_in(request: Request, password: Field = "", csrf: Field = "") -> Response:
        verify_form(request, csrf)
        try:
            valid = auth.check_password(password)
        except HTTPException as exc:
            response = render(request, "login.html", error=exc.detail, status_code=429)
            response.headers.update(exc.headers or {})
            return response
        if not valid:
            return render(request, "login.html", error="Incorrect password.", status_code=401)
        request.session.update(authenticated=True, csrf=secrets.token_urlsafe(32))
        return RedirectResponse(request.url_for("campaigns").path, status_code=303)

    @app.post("/logout")
    def logout(request: Request, csrf: Field = "") -> Response:
        verify_form(request, csrf)
        request.session.clear()
        return RedirectResponse(request.url_for("login").path, status_code=303)

    @app.get("/")
    def campaigns(request: Request) -> Response:
        return campaign_list(request)

    def campaign_list(request: Request, *, error: str = "", status_code: int = 200) -> Response:
        files, _ = storage_entries(data_dir)
        saved = []
        for path in files:
            if path.suffix != ".sqlite3" or not CAMPAIGN_NAME.fullmatch(path.stem):
                continue
            try:  # last played: the file changes with every turn (issue #452)
                played = path.stat().st_mtime
                turns, place = campaign_progress(path)
            except (OSError, sqlite3.Error, ValueError):
                saved.append((0.0, path.stem, ""))
                continue
            when = datetime.fromtimestamp(played).strftime("%-d %b %Y")
            note = f"Last played {when}" if turns else "Not started yet"
            saved.append((played, path.stem, " · ".join(filter(None, (note, place)))))
        settings, _ = list_settings(data_dir)  # pack errors show on /admin only (D-166)
        return render(
            request,
            "campaigns.html",
            campaigns=[(name, note) for _, name, note in sorted(saved, reverse=True)],
            rules=rules_choices(data_dir),
            settings=settings,
            max_party=MAX_PARTY,
            paces=PLOT_PACES,
            error=error,
            status_code=status_code,
        )

    @app.get("/admin")
    def admin(request: Request) -> Response:
        return admin_page(request)

    def admin_page(
        request: Request,
        *,
        upload_errors: tuple[str, ...] = (),
        upload_kind: str = "setting",
        look_typed: Mapping[str, str] | None = None,
        status_code: int = 200,
    ) -> Response:
        """Setting and rules pack uploads and server storage, away from the players' list."""
        _, folders = storage_entries(data_dir)
        settings, setting_errors = list_settings(data_dir)
        return render(
            request,
            "admin.html",
            folder_sizes=folders,
            rules_packs=rules_choices(data_dir),
            settings=settings,
            setting_errors=setting_errors,
            upload_errors=upload_errors,
            upload_kind=upload_kind,
            looks=list_looks(data_dir),
            look_typed=look_typed or {},
            look_done=LOOK_DONE.get(request.query_params.get("figure", "")),
            games=games(),
            status_code=status_code,
        )

    async def upload_form(request: Request, limit: int, max_fields: int) -> FormData | bool:
        """The parsed form, or whether a refused form was too large."""
        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await request.receive()
            received += len(message.get("body", b""))
            if received > limit:
                # The multipart parser closes its temporary files on this error.
                raise MultiPartException("The upload is too large.")
            return message

        bounded = Request(request.scope, receive=limited_receive)
        try:
            return await bounded.form(max_files=1, max_fields=max_fields)
        except (StarletteHTTPException, MultiPartException, MultipartParseError):
            return received > limit

    def upload_room() -> int | None:
        """Bytes an upload may use and keep the D-016 reserve free, or ``None`` if unknown."""
        storage = storage_monitor.read()
        if storage is None:
            return None
        reserve = ceil(
            (storage.used_bytes + storage.free_bytes)
            * storage_monitor.limits.min_free_percent
            / 100
        )
        return storage.free_bytes - reserve

    @app.post("/settings/upload")
    async def upload_setting(request: Request) -> Response:
        return await upload_pack(request, "setting", install_setting_archive)

    @app.post("/rules/upload")
    async def upload_rules(request: Request) -> Response:
        return await upload_pack(request, "rules", install_rules_archive)

    async def upload_pack(request: Request, kind: str, install: PackInstaller) -> Response:
        """Install an uploaded setting or rules pack ZIP, or show what is wrong with it."""

        def refuse(*problems: str, status_code: int = 400) -> Response:
            return admin_page(
                request, upload_errors=problems, upload_kind=kind, status_code=status_code
            )

        def save(source: BinaryIO) -> Response:
            try:
                with upload_lock:
                    available = upload_room()
                    if available is None:
                        return refuse(
                            "The server could not check its free storage.", status_code=503
                        )
                    if available < 0:
                        what = "setting" if kind == "setting" else "rules pack"
                        raise SettingUploadNoSpace(
                            f"Server storage is too full to install this {what}."
                        )
                    install(source, data_dir, available_bytes=available)
            except SettingUploadTooLarge as exc:
                return refuse(*exc.problems, status_code=413)
            except SettingPackError as exc:
                return refuse(*exc.problems)
            except RulesPackError as exc:
                return refuse(str(exc))
            except SettingUploadNoSpace as exc:
                return refuse(str(exc), status_code=507)
            except OSError:
                LOG.exception("Could not install %s pack", kind)
                return refuse(f"Could not install the {kind} pack.", status_code=500)
            anchor = "#settings-heading" if kind == "setting" else "#rules-heading"
            return RedirectResponse(request.url_for("admin").path + anchor, status_code=303)

        form = await upload_form(request, SETTING_FORM_LIMIT, max_fields=1)
        if not isinstance(form, FormData):
            too_large = form
            problem = "The ZIP must be 20 MB or smaller." if too_large else "Invalid upload form."
            return await run_in_threadpool(refuse, problem, status_code=413 if too_large else 400)
        try:
            token = form.get("csrf")
            verify_form(request, token if isinstance(token, str) else "")
            upload = form.get("pack")
            if not isinstance(upload, UploadFile) or not upload.filename:
                return await run_in_threadpool(refuse, "Choose a ZIP file.")
            return await run_in_threadpool(save, upload.file)
        finally:
            await form.close()

    def games() -> dict[str, str]:
        """Each game a look can be for: its ruleset's ID and the name players know."""
        return {choice.ruleset: choice.name for choice in rules_choices(data_dir)}

    @app.post("/looks")
    async def upload_look(request: Request) -> Response:
        """Put a look in the library (D-358)."""

        typed: dict[str, str] = {}

        def refuse(problem: str, status_code: int = 400) -> Response:
            return admin_page(
                request,
                upload_errors=(problem,),
                upload_kind="look",
                look_typed=typed,
                status_code=status_code,
            )

        def save(picture: bytes) -> Response:
            ruleset = typed["ruleset"]
            if ruleset not in games():
                return refuse("Choose a game.")
            try:
                with upload_lock:
                    room = upload_room()
                    if room is None or room < len(picture):
                        return refuse("Server storage is too full to keep this picture.", 507)
                    add_look(data_dir, ruleset, typed["words"], typed["group"], picture)
            except PortraitError as exc:
                return refuse(str(exc))
            except OSError:
                LOG.exception("Could not save a look")
                return refuse("Could not save the look.", 500)
            location = request.url_for("admin").path + "?figure=added#looks-heading"
            return RedirectResponse(location, status_code=303)

        form = await upload_form(request, PORTRAIT_FORM_LIMIT, max_fields=4)
        if not isinstance(form, FormData):
            problem = "The picture must be 2 MB or smaller." if form else "Invalid upload form."
            return await run_in_threadpool(refuse, problem, 413 if form else 400)
        try:
            typed |= {k: v if isinstance(v := form.get(k), str) else "" for k in LOOK_FIELDS}
            verify_form(request, typed["csrf"])
            upload = form.get("picture")
            if not isinstance(upload, UploadFile) or not upload.filename:
                return await run_in_threadpool(refuse, "Choose a picture.")
            data = await upload.read()
            return await run_in_threadpool(save, data)
        finally:
            await form.close()

    @app.post("/looks/remove")
    def delete_look(request: Request, look: Field = "", csrf: Field = "") -> Response:
        verify_form(request, csrf)
        remove_look(data_dir, look)
        location = request.url_for("admin").path + "?figure=removed#looks-heading"
        return RedirectResponse(location, status_code=303)

    @app.post("/campaigns")
    def create(
        request: Request,
        name: Field = "",
        ruleset: Field = "",
        character: Field = "",
        heroes: Field = "1",
        setting: Field = "",
        rules: Field = "",
        start: Field = "",
        build: Field = "",
        plot: Field = "full",
        csrf: Field = "",
    ) -> Response:
        verify_form(request, csrf)
        try:
            path = campaign_path(name)
        except HTTPException as exc:
            return campaign_list(request, error=exc.detail, status_code=exc.status_code)
        ruleset, _, pack = ruleset.partition(":")  # the form's rules: ruleset and pack (#452)
        rules = rules or pack
        # The form asks how many heroes; creation names them. Typed names still work for scripts.
        names = [part.strip() for part in character.split(",") if part.strip()]
        if not names and heroes in {str(n) for n in range(1, MAX_PARTY + 1)}:
            names = [""] * int(heroes)  # checked first: no huge list from a forged form
        if (
            ruleset not in available()
            or not 1 <= len(names) <= MAX_PARTY
            or any(len(n) > 100 for n in names)
            or plot not in PLOT_PACES
        ):
            return campaign_list(
                request,
                error=f"Choose rules and 1 to {MAX_PARTY} heroes.",
                status_code=400,
            )
        try:
            CampaignSession.create(
                path,
                ruleset,
                names[0],
                more_names=names[1:],
                providers_factory=factory,
                setting_id=setting or None,
                rules_pack=rules or None,
                data_dir=data_dir,
                start=start or None,
                build=build == "on",
            ).set_plot(plot)
        except KeyError:  # a start from another setting, or with none (#233)
            return campaign_list(
                request, error="Choose a start from the chosen setting.", status_code=400
            )
        except SoloStartError:
            return campaign_list(
                request,
                error="That start is for one hero. Choose 1 hero.",
                status_code=400,
            )
        except (SettingPackError, RulesPackError) as exc:
            return campaign_list(request, error=str(exc), status_code=400)
        except FileExistsError:
            return campaign_list(request, error="That campaign already exists.", status_code=409)
        except (OSError, sqlite3.Error):
            LOG.exception("Could not create campaign %s", name)
            return campaign_list(request, error="Could not create the campaign.", status_code=500)
        try:
            delete_portraits(data_dir, name)  # Left behind if an old campaign's cleanup failed.
        except OSError:
            LOG.exception("Could not clear old portraits for campaign %s", name)
        return RedirectResponse(request.url_for("play", name=name).path, status_code=303)

    def existing_campaign_path(name: str) -> Path:
        path = campaign_path(name)
        if not path.is_file():
            raise HTTPException(404, "Campaign not found.")
        return path

    @app.get("/campaigns/{name}/delete")
    def confirm_delete(request: Request, name: str) -> Response:
        existing_campaign_path(name)
        return render(request, "delete_campaign.html", name=name)

    @app.post("/campaigns/delete")
    def delete(
        request: Request, name: Field = "", confirmation: Field = "", csrf: Field = ""
    ) -> Response:
        verify_form(request, csrf)
        path = existing_campaign_path(name)
        if confirmation != name:
            return render(
                request,
                "delete_campaign.html",
                name=name,
                error="Enter the exact campaign name to confirm deletion.",
                status_code=400,
            )
        try:
            delete_campaign(path)
        except CampaignBusyError:
            return render(
                request,
                "delete_campaign.html",
                name=name,
                error="This campaign is in use. Wait for the turn to finish and try again.",
                status_code=409,
            )
        except FileNotFoundError as exc:
            raise HTTPException(404, "Campaign not found.") from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except OSError:
            LOG.exception("Could not delete campaign %s", name)
            return campaign_list(request, error="Could not delete the campaign.", status_code=500)
        try:
            delete_portraits(data_dir, name)
        except OSError:
            LOG.exception("Could not delete portraits for campaign %s", name)
        return RedirectResponse(request.url_for("campaigns").path, status_code=303)

    @contextmanager
    def open_campaign(path: Path, *, timeout: float = -1) -> Iterator[CampaignSession]:
        with campaign_access(path, timeout=timeout):
            try:
                session = CampaignSession.open(path, providers_factory=factory, data_dir=data_dir)
            except (SettingPackError, RulesPackError) as exc:
                raise HTTPException(409, str(exc)) from exc
            except FileNotFoundError as exc:
                raise HTTPException(404, "Campaign not found.") from exc
            except OldCampaignError as exc:
                raise HTTPException(409, str(exc)) from exc
            except (OSError, sqlite3.Error, ValueError) as exc:
                raise HTTPException(409, "Could not open this campaign.") from exc
            yield session

    def turn_notice(
        session: CampaignSession, turn: int, intent_turn: int | None, rules_turn: int | None
    ) -> str:
        """Why the latest turn did nothing, when the address says it was refused."""
        if turn and turn == rules_turn:
            return RULES_ERROR_MESSAGE
        if turn and turn == intent_turn:
            return session.refusal(turn) or INTENT_ERROR_MESSAGE
        return ""

    def play_page(
        request: Request,
        name: str,
        session: CampaignSession,
        *,
        status_code: int = 200,
        error: str = "",
        action: str = "",
        speaker: str = "",
        intent_turn: int | None = None,
        rules_turn: int | None = None,
        tell_error: str = "",
        overfull: Overfull | None = None,
        since: int | None = None,
        actor: str | None = None,
    ) -> Response:
        """The Play page. ``since`` is the turn a play screen's 3D fight shows already, and
        ``actor`` whose buttons it shows (D-354)."""
        summary = session.summary()
        # The fight panel's buttons are for one party member, chosen with ?actor= .
        party_ids = [pc for pc, _, _ in summary.party]
        actor = actor or request.query_params.get("actor")
        panel_actor = session.turn_of() or actor  # D-044
        if panel_actor not in party_ids:
            panel_actor = party_ids[0] if party_ids else None
        history = session.latest_turns(RECENT_TURNS)
        latest = history[-1] if history else None
        notice = turn_notice(session, summary.turn, intent_turn, rules_turn)
        scene = session.scene_snapshot()
        board = session.board_view()
        sea = session.hex_view()
        ship = session.sea_view()
        art = (
            request.url_for("board_picture", name=name, board=board.board.id).path
            if board is not None and board.picture
            else None
        )
        portraits = faces(request, name, session)
        look = screen_of(request, session)
        # Nothing to rest from before turn 1; a start in a fight keeps its panel (#452).
        fight = session.in_fight() and sea is None
        panel = session.panel(panel_actor) if history or session.in_fight() else None
        # Other docked panels keep the old page until the screens can show them (#1152).
        busy = panel is not None and panel.docked and not session.in_fight()
        shown = {}
        if look and sea is not None and panel is not None:
            shown = {"actor": panel_actor, "plates": fight3d.plates(panel.buttons), "chances": {}}
        elif look and not busy and (fight or since is not None):
            shown = fight3d.on_stage(session, panel, since, panel_actor)
            panel = shown.pop("panel")
            place_link(request, shown["data"])
            if fight and shown["actor"] != panel_actor:
                actor = shown["actor"]
            speaker = speaker or (actor or "" if fight else "")
        world = session.map_view()
        return render(
            request,
            "play.html",
            screens={key: SCREENS[key] for key in session.play_screens if key in SCREENS},
            screen=look,
            look=None if busy else look,
            fight=fight,
            # A page that fight3d.js swaps in place, or the last one it swaps in.
            swapped="data" in shown and (since is not None or (view3d and shown["data"]["map"])),
            **shown,
            world=world,
            ship=ship,
            board=board,
            board_floors=board_floors(board, art, portraits) if board is not None else [],
            sea=sea,
            sea_svg=hex_svg(
                sea,
                request.url_for("static", path="/").path.rstrip("/"),
                [r.id for r in panel.rows if r.state],
            )
            if sea is not None and panel is not None
            else None,
            board_tags=board_tags(board.board) if board is not None else [],
            board_legend=board_legend(board.board) if board is not None else [],
            board_list=board_list(board.board) if board is not None else [],
            name=name,
            summary=summary,
            history=history,
            # The dice drawer and dock also show the presses folded into a telling (D-253).
            diced=[turn for told in history for turn in (*told.steps, told)],
            waiting=session.waiting(),
            ended=session.ended,
            telling_due=session.telling_due(),
            plot=session.plot_pace(),
            paces=PLOT_PACES,
            tell_error=tell_error,
            overfull=overfull,
            successors=session.successors(),
            panel=panel,
            panel_actor=panel_actor,
            speaker=speaker if speaker in party_ids else "",
            first_moves=not history and summary.scene == OPENING_SCENE,
            turn_of=session.turn_of(),
            in_fight=session.in_fight(),
            latest=latest,
            usage=session.usage(),
            recap="" if session.ended else session.last_time(),  # "Last time" (#868)
            asked=None if session.waiting() else session.asked(),  # D-223
            narrator=session.narrator_input(),
            scene=scene,
            # The place's description shows in the turn that arrived there, when that turn
            # is on screen; otherwise at the top (D-177).
            arrived_here=bool(
                scene.location
                and any(
                    t.entered
                    and t.entered.id == scene.location.id
                    and t.entered.description == scene.location.description
                    for t in history
                )
            ),
            profiles={p.id: p for p in session.people() if p.id in {e.id for e in scene.present}},
            scene_now=scene.display(),
            has_map=world is not None,
            has_inventory=session.has_inventory,
            course=ship.held if ship is not None else None,
            portraits=portraits,
            error=error,
            action=action,
            status_code=status_code,
            intent_error=notice,
            bond_levels=list(BOND_LEVELS),
        )

    def screen_of(request: Request, session: CampaignSession) -> str:
        """The play screen picked in this browser, else the game's first, or "" (D-354)."""
        screens = [key for key in session.play_screens if key in SCREENS]
        picked = request.cookies.get(SCREEN_COOKIE)
        return picked if picked in screens else next(iter(screens), "")

    def kept_choice(request: Request, cookie: str, value: str, name: str, csrf: str) -> Response:
        """Keep a display choice in this browser, or drop it when empty; back to the play page."""
        verify_form(request, csrf)
        if CAMPAIGN_NAME.fullmatch(name):
            location = request.url_for("play", name=name).path
        else:
            location = request.url_for("campaigns").path
        response = RedirectResponse(location, status_code=303)
        rules = {"secure": True, "httponly": True, "samesite": "lax"}
        if value:
            response.set_cookie(cookie, value, max_age=TESTING_SECONDS, **rules)
        else:
            response.delete_cookie(cookie, **rules)
        return response

    @app.post("/testing-mode")
    def testing_mode(
        request: Request, enabled: Field = "", name: Field = "", csrf: Field = ""
    ) -> Response:
        """Show or hide the play page's diagnostics. Changes nothing but display. See D-020."""
        return kept_choice(request, TESTING_COOKIE, "on" if enabled == "on" else "", name, csrf)

    @app.post("/screen")
    def play_screen(
        request: Request, screen: Field = "", name: Field = "", csrf: Field = ""
    ) -> Response:
        """Pick the play screen for this browser (D-354). Changes nothing but display."""
        return kept_choice(request, SCREEN_COOKIE, screen if screen in SCREENS else "", name, csrf)

    @app.get("/campaigns/{name}")
    def play(
        request: Request,
        name: str,
        intent_turn: int | None = None,
        rules_turn: int | None = None,
        say: str = "",
        actor: str = "",
        ask: int = 0,
        since: int | None = None,
    ) -> Response:
        """The play page. ``ask`` opens the question about the line just sent (D-270). ``say`` is
        a line to start the text box with and ``actor`` who says
        it, such as a hero using a thing from the Inventory page (D-250). ``since`` is the turn
        a 3D fight on it shows already."""
        with open_campaign(existing_campaign_path(name)) as session:
            if (pc := session.creating()) is not None:  # characters first (#223)
                return RedirectResponse(
                    request.url_for("creator", name=name, pc=pc).path, status_code=303
                )
            asked = None if say else session.overfull()  # the line stays to edit (D-270)
            return play_page(
                request,
                name,
                session,
                action=asked.player_input if asked else say[:200],
                speaker=(asked.actor or "") if asked else actor if say else "",
                overfull=asked if ask else None,
                intent_turn=intent_turn,
                rules_turn=rules_turn,
                since=since,
            )

    def faces(request: Request, name: str, session: CampaignSession) -> dict[str, Face]:
        """Every character's picture: the uploaded one, else their look from the library."""
        kept = {look.id for look in list_looks(data_dir)}
        found = {
            eid: Face(request.url_for("look_picture", look=look).path, False)
            for eid, look in session.looks().items()
            if look in kept
        }
        for eid in portrait_ids(data_dir, name):
            found[eid] = Face(request.url_for("portrait", name=name, character=eid).path, True)
        return found

    def place_link(request: Request, data: dict[str, object]) -> None:
        """Tell the 3D view where its finished place is, when there is one (D-359)."""
        if model := fight3d.place_model(data_dir, data):
            data["model"] = request.url_for("place_model", **model).path

    def creator_page(
        request: Request,
        name: str,
        session: CampaignSession,
        pc: str,
        error: str = "",
        at: str = "",
        typed: Sequence[tuple[str, str, str]] = (),
    ) -> Response:
        looks = list_looks(data_dir, session.ruleset.id)
        try:
            view = session.creation(pc, looks=bool(looks))
        except KeyError as exc:
            raise HTTPException(404, "No character is being made here.") from exc
        saved = [(p["kind"], p["name"], p["line"]) for p in view.past]
        pages = [s for s in view.steps if not s.summary]
        ids = [s.id for s in pages]
        step_id = at or request.query_params.get("step")  # a refused pick stays on its page
        if step_id not in ids:  # the first step with choices left, else the first
            step_id = next((s.id for s in pages if s.open), ids[0])
        step = pages[ids.index(step_id)]
        # Steps that share a panel show on one page (issue #535); the nav lists the panel once.
        panel = [s for s in pages if s.panel and s.panel == step.panel] or [step]
        nav = [s for i, s in enumerate(pages) if not s.panel or s.panel not in
               {o.panel for o in pages[:i]}]  # fmt: skip
        # The facing page shows the option asked for, else the one picked, else the hero so far.
        detailed = {o.id: o for o in step.options if o.description or o.facts}
        pick = request.query_params.get("pick")
        shown = detailed.get(pick if pick is not None else (step.picked or ("",))[0])
        picked_names = {
            s.id: [{o.id: o.name for o in s.options}.get(p, p) for p in s.picked]
            for s in view.steps
        }
        # An option's pictures come from the rules pack, by the option's name (D-121).
        pack = campaign_rules_pack(existing_campaign_path(name))
        files, sizes = rules_pictures(pack, data_dir), rules_picture_sizes(pack, data_dir)
        pictures: dict[str, dict[str, object]] = {}
        for option in (o for each in panel for o in each.options):
            # A variant without its own picture uses the picture of its shared name (D-126).
            slug = picture_slug(option.name)
            if option.variant_of and slug not in files and f"{slug}-card" not in files:
                slug = picture_slug(option.variant_of)
            large, card = files.get(slug), files.get(f"{slug}-card")
            if large or card:
                pictures[option.id] = {
                    "large": request.url_for("rules_picture", name=name, file=large or card).path,
                    "card": request.url_for("rules_picture", name=name, file=card or large).path,
                    "size": sizes.get(slug, 1.0),
                }
        # Card pictures keep their sizes to each other; the largest fills its frame (D-131).
        largest = max((p["size"] for p in pictures.values()), default=1.0)
        for each in pictures.values():
            each["scale"] = round(each.pop("size") / largest, 3)
        # The hero's numbers: the summary step, else the first step that only shows facts.
        stats = next((s.facts for s in view.steps if s.summary), ()) or next(
            (s.facts for s in pages if s.facts and not s.options and not s.picked), ()
        )
        return render(
            request,
            "creator.html",
            name=name,
            view=view,
            step=step,
            panel=panel,
            nav=nav,
            shown=shown,
            pick=pick,
            picked_names=picked_names,
            pictures=pictures,
            stats=stats,
            look_page=LOOK,
            looks=looks,
            look_seen=_look_seen(looks, view.look, request.query_params.get("look")),
            look_filters=LOOK_FILTERS_FROM,
            past_page=PAST,
            past_kinds={kind: words for kind, (words, _) in PAST_KINDS.items()},
            past_most=PAST_MOST,
            past_rows=typed or [*saved, ("", "", "")][:PAST_MOST],
            error=error,
            status_code=400 if error else 200,
        )

    @app.get("/campaigns/{name}/create/{pc}")
    def creator(request: Request, name: str, pc: str) -> Response:
        with open_campaign(existing_campaign_path(name)) as session:
            return creator_page(request, name, session, pc)

    @app.post("/campaigns/{name}/create/{pc}")
    def create_step(
        request: Request,
        name: str,
        pc: str,
        action: Field = "",
        step: Field = "",
        choice: Field = "",
        show: Field = "",
        look: Field = "",
        past_kind: Annotated[list[str], Form()] = [],  # noqa: B006 - FastAPI copies form defaults
        past_name: Annotated[list[str], Form()] = [],  # noqa: B006
        past_line: Annotated[list[str], Form()] = [],  # noqa: B006
        csrf: Field = "",
    ) -> Response:
        verify_form(request, csrf)
        with open_campaign(existing_campaign_path(name)) as session:
            try:
                if past_kind:  # Finish on their page keeps what was typed (D-276)
                    rows = zip(past_kind, past_name, past_line, strict=False)
                    session.set_past(pc, list(rows))
                if action == LOOK:
                    kept = {x.id: x for x in list_looks(data_dir, session.ruleset.id)}
                    if look and look not in kept:
                        raise CreationError("That figure is no longer in the library.")
                    session.set_look(pc, kept.get(look))
                elif action != "past":
                    session.create_step(pc, action, step, choice)
            except KeyError as exc:
                raise HTTPException(404, "No character is being made here.") from exc
            except CreationError as exc:
                typed = list(zip(past_kind, past_name, past_line, strict=False))
                at = PAST if typed else LOOK if action == LOOK else step
                return creator_page(request, name, session, pc, str(exc), at, typed)
            if action == "finish":
                location = request.url_for("play", name=name).path
            else:
                location = request.url_for("creator", name=name, pc=pc).path
                if action == "roll_rest":
                    location += "?pick=#detail"  # show what was rolled (D-174)
                if action == LOOK:
                    location += f"?step={LOOK}&look={look}" + ("#detail" if look else "")
                if action == "past":
                    location += f"?step={PAST}"
                if action == "choose":
                    location += f"?step={quote(step)}" + _after_pick(
                        session.creation(pc), step, choice, bool(show)
                    )
            return RedirectResponse(location, status_code=303)

    @app.get("/campaigns/{name}/rules/pictures/{file}")
    def rules_picture(name: str, file: str) -> Response:
        """A picture from the campaign's rules pack (D-121)."""
        try:
            pack = campaign_rules_pack(existing_campaign_path(name))
            picture = read_rules_picture(pack, file, data_dir)
        except (OSError, sqlite3.Error, ValueError) as exc:
            raise HTTPException(404, "No such picture.") from exc
        if picture is None:
            raise HTTPException(404, "No such picture.")
        data, media_type = picture
        headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=300"}
        return Response(data, media_type=media_type, headers=headers)

    @app.get("/campaigns/{name}/fight")
    def fight(name: str, since: int | None = None, actor: str | None = None) -> Response:
        """The fight on a square board as data for a 3D view (D-254): the map, the figures,
        what ``actor`` can do now and what happened after turn ``since``."""
        with open_campaign(existing_campaign_path(name)) as session:
            return JSONResponse(session.fight_data(since, actor))

    @app.get("/campaigns/{name}/scene")
    def scene(name: str) -> Response:
        """Where the party is and who is there as data for a 3D view (D-347)."""
        with open_campaign(existing_campaign_path(name)) as session:
            return JSONResponse(session.scene_data())

    def fight_page(
        request: Request,
        name: str,
        session: CampaignSession,
        *,
        status_code: int = 200,
        error: str = "",
        tell_error: str = "",
        since: int | None = None,
        actor: str | None = None,
        action: str = "",
        speaker: str = "",
    ) -> Response:
        """The 3D fight page (D-259), with what happened after turn ``since`` to act out. On
        the pirate game's play screens the Play page is that page (D-354)."""
        since = session.summary().turn if since is None else since
        if screen_of(request, session):
            return play_page(
                request,
                name,
                session,
                status_code=status_code,
                error=error,
                tell_error=tell_error,
                action=action,
                speaker=speaker,
                since=since,
                actor=actor,
            )
        shown = fight3d.hud(session, since, actor)
        place_link(request, shown["data"])
        return render(
            request,
            "fight.html",
            name=name,
            error=error,
            tell_error=tell_error,
            status_code=status_code,
            **shown,
        )

    @app.get("/campaigns/{name}/fight/3d")
    def fight_3d(
        request: Request,
        name: str,
        since: int | None = None,
        actor: str | None = None,
        intent_turn: int | None = None,
        rules_turn: int | None = None,
    ) -> Response:
        with open_campaign(existing_campaign_path(name)) as session:
            if session.creating() is not None:  # characters first (#223)
                return RedirectResponse(request.url_for("play", name=name).path, status_code=303)
            if screen_of(request, session):
                play = request.url_for("play", name=name).path
                return RedirectResponse(f"{play}?{request.url.query}", status_code=303)
            error = turn_notice(session, session.summary().turn, intent_turn, rules_turn)
            return fight_page(request, name, session, error=error, since=since, actor=actor)

    @app.get("/fight3d/test")
    def fight_3d_test(request: Request, figures: int = 20, light: str = "day") -> Response:
        """A made-up fight of many figures, for measuring the 3D view on a computer (D-236)."""
        scene = fight3d.test_scene(max(2, min(figures, 20)), light)
        return render(request, "fight.html", name="Speed test", data=scene, test=True)

    @app.get("/fight3d/{version}/{file}")
    def fight_3d_file(version: str, file: str) -> Response:
        """A file of the built 3D view. A new build has a new address."""
        if view3d is None or version != view3d.version or file not in view3d.files:
            raise HTTPException(404, "No such file.")
        return FileResponse(
            view3d.files[file],
            media_type=fight3d.media_type(file),
            headers={"Content-Encoding": "gzip"},
        )

    @app.get("/fight3d/places/{setting}/{place}/{version}.zip")
    def place_model(setting: str, place: str, version: str) -> Response:
        """A finished place for the 3D view (#1097). A new version has a new address."""
        found = fight3d.place_file(data_dir, setting, place)
        if found is None or found[1] != version:
            raise HTTPException(404, "No such place.")
        return FileResponse(found[0], media_type="application/zip")

    @app.get("/campaigns/{name}/map")
    def campaign_map(request: Request, name: str, whole: bool | None = None) -> Response:
        with open_campaign(existing_campaign_path(name)) as session:
            sea = session.sea_view()
            if whole is None:  # aboard its own ship, the party looks at the sea first (D-238)
                whole = sea is not None and not sea.remedy
            view = session.map_view(whole=whole)
            turn = session.summary().turn
        if view is None:
            raise HTTPException(404, "This campaign has no map.")
        return render(
            request,
            "map.html",
            name=name,
            campaign_map=view,
            active_tab="map",
            has_map=True,
            has_inventory=session.has_inventory,
            # The chart lines up with the setting's own map only.
            sea=sea if view.place is None and not view.found else None,
            sea_data=asdict(sea) if sea is not None else None,
            turn=turn,
        )

    @app.post("/campaigns/{name}/sea/{ask}")
    def sail(
        request: Request,
        name: str,
        ask: Literal["plot", "voyage", "stop"],
        to: Field = "",
        via: Field = "",
        along: Field = "",
        chase: Field = "",
        clock: Annotated[int, Form()] = -1,
        until: Annotated[int, Form()] = -1,
        csrf: Field = "",
    ) -> Response:
        """The Map tab's sailing (D-238): the course an order means, the voyage it leads to,
        or the ship stopped at ``until`` and saved. ``via`` is ``x,y`` percents with spaces
        between the points, ``along`` the IDs of who sails with the party,
        ``chase`` the ID of a ship to close in on."""
        verify_form(request, csrf)
        with open_campaign(existing_campaign_path(name)) as session:
            try:
                points = tuple((float(x), float(y)) for x, y in (p.split(",") for p in via.split()))
                order = Order(to or None, points, tuple(along.split()), chase or None)
                if ask == "plot":
                    return JSONResponse(asdict(session.plot(order, clock)))
                if ask == "voyage":
                    return JSONResponse(asdict(session.voyage(order, clock)))
                session.stop_ship(order, clock, until)
                sea = session.sea_view()
                return JSONResponse(asdict(sea) if sea is not None else None)
            except (IntentError, ValueError) as exc:
                now = session.sea_view()
                moved = now is None or now.clock != clock
                return JSONResponse({"error": str(exc), "moved": moved}, status_code=409)

    @app.get("/campaigns/{name}/people")
    def campaign_people(request: Request, name: str) -> Response:
        with open_campaign(existing_campaign_path(name)) as session:
            return people_page(request, name, session)

    def people_page(
        request: Request,
        name: str,
        session: CampaignSession,
        *,
        status_code: int = 200,
        error: str = "",
        error_for: str = "",
    ) -> Response:
        return render(
            request,
            "people.html",
            status_code=status_code,
            name=name,
            people=session.people(),
            nations=session.nations(),
            active_tab="people",
            has_map=session.map_view() is not None,
            has_inventory=session.has_inventory,
            portraits=faces(request, name, session),
            error=error,
            error_for=error_for,
        )

    @app.get("/campaigns/{name}/map/picture")
    def map_picture(name: str, place: str | None = None) -> Response:
        """The setting's map, or with ``place`` that site's map (D-130)."""
        with open_campaign(existing_campaign_path(name)) as session:
            setting = session.setting
            if setting is None:
                picture = None
            else:
                picture = setting.read_picture() if place is None else setting.read_place_map(place)
        if picture is None:
            raise HTTPException(404, "This campaign has no map picture.")
        data, media_type = picture
        return Response(data, media_type=media_type, headers={"X-Content-Type-Options": "nosniff"})

    @app.get("/campaigns/{name}/board/{board}/picture")
    def board_picture(name: str, board: str) -> Response:
        with open_campaign(existing_campaign_path(name)) as session:
            picture = session.board_picture(board)
        if picture is None:
            raise HTTPException(404, "This board has no picture.")
        data, media_type = picture
        return Response(data, media_type=media_type, headers={"X-Content-Type-Options": "nosniff"})

    @app.get("/settings/{setting}/boards/{board}.svg")
    def plain_board(setting: str, board: str) -> Response:
        """The bare grid of a pack's board, to restyle as artwork (D-120)."""
        try:
            pack = load_setting(setting, data_dir)
        except SettingPackError as exc:
            raise HTTPException(404, "No such setting.") from exc
        found = next((b for b in pack.boards if b.id == board), None)
        if found is None:
            raise HTTPException(404, "No such board.")
        return Response(str(plain_svg(found)), media_type="image/svg+xml")

    @app.get("/looks/{look}/picture")
    def look_picture(look: str) -> Response:
        """A look's portrait from the library (D-358)."""
        picture = read_look_picture(data_dir, look)
        if picture is None:
            raise HTTPException(404, "No such look.")
        data, media_type = picture
        headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=300"}
        return Response(data, media_type=media_type, headers=headers)

    @app.get("/campaigns/{name}/portrait/{character}")
    def portrait(name: str, character: str) -> Response:
        existing_campaign_path(name)
        picture = read_portrait(data_dir, name, character)
        if picture is None:
            raise HTTPException(404, "No portrait.")
        data, media_type = picture
        return Response(data, media_type=media_type, headers={"X-Content-Type-Options": "nosniff"})

    @app.post("/campaigns/{name}/portrait")
    async def portrait_upload(request: Request, name: str) -> Response:
        """Upload, replace or remove a portrait of a hero (D-066) or someone met (D-153)."""
        people = request.query_params.get("back") == "people"  # sent from the People tab
        form = await upload_form(request, PORTRAIT_FORM_LIMIT, max_fields=3)
        if not isinstance(form, FormData):
            problem = "The picture must be 2 MB or smaller." if form else "Invalid upload form."
            # The form was not read, so the People tab's card comes from the address.
            return await run_in_threadpool(
                change_portrait,
                request,
                name,
                request.query_params.get("person", "") if people else "",
                None,
                problem,
                413 if form else 400,
                people=people,
            )
        try:
            token = form.get("csrf")
            verify_form(request, token if isinstance(token, str) else "")
            character = form.get("character")
            character = character if isinstance(character, str) else ""
            if form.get("remove") == "on":
                return await run_in_threadpool(
                    change_portrait, request, name, character, None, people=people
                )
            upload = form.get("picture")
            if not isinstance(upload, UploadFile) or not upload.filename:
                return await run_in_threadpool(
                    change_portrait,
                    request,
                    name,
                    character,
                    None,
                    "Choose a picture.",
                    400,
                    people=people,
                )
            data = await upload.read()
            return await run_in_threadpool(
                change_portrait, request, name, character, data, people=people
            )
        finally:
            await form.close()

    def change_portrait(
        request: Request,
        name: str,
        character: str,
        data: bytes | None,
        problem: str = "",
        status_code: int = 400,
        *,
        people: bool = False,
    ) -> Response:
        """Save ``data`` as the portrait, or remove it when ``data`` is ``None``. With
        ``people`` the upload came from the People tab, so the answer goes back there."""
        with open_campaign(existing_campaign_path(name)) as session:

            def refuse(error: str, status_code: int) -> Response:
                if people:
                    return people_page(
                        request,
                        name,
                        session,
                        status_code=status_code,
                        error=error,
                        error_for=character,
                    )
                return play_page(request, name, session, status_code=status_code, error=error)

            if problem:
                return refuse(problem, status_code)
            summary = session.summary()
            characters = {pc for pc, _, _ in summary.party} or {summary.player_id}
            characters |= {person.id for person in session.people()}  # NPCs and foes (D-153)
            try:
                # A picture can always be removed, even once its NPC is gone from the game.
                gone = data is None and character in portrait_ids(data_dir, name)
                if character not in characters and not gone:
                    raise PortraitError("Unknown character.")
                if data is None:
                    remove_portrait(data_dir, name, character)
                else:
                    with upload_lock:
                        room = upload_room()
                        if room is not None and room >= len(data):
                            save_portrait(data_dir, name, character, data)
                    if room is None or room < len(data):
                        return refuse("Server storage is too full to keep this picture.", 507)
            except PortraitError as exc:
                return refuse(str(exc), 400)
            except OSError:
                LOG.exception("Could not change a portrait for campaign %s", name)
                return refuse("Could not save the picture.", 500)
        if people:
            location = request.url_for("campaign_people", name=name).path
            return RedirectResponse(f"{location}#person-{character}", status_code=303)
        return RedirectResponse(request.url_for("play", name=name).path, status_code=303)

    def note_context(page: str) -> dict[str, object]:
        """The game state behind the page a developer note was written on."""
        match = CAMPAIGN_PAGE.match(page)
        if match is None or CAMPAIGN_NAME.fullmatch(match[1]) is None:
            return {}
        name = match[1]
        try:
            # A turn holds the campaign while the models answer; don't wait for it.
            with open_campaign(existing_campaign_path(name), timeout=NOTE_WAIT) as session:
                summary = session.summary()
                scene = session.scene_snapshot()
                latest = session.history(limit=1)
        except CampaignBusyError:
            return {"campaign": name, "busy": True}
        except Exception:  # A note about a broken campaign must still be saved.
            LOG.exception("Could not read campaign %s for a developer note", name)
            return {"campaign": name}
        last = latest[-1] if latest else None
        place = scene.location
        return {
            "campaign": name,
            "ruleset": summary.ruleset_id,
            "turn": summary.turn,
            "place": (place.name or place.id) if place else None,
            "place_id": place.id if place else None,
            "scene": summary.scene,
            "last_action": last.player_input if last else None,
            "last_outcome": last.outcome if last else None,
        }

    def save_note(note: str, page: str, picture: bytes | None, errors: list[str]) -> Response:
        assert note_store is not None
        note_id = new_note_id()
        record: dict[str, object] = {
            "id": note_id,
            "status": "new",
            "written_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "note": note,
            "page": page,
            "picture": f"notes/{note_id}.jpg" if picture else None,
            **note_context(page),
            "server_errors": list(RECENT.lines),
            "browser_errors": errors,
            "app_version": os.environ.get("FLY_IMAGE_REF") or None,
        }
        try:
            note_store(note_id, record, picture)
        except NoteError:
            LOG.warning("Could not save developer note %s", note_id, exc_info=True)
            return JSONResponse({"saved": False}, status_code=502)
        return JSONResponse({"saved": True, "id": note_id})

    @app.post("/devnotes")
    async def devnote(request: Request) -> Response:
        """Save a developer note with a picture of the page (D-188)."""
        if note_store is None:
            raise HTTPException(404, "Not found.")
        form = await upload_form(request, DEVNOTE_FORM_LIMIT, max_fields=5)
        if not isinstance(form, FormData):
            return JSONResponse({"saved": False}, status_code=413 if form else 400)
        try:
            token = form.get("csrf")
            verify_form(request, token if isinstance(token, str) else "")
            note = form.get("note")
            note = note.strip() if isinstance(note, str) else ""
            if not note or len(note) > NOTE_LIMIT:
                return JSONResponse({"saved": False}, status_code=400)
            page = form.get("page")
            picture = None
            upload = form.get("picture")
            if isinstance(upload, UploadFile):
                picture = await upload.read()
                if not picture.startswith(b"\xff\xd8"):  # JPEG only
                    picture = None
            errors = form.get("errors")
            return await run_in_threadpool(
                save_note,
                note,
                page[:300] if isinstance(page, str) else "",
                picture,
                browser_errors(errors if isinstance(errors, str) else ""),
            )
        finally:
            await form.close()

    @app.get("/campaigns/{name}/story")
    def story(request: Request, name: str, page: int = 1) -> Response:
        with open_campaign(existing_campaign_path(name)) as session:
            story = session.story(max(page, 1), STORY_PAGE_SIZE)
            if story.page > story.pages:
                story = session.story(story.pages, STORY_PAGE_SIZE)
            has_map = session.map_view() is not None
            has_inventory = session.has_inventory
            return render(
                request,
                "story.html",
                name=name,
                story=story,
                summary=session.summary(),
                has_map=has_map,
                has_inventory=has_inventory,
            )

    def storage_refusal(request: Request, name: str, action: str = "") -> Response | None:
        """The page to show when there is too little storage to save a turn, else ``None``."""
        storage = storage_monitor.read()
        if storage is not None and storage.free_percent >= storage_monitor.limits.min_free_percent:
            return None
        error = (
            "The server could not check its free storage. Try again later."
            if storage is None
            else "Server storage is too full to save a new turn. Free up space or "
            "increase the server's storage, then try again."
        )
        return render(
            request,
            "play.html",
            name=name,
            action=action,
            error=error,
            storage=storage,
            status_code=503 if storage is None else 507,
        )

    def after_turn(
        request: Request,
        name: str,
        result: object,
        show: str = "latest-turn",
        fought: dict[str, object] | None = None,
    ) -> Response:
        """Back to the page the turn was sent from. ``fought`` is the 3D fight's: the turn it
        shows already and who acts there."""
        asked = {k: v for k, v in (fought or {}).items() if v not in (None, "")}
        if isinstance(result, Overfull):
            asked["ask"] = 1
        if isinstance(result, TurnView) and result.intent_error == RULES_ERROR_MESSAGE:
            asked["rules_turn"] = result.turn
        elif isinstance(result, TurnView) and result.intent_error:
            asked["intent_turn"] = result.turn
        page = "play" if fought is None else "fight_3d"
        location = request.url_for(page, name=name).path + (f"?{urlencode(asked)}" if asked else "")
        return RedirectResponse(f"{location}#{show}", status_code=303)

    def sent_from(
        shown: str, actor: str
    ) -> tuple[Callable[..., Response], dict[str, object] | None]:
        """The page a press came from, to answer with: the Play page, or the 3D fight, which
        names the turn it shows (D-259)."""
        if not shown.isdigit():
            return play_page, None
        return partial(fight_page, actor=actor), {"since": shown, "actor": actor}

    def already_played(session: CampaignSession, after: str) -> bool:
        """A turn form names the turn its page showed (issue #800). Sent again once a turn
        has been played since, by a retry or a second press, it plays nothing more."""
        return after.isdigit() and int(after) != session.summary().turn

    @app.post("/campaigns/{name}/turn")
    def turn(
        request: Request,
        name: str,
        action: Field = "",
        actor: Field = "",
        after: Field = "",
        anyway: Field = "",
        shown: Field = "",
        csrf: Field = "",
        who: Annotated[list[str], Form()] = [],  # noqa: B006 - FastAPI copies form defaults
        order: Annotated[list[str], Form()] = [],  # noqa: B006
    ) -> Response:
        verify_form(request, csrf)
        page, fought = sent_from(shown, actor)
        path = existing_campaign_path(name)
        if (refusal := storage_refusal(request, name, action)) is not None:
            return refusal
        with open_campaign(path) as session:
            if already_played(session, after):
                return after_turn(request, name, None, fought=fought)  # the turn already played
            if (pc := session.creating()) is not None:  # characters first (#223)
                return RedirectResponse(
                    request.url_for("creator", name=name, pc=pc).path, status_code=303
                )
            if who:  # the Orders drawer: one order per hero, sent as one turn (#181)
                names = {pc: pc_name for pc, pc_name, _ in session.summary().party}
                given = [
                    (pc, " ".join(text.split()))
                    for pc, text in zip(who, order, strict=False)
                    if pc in names and text.strip()
                ]
                if session.in_fight():  # in a fight each hero acts at their card
                    return page(
                        request,
                        name,
                        session,
                        status_code=409,
                        error="Orders are for turns outside a fight.",
                    )
                if not given:
                    return page(
                        request,
                        name,
                        session,
                        status_code=400,
                        error="Write an order for at least one hero.",
                    )
                # The first hero with an order leads; the story labels the turn with them.
                action = "\n".join(f"{names[pc]}: {text}" for pc, text in given)
                actor = given[0][0]
            text = action.strip()
            if (question := question_text(text)) is not None:  # a question to the GM (D-223)
                return ask_gm(request, name, session, action, question, page, fought)
            if not 1 <= len(text) <= 8000:
                return page(
                    request,
                    name,
                    session,
                    action=action,
                    status_code=400,
                    error="Enter an action of up to 8,000 characters.",
                )
            try:
                party = {pc for pc, _, _ in session.summary().party}
                result = session.start_turn(text, actor if actor in party else None, ask=not anyway)
            except TurnWaitingError:
                return page(request, name, session, status_code=409, error=WAITING_MESSAGE)
            except CampaignEndedError as exc:
                return page(request, name, session, status_code=409, error=str(exc))
            except Exception as exc:
                # Provider SDK failures can also cross this request boundary.
                LOG.warning("Turn failed for campaign %s: %s", name, exc)
                return page(
                    request,
                    name,
                    session,
                    action="" if text.startswith(AT_SEA) else action,
                    status_code=503,
                    error="The turn could not be completed. Try again.",
                )
        return after_turn(request, name, result, fought=fought)

    def ask_gm(
        request: Request,
        name: str,
        session: CampaignSession,
        action: str,
        question: str,
        page: Callable[..., Response],
        fought: dict[str, object] | None,
    ) -> Response:
        """Answer a line that starts with "?" outside the story, then show the page it was
        sent from with the answer under the latest turn. Nothing is played or saved (D-223)."""
        if not 1 <= len(question) <= QUESTION_LIMIT:
            return page(
                request,
                name,
                session,
                action=action,
                status_code=400,
                error=f"Write a question of up to {QUESTION_LIMIT:,} characters after the ?.",
            )
        try:
            session.ask(question)
        except CampaignEndedError as exc:
            return page(request, name, session, status_code=409, error=str(exc))
        except Exception as exc:  # provider SDK failures can cross this boundary too
            LOG.warning("Question failed for campaign %s: %s", name, exc)
            return page(
                request,
                name,
                session,
                action=action,
                status_code=503,
                error="The question could not be answered. Try again.",
            )
        return after_turn(request, name, None, "asked", fought)

    @app.post("/campaigns/{name}/undo")
    def undo(
        request: Request, name: str, turn: Field = "", legs: Field = "", csrf: Field = ""
    ) -> Response:
        """Take back the latest turn (D-085), or the last stretch sailed since (D-238).
        ``turn`` and ``legs`` name it, so a second press of the same button can't undo the
        one before it."""
        verify_form(request, csrf)
        path = existing_campaign_path(name)
        with open_campaign(path) as session:
            try:
                session.undo_turn(
                    int(turn) if turn.isdigit() else -1, int(legs) if legs.isdigit() else None
                )
            except TurnWaitingError:
                return play_page(request, name, session, status_code=409, error=WAITING_MESSAGE)
            except LookupError:
                return play_page(
                    request, name, session, status_code=409, error="That is already undone."
                )
        return RedirectResponse(request.url_for("play", name=name).path, status_code=303)

    @app.post("/campaigns/{name}/play-on")
    def play_on(
        request: Request,
        name: str,
        companion: Field = "",
        character: Field = "",
        csrf: Field = "",
    ) -> Response:
        """After every player character died: take over a companion, or start making a new
        character who joins (D-055, issue #406)."""
        verify_form(request, csrf)
        with open_campaign(existing_campaign_path(name)) as session:
            try:
                if companion:
                    session.take_over(companion)
                else:
                    pc = session.start_new_character(character)
                    return RedirectResponse(
                        request.url_for("creator", name=name, pc=pc).path, status_code=303
                    )
            except TurnWaitingError:
                return play_page(request, name, session, status_code=409, error=WAITING_MESSAGE)
            except (LookupError, CreationError) as exc:
                return play_page(request, name, session, status_code=400, error=str(exc))
        return RedirectResponse(request.url_for("play", name=name).path, status_code=303)

    @app.post("/campaigns/{name}/bond")
    def change_bond(
        request: Request,
        name: str,
        pc: Field = "",
        other: Field = "",
        level: Field = "",
        line: Field = "",
        action: Field = "",
        csrf: Field = "",
    ) -> Response:
        """The player sets a bond on the sheet, or asks the AI for a line (D-102)."""
        verify_form(request, csrf)
        with open_campaign(existing_campaign_path(name)) as session:
            try:
                if action == "suggest":
                    line = session.suggest_bond(pc, other)
                session.set_bond(pc, other, level, line)
            except TurnWaitingError:
                return play_page(request, name, session, status_code=409, error=WAITING_MESSAGE)
            except ValueError as exc:
                return play_page(request, name, session, status_code=400, error=str(exc))
        return RedirectResponse(request.url_for("play", name=name).path, status_code=303)

    @app.post("/campaigns/{name}/plot")
    def change_plot(request: Request, name: str, plot: Field = "", csrf: Field = "") -> Response:
        """The player sets how hard the plot pushes (D-277). No turn is played."""
        verify_form(request, csrf)
        with open_campaign(existing_campaign_path(name)) as session:
            try:
                session.set_plot(plot)
            except TurnWaitingError:
                return play_page(request, name, session, status_code=409, error=WAITING_MESSAGE)
            except ValueError as exc:
                return play_page(request, name, session, status_code=400, error=str(exc))
        latest = f"{request.url_for('play', name=name).path}#latest-turn"
        return RedirectResponse(latest, status_code=303)

    @app.post("/campaigns/{name}/pin")
    def pin_job(request: Request, name: str, job: Field = "", csrf: Field = "") -> Response:
        """Pin a job on top of the Jobs drawer, or unpin it (issue #585). No turn is played."""
        verify_form(request, csrf)
        with open_campaign(existing_campaign_path(name)) as session:
            try:
                session.pin_job(job)
            except ValueError as exc:
                return play_page(request, name, session, status_code=400, error=str(exc))
        return RedirectResponse(request.url_for("play", name=name).path + "#jobs", status_code=303)

    @app.post("/campaigns/{name}/press")
    def press(
        request: Request,
        name: str,
        button: Field = "",
        option: Field = "",
        actor: Field = "",
        after: Field = "",
        shown: Field = "",
        csrf: Field = "",
    ) -> Response:
        """Play a turn from a fight panel button; it goes straight to the ruleset (D-035)."""
        verify_form(request, csrf)
        page, fought = sent_from(shown, actor)
        path = existing_campaign_path(name)
        if (refusal := storage_refusal(request, name)) is not None:
            return refusal
        with open_campaign(path) as session:
            if already_played(session, after):
                return after_turn(request, name, None, fought=fought)
            party = {pc for pc, _, _ in session.summary().party}
            before = session.board_view()
            try:
                result = session.press_turn(
                    button, option or None, actor if actor in party else None
                )
            except TurnWaitingError:
                return page(request, name, session, status_code=409, error=WAITING_MESSAGE)
            except CampaignEndedError as exc:
                return page(request, name, session, status_code=409, error=str(exc))
            except IntentError as exc:
                return page(request, name, session, status_code=400, error=str(exc))
            except Exception as exc:
                LOG.warning("Button turn failed for campaign %s: %s", name, exc)
                return page(
                    request,
                    name,
                    session,
                    status_code=503,
                    error="The turn could not be completed. Try again.",
                )
            only_walked = (
                isinstance(result, TurnView)
                and not result.rolls
                and not session.telling_due()
                and _walked(before, session.board_view())
            )
            settled = (
                isinstance(result, TurnView)
                and result.result != ""
                and not session.telling_due()
                and session.turn_of() is None
            )
        # Business settled in a drawer comes back to it, so the next is one press away (D-294).
        show = "fight-board" if only_walked else "rest" if settled else "latest-turn"
        return after_turn(request, name, result, show, fought)

    @app.post("/campaigns/{name}/tell")
    def tell(
        request: Request,
        name: str,
        after: Field = "",
        shown: Field = "",
        actor: Field = "",
        csrf: Field = "",
    ) -> Response:
        """Let the GM tell the fight presses since the last telling (D-253). The play page
        sends this by itself as soon as a telling is due."""
        verify_form(request, csrf)
        page, fought = sent_from(shown, actor)
        path = existing_campaign_path(name)
        if (refusal := storage_refusal(request, name)) is not None:
            return refusal
        with open_campaign(path) as session:
            if already_played(session, after):
                return after_turn(request, name, None, fought=fought)
            try:
                result = session.tell()
            except LookupError:  # told already: show the page
                return after_turn(request, name, None, fought=fought)
            except Exception as exc:
                LOG.warning("Telling failed for campaign %s: %s", name, exc)
                return page(request, name, session, status_code=503, tell_error=TELL_ERROR_MESSAGE)
        return after_turn(request, name, result, fought=fought)

    def inventory_page(
        request: Request,
        name: str,
        session: CampaignSession,
        *,
        hero: str = "",
        item: str = "",
        said: str = "",
        error: str = "",
        status_code: int = 200,
    ) -> Response:
        """One hero's Inventory page (D-250). ``item`` is the thing chosen: a place on the
        body, or the name of a thing in the pack."""
        view = session.inventory()
        if view is None:
            raise HTTPException(404, "These rules have no inventory page.")
        shown = next((h for h in view.heroes if h.id == hero), view.heroes[0])
        worn = [p.id for p in shown.page.body if p.item]
        keys = [*worn, *(i.name for i in shown.page.pack)]
        if item not in keys:  # just put on, it is chosen where it sits now
            item = next((p.id for p in shown.page.body if p.item and p.item.name == item), "")
        chosen = item or next(iter([*worn[-1:], *keys]), "")
        return render(
            request,
            "inventory.html",
            status_code=status_code,
            name=name,
            view=view,
            hero=shown,
            chosen=chosen,
            said=said,
            error=error,
            turn=session.summary().turn,
            layers=layers(shown),
            short=short_names({h.id: h.name for h in view.heroes}),
            portraits=faces(request, name, session),
            has_map=session.map_view() is not None,
            has_inventory=True,
        )

    @app.get("/campaigns/{name}/inventory")
    def inventory(request: Request, name: str, hero: str = "", item: str = "") -> Response:
        with open_campaign(existing_campaign_path(name)) as session:
            if (pc := session.creating()) is not None:  # characters first (#223)
                return RedirectResponse(
                    request.url_for("creator", name=name, pc=pc).path, status_code=303
                )
            said = request.session.pop("moved", "")
            return inventory_page(request, name, session, hero=hero, item=item, said=said)

    @app.post("/campaigns/{name}/inventory")
    def move_gear(
        request: Request,
        name: str,
        hero: Field = "",
        move: Field = "",
        count: Field = "1",
        item: Field = "",
        after: Field = "",
        csrf: Field = "",
    ) -> Response:
        """Do what a button on the Inventory page says. ``move`` is who it is given to, if
        anyone, then ``|`` and the button's id; ``undo|`` and a number takes back the last
        thing moved."""
        verify_form(request, csrf)
        path = existing_campaign_path(name)
        if (refusal := storage_refusal(request, name)) is not None:
            return refusal
        to, _, button = move.partition("|")
        with open_campaign(path) as session:
            if already_played(session, after):
                return after_turn(request, name, None)
            show = partial(inventory_page, request, name, session, hero=hero, item=item)
            try:
                if to == "undo":
                    session.undo_gear(int(button) if button.isdigit() else -1)
                    done: object = "Undone."
                else:
                    number = int(count) if count.isdigit() else 1
                    done = session.move_gear(hero, button, to or None, number)
            except TurnWaitingError:
                return show(status_code=409, error=WAITING_MESSAGE)
            except (CampaignEndedError, LookupError) as exc:
                return show(status_code=409, error=str(exc))
            except IntentError as exc:
                return show(status_code=400, error=f"{str(exc).rstrip('.')}.")
            except Exception as exc:  # in a fight it plays a turn, which can fail
                LOG.warning("Gear turn failed for campaign %s: %s", name, exc)
                return show(status_code=503, error="The turn could not be completed. Try again.")
        if not isinstance(done, str):
            return after_turn(request, name, done)
        request.session["moved"] = done
        where = request.url_for("inventory", name=name).include_query_params(hero=hero, item=item)
        return RedirectResponse(f"{where.path}?{where.query}", status_code=303)

    @app.post("/campaigns/{name}/choose")
    def choose(
        request: Request,
        name: str,
        choice: Field = "",
        option: Field = "",
        text: Field = "",
        shown: Field = "",
        actor: Field = "",
        csrf: Field = "",
    ) -> Response:
        """Go on from a waiting roll with a choice, or with none to take the roll (D-038)."""
        verify_form(request, csrf)
        page, fought = sent_from(shown, actor)
        path = existing_campaign_path(name)
        if (refusal := storage_refusal(request, name)) is not None:
            return refusal
        with open_campaign(path) as session:
            try:
                result = session.choose(choice or None, option or None, text)
            except LookupError:  # nothing waits: show the page
                return after_turn(request, name, None, fought=fought)
            except IntentError:
                return page(request, name, session, status_code=400, error=BAD_PICK_MESSAGE)
            except Exception as exc:
                LOG.warning("Waiting roll failed for campaign %s: %s", name, exc)
                return page(
                    request,
                    name,
                    session,
                    status_code=503,
                    error="The turn could not be completed. Try again.",
                )
        return after_turn(request, name, result, fought=fought)

    return app


def _walked(before: BoardView | None, after: BoardView | None) -> bool:
    """Whether whoever acted now stands on another square and still acts (D-244)."""
    if before is None or after is None:
        return False
    now = {m.id: m.square for m in after.markers if m.current}
    return any(m.current and now.get(m.id, m.square) != m.square for m in before.markers)


def main() -> None:
    try:
        app = create_app()
        port = int(os.environ.get("PORT") or "8000")
    except Exception as exc:
        raise SystemExit(str(exc)) from exc
    # The session's campaign locks coordinate threads within this process.
    uvicorn.run(app, host="0.0.0.0", port=port, workers=1)
