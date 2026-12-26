"""What the desktop program is told in place of a page (D-394).

The program asks for the same addresses as a browser and posts the same forms, but accepts only
JSON. It is then told what the page would have shown, and it decides nothing itself. A page
without an entry in :data:`PAGES` has no screen in the program yet; it comes as HTML, and the
program offers to open it in the browser."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from fastapi import Request

JSON = dict[str, Any]
ACCEPTS = "application/json"


def _login(shown: Mapping[str, Any]) -> JSON:
    return {}


def _campaigns(shown: Mapping[str, Any]) -> JSON:
    return {
        "campaigns": [
            {"name": name, "title": name.replace("-", " "), "note": note}
            for name, note in shown["campaigns"]
        ]
    }


PAGES: dict[str, Callable[[Mapping[str, Any]], JSON]] = {
    "login.html": _login,
    "campaigns.html": _campaigns,
}


def told(request: Request, template: str, shown: Mapping[str, Any]) -> JSON | None:
    """The page as the program needs it, or ``None`` when a browser asks or it has no screen."""
    if request.headers.get("accept") != ACCEPTS or template not in PAGES:
        return None
    return {
        "page": template.removesuffix(".html"),
        "csrf": request.session.get("csrf", ""),
        "error": shown.get("error") or "",
        **PAGES[template](shown),
    }
