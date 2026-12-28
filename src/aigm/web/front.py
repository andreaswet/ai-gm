"""Handing out the new front end (D-419): built files, and each game's own look.

``npm run build`` in ``front/`` makes the files. Without them the rest of the server works."""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from aigm.registry import available, look_folder

HOME = "/play"
BUILT = Path(__file__).parent / "front"
# Words from the AI are shown here, so only the server's own files may run or load.
RULES = (
    "default-src 'self'; img-src 'self' data: blob:; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)


def is_front(path: str) -> bool:
    return path == HOME or path.startswith(HOME + "/")


def front_headers(path: str, status: int) -> dict[str, str]:
    # A built file's name changes with its content; the page and the looks are asked for again.
    kept = path.startswith(f"{HOME}/assets/") and status in (200, 206, 304)
    return {
        "Cache-Control": "private, max-age=31536000, immutable" if kept else "no-cache",
        "Content-Security-Policy": RULES,
        "X-Content-Type-Options": "nosniff",
    }


def mount_front(app: FastAPI) -> None:
    @app.get(HOME)
    @app.get(HOME + "/")
    def front() -> Response:
        page = BUILT / "index.html"
        if not page.is_file():
            raise HTTPException(404, "The new screens aren't built. Run npm run build in front/.")
        return FileResponse(page)

    for game in available():
        if (folder := look_folder(game)) is not None:
            app.mount(f"{HOME}/look/{game}", StaticFiles(directory=folder))
        else:  # it wears the platform's own look
            app.get(f"{HOME}/look/{game}/look.css")(lambda: Response(media_type="text/css"))
    app.mount(f"{HOME}/assets", StaticFiles(directory=BUILT / "assets", check_dir=False))
