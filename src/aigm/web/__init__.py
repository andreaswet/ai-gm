"""Password-protected browser front end over the campaign session API."""

import hmac
import logging
import os
import re
import secrets
import sqlite3
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from math import ceil
from pathlib import Path
from threading import Lock
from typing import Annotated, BinaryIO

import uvicorn
from fastapi import FastAPI, Form, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from python_multipart.exceptions import MultipartParseError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.formparsers import MultiPartException
from starlette.middleware.sessions import SessionMiddleware
from starlette.types import Message

from aigm.registry import available
from aigm.session import (
    INTENT_ERROR_MESSAGE,
    MAX_PARTY,
    RULES_ERROR_MESSAGE,
    SETTING_UPLOAD_LIMIT,
    WAITING_MESSAGE,
    CampaignBusyError,
    CampaignEndedError,
    CampaignSession,
    IntentError,
    OldCampaignError,
    ProvidersFactory,
    RulesPackError,
    SettingPackError,
    SettingUploadNoSpace,
    SettingUploadTooLarge,
    TurnView,
    TurnWaitingError,
    campaign_access,
    config_path,
    data_directory,
    delete_campaign,
    install_setting_archive,
    list_rules_packs,
    list_settings,
    live_providers,
)

from .auth import COOKIE_NAME, SESSION_SECONDS, Auth
from .markup import narration_blocks
from .storage import StorageLimits, StorageMonitor, storage_entries

ASSETS = Path(__file__).parent
PUBLIC_PATHS = frozenset(
    {
        "/login",
        "/healthz",
        "/static/theme.css",
        "/static/fonts/CormorantGaramond.woff2",
        "/static/fonts/CormorantGaramond-Italic.woff2",
        "/static/fonts/SourceSerif4.woff2",
        "/static/fonts/SourceSerif4-Italic.woff2",
    }
)
CAMPAIGN_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
RECENT_TURNS = 3
"""Turns shown on the play page; the rest are on the story page."""
STORY_PAGE_SIZE = 50
TESTING_COOKIE = "aigm_testing"
"""Browser cookie for testing mode (D-020): display only, for every campaign."""
TESTING_SECONDS = 365 * 24 * 60 * 60
LOG = logging.getLogger(__name__)
Field = Annotated[str, Form()]
SETTING_FORM_LIMIT = SETTING_UPLOAD_LIMIT + 64 * 1024  # Multipart framing and CSRF field.
BAD_PICK_MESSAGE = "Pick one of the options and write a short answer, then try again."


def create_app(*, providers_factory: ProvidersFactory | None = None) -> FastAPI:
    password = os.environ.get("AIGM_PASSWORD")
    secret_key = os.environ.get("AIGM_SECRET_KEY")
    if not password or not secret_key:
        raise RuntimeError("Set both AIGM_PASSWORD and AIGM_SECRET_KEY before starting aigm-web.")
    auth = Auth(password)
    data_dir = data_directory()
    data_dir.mkdir(parents=True, exist_ok=True)
    config = config_path()
    storage_monitor = StorageMonitor(data_dir, StorageLimits.load(config))
    setting_upload_lock = Lock()
    factory = providers_factory
    if factory is None:
        providers = live_providers(config)
        factory = lambda _text: providers  # noqa: E731

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    templates = Jinja2Templates(directory=ASSETS / "templates")
    templates.env.filters["narration_blocks"] = narration_blocks
    app.mount("/static", StaticFiles(directory=ASSETS / "static"), name="static")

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
        if path.startswith("/static/") and response.status_code in (200, 206, 304):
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

    def campaign_list(
        request: Request,
        *,
        error: str = "",
        upload_errors: tuple[str, ...] = (),
        status_code: int = 200,
    ) -> Response:
        files, folders = storage_entries(data_dir)
        sizes = {
            path.stem: size
            for path, size in files.items()
            if path.suffix == ".sqlite3" and CAMPAIGN_NAME.fullmatch(path.stem)
        }
        settings, setting_errors = list_settings(data_dir)
        return render(
            request,
            "campaigns.html",
            campaign_sizes=dict(sorted(sizes.items())),
            folder_sizes=folders,
            rulesets=available(),
            rules_packs=list_rules_packs(data_dir),
            settings=settings,
            setting_errors=setting_errors,
            upload_errors=upload_errors,
            error=error,
            status_code=status_code,
        )

    @app.post("/settings/upload")
    async def upload_setting(request: Request) -> Response:
        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await request.receive()
            received += len(message.get("body", b""))
            if received > SETTING_FORM_LIMIT:
                # The multipart parser closes its temporary files on this error.
                raise MultiPartException("The ZIP must be 20 MB or smaller.")
            return message

        bounded = Request(request.scope, receive=limited_receive)
        try:
            form = await bounded.form(max_files=1, max_fields=1)
        except (StarletteHTTPException, MultiPartException, MultipartParseError):
            too_large = received > SETTING_FORM_LIMIT
            problem = "The ZIP must be 20 MB or smaller." if too_large else "Invalid upload form."
            return await run_in_threadpool(
                campaign_list,
                request,
                upload_errors=(problem,),
                status_code=413 if too_large else 400,
            )
        try:
            token = form.get("csrf")
            verify_form(request, token if isinstance(token, str) else "")
            upload = form.get("pack")
            if not isinstance(upload, UploadFile) or not upload.filename:
                return await run_in_threadpool(
                    campaign_list, request, upload_errors=("Choose a ZIP file.",), status_code=400
                )
            return await run_in_threadpool(save_setting, request, upload.file)
        finally:
            await form.close()

    def save_setting(request: Request, source: BinaryIO) -> Response:
        try:
            with setting_upload_lock:
                storage = storage_monitor.read()
                if storage is None:
                    return campaign_list(
                        request,
                        upload_errors=("The server could not check its free storage.",),
                        status_code=503,
                    )
                reserve = ceil(
                    (storage.used_bytes + storage.free_bytes)
                    * storage_monitor.limits.min_free_percent
                    / 100
                )
                available = storage.free_bytes - reserve
                if available < 0:
                    raise SettingUploadNoSpace(
                        "Server storage is too full to install this setting."
                    )
                install_setting_archive(source, data_dir, available_bytes=available)
        except SettingUploadTooLarge as exc:
            return campaign_list(request, upload_errors=exc.problems, status_code=413)
        except SettingPackError as exc:
            return campaign_list(request, upload_errors=exc.problems, status_code=400)
        except SettingUploadNoSpace as exc:
            return campaign_list(request, upload_errors=(str(exc),), status_code=507)
        except OSError:
            LOG.exception("Could not install setting pack")
            return campaign_list(
                request, upload_errors=("Could not install the setting pack.",), status_code=500
            )
        return RedirectResponse(
            request.url_for("campaigns").path + "#settings-heading", status_code=303
        )

    @app.post("/campaigns")
    def create(
        request: Request,
        name: Field = "",
        ruleset: Field = "",
        character: Field = "",
        setting: Field = "",
        rules: Field = "",
        csrf: Field = "",
    ) -> Response:
        verify_form(request, csrf)
        try:
            path = campaign_path(name)
        except HTTPException as exc:
            return campaign_list(request, error=exc.detail, status_code=exc.status_code)
        names = [part.strip() for part in character.split(",") if part.strip()]
        if (
            ruleset not in available()
            or not 1 <= len(names) <= MAX_PARTY
            or any(len(n) > 100 for n in names)
        ):
            return campaign_list(
                request,
                error=f"Choose a ruleset and enter 1 to {MAX_PARTY} character names.",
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
            )
        except (SettingPackError, RulesPackError) as exc:
            return campaign_list(request, error=str(exc), status_code=400)
        except FileExistsError:
            return campaign_list(request, error="That campaign already exists.", status_code=409)
        except (OSError, sqlite3.Error):
            LOG.exception("Could not create campaign %s", name)
            return campaign_list(request, error="Could not create the campaign.", status_code=500)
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
        return RedirectResponse(request.url_for("campaigns").path, status_code=303)

    @contextmanager
    def open_campaign(path: Path) -> Iterator[CampaignSession]:
        with campaign_access(path):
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

    def play_page(
        request: Request,
        name: str,
        session: CampaignSession,
        *,
        status_code: int = 200,
        error: str = "",
        action: str = "",
        intent_turn: int | None = None,
        rules_turn: int | None = None,
    ) -> Response:
        summary = session.summary()
        # The fight panel's buttons are for one party member, chosen with ?actor= .
        party_ids = [pc for pc, _, _ in summary.party]
        panel_actor = session.turn_of() or request.query_params.get("actor")  # D-044
        if panel_actor not in party_ids:
            panel_actor = party_ids[0] if party_ids else None
        history = session.history(limit=RECENT_TURNS)
        latest = history[-1] if history else None
        notice = ""
        if latest and latest.turn == rules_turn:
            notice = RULES_ERROR_MESSAGE
        elif latest and latest.turn == intent_turn:
            notice = INTENT_ERROR_MESSAGE
        scene = session.scene_snapshot()
        return render(
            request,
            "play.html",
            name=name,
            summary=summary,
            history=history,
            waiting=session.waiting(),
            ended=session.ended,
            panel=session.panel(panel_actor),
            panel_actor=panel_actor,
            turn_of=session.turn_of(),
            latest=latest,
            usage=session.usage(),
            narrator=session.narrator_input(),
            scene=scene,
            scene_now=scene.display(),
            has_map=session.setting is not None and session.setting.picture is not None,
            error=error,
            action=action,
            status_code=status_code,
            intent_error=notice,
        )

    @app.post("/testing-mode")
    def testing_mode(
        request: Request, enabled: Field = "", name: Field = "", csrf: Field = ""
    ) -> Response:
        """Show or hide the play page's diagnostics. Changes nothing but display. See D-020."""
        verify_form(request, csrf)
        if CAMPAIGN_NAME.fullmatch(name):
            location = request.url_for("play", name=name).path
        else:
            location = request.url_for("campaigns").path
        response = RedirectResponse(location, status_code=303)
        if enabled == "on":
            response.set_cookie(
                TESTING_COOKIE,
                "on",
                max_age=TESTING_SECONDS,
                secure=True,
                httponly=True,
                samesite="lax",
            )
        else:
            response.delete_cookie(TESTING_COOKIE, secure=True, httponly=True, samesite="lax")
        return response

    @app.get("/campaigns/{name}")
    def play(
        request: Request, name: str, intent_turn: int | None = None, rules_turn: int | None = None
    ) -> Response:
        with open_campaign(existing_campaign_path(name)) as session:
            return play_page(request, name, session, intent_turn=intent_turn, rules_turn=rules_turn)

    @app.get("/campaigns/{name}/map")
    def campaign_map(request: Request, name: str) -> Response:
        with open_campaign(existing_campaign_path(name)) as session:
            view = session.map_view()
        if view is None:
            raise HTTPException(404, "This campaign has no map.")
        return render(request, "map.html", name=name, campaign_map=view, active_tab="map")

    @app.get("/campaigns/{name}/map/picture")
    def map_picture(name: str) -> Response:
        with open_campaign(existing_campaign_path(name)) as session:
            picture = session.setting.read_picture() if session.setting is not None else None
        if picture is None:
            raise HTTPException(404, "This campaign has no map picture.")
        data, media_type = picture
        return Response(data, media_type=media_type, headers={"X-Content-Type-Options": "nosniff"})

    @app.get("/campaigns/{name}/story")
    def story(request: Request, name: str, page: int = 1) -> Response:
        with open_campaign(existing_campaign_path(name)) as session:
            story = session.story(max(page, 1), STORY_PAGE_SIZE)
            if story.page > story.pages:
                story = session.story(story.pages, STORY_PAGE_SIZE)
            return render(request, "story.html", name=name, story=story, summary=session.summary())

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

    def after_turn(request: Request, name: str, result: object) -> Response:
        location = request.url_for("play", name=name).path
        if isinstance(result, TurnView) and result.intent_error == RULES_ERROR_MESSAGE:
            location += f"?rules_turn={result.turn}"
        elif isinstance(result, TurnView) and result.intent_error:
            location += f"?intent_turn={result.turn}"
        return RedirectResponse(f"{location}#latest-turn", status_code=303)

    @app.post("/campaigns/{name}/turn")
    def turn(
        request: Request, name: str, action: Field = "", actor: Field = "", csrf: Field = ""
    ) -> Response:
        verify_form(request, csrf)
        path = existing_campaign_path(name)
        if (refusal := storage_refusal(request, name, action)) is not None:
            return refusal
        with open_campaign(path) as session:
            text = action.strip()
            if not 1 <= len(text) <= 8000:
                return play_page(
                    request,
                    name,
                    session,
                    action=action,
                    status_code=400,
                    error="Enter an action of up to 8,000 characters.",
                )
            try:
                party = {pc for pc, _, _ in session.summary().party}
                result = session.start_turn(text, actor if actor in party else None)
            except TurnWaitingError:
                return play_page(request, name, session, status_code=409, error=WAITING_MESSAGE)
            except CampaignEndedError as exc:
                return play_page(request, name, session, status_code=409, error=str(exc))
            except Exception as exc:
                # Provider SDK failures can also cross this request boundary.
                LOG.warning("Turn failed for campaign %s: %s", name, exc)
                return play_page(
                    request,
                    name,
                    session,
                    action=action,
                    status_code=503,
                    error="The turn could not be completed. Try again.",
                )
        return after_turn(request, name, result)

    @app.post("/campaigns/{name}/press")
    def press(
        request: Request,
        name: str,
        button: Field = "",
        option: Field = "",
        actor: Field = "",
        csrf: Field = "",
    ) -> Response:
        """Play a turn from a fight panel button; it goes straight to the ruleset (D-035)."""
        verify_form(request, csrf)
        path = existing_campaign_path(name)
        if (refusal := storage_refusal(request, name)) is not None:
            return refusal
        with open_campaign(path) as session:
            party = {pc for pc, _, _ in session.summary().party}
            try:
                result = session.press_turn(
                    button, option or None, actor if actor in party else None
                )
            except TurnWaitingError:
                return play_page(request, name, session, status_code=409, error=WAITING_MESSAGE)
            except CampaignEndedError as exc:
                return play_page(request, name, session, status_code=409, error=str(exc))
            except IntentError as exc:
                return play_page(request, name, session, status_code=400, error=str(exc))
            except Exception as exc:
                LOG.warning("Button turn failed for campaign %s: %s", name, exc)
                return play_page(
                    request,
                    name,
                    session,
                    status_code=503,
                    error="The turn could not be completed. Try again.",
                )
        return after_turn(request, name, result)

    @app.post("/campaigns/{name}/choose")
    def choose(
        request: Request,
        name: str,
        choice: Field = "",
        option: Field = "",
        text: Field = "",
        csrf: Field = "",
    ) -> Response:
        """Go on from a waiting roll with a choice, or with none to take the roll (D-038)."""
        verify_form(request, csrf)
        path = existing_campaign_path(name)
        if (refusal := storage_refusal(request, name)) is not None:
            return refusal
        with open_campaign(path) as session:
            try:
                result = session.choose(choice or None, option or None, text)
            except LookupError:
                return after_turn(request, name, None)  # nothing waits: show the page
            except IntentError:
                return play_page(request, name, session, status_code=400, error=BAD_PICK_MESSAGE)
            except Exception as exc:
                LOG.warning("Waiting roll failed for campaign %s: %s", name, exc)
                return play_page(
                    request,
                    name,
                    session,
                    status_code=503,
                    error="The turn could not be completed. Try again.",
                )
        return after_turn(request, name, result)

    return app


def main() -> None:
    try:
        app = create_app()
        port = int(os.environ.get("PORT") or "8000")
    except Exception as exc:
        raise SystemExit(str(exc)) from exc
    # The session's campaign locks coordinate threads within this process.
    uvicorn.run(app, host="0.0.0.0", port=port, workers=1)
