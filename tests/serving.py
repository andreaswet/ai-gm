"""The web app on a port of its own with the fake models, for tests that need a real server: the
browser's (``test_browser.py``) and the desktop program's (``test_program.py``)."""

from __future__ import annotations

import os
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
import uvicorn

from aigm.session import campaign, fake_providers
from aigm.web import create_app

PASSWORD = "browser-check-password"
SEED = int(os.environ.get("AIGM_BROWSER_SEED", "7"))


@contextmanager
def serving(folder: Path) -> Iterator[str]:
    """The web app on ``folder`` as its data directory, and its address."""
    # A fixed campaign seed, so every run plays the same fight (golden rule 3).
    patch = pytest.MonkeyPatch()
    patch.setattr(campaign.secrets, "randbits", lambda _bits: SEED)
    saved = dict(os.environ)
    os.environ.update(
        AIGM_PASSWORD=PASSWORD,
        AIGM_SECRET_KEY="browser-check-key",
        AIGM_DATA_DIR=str(folder),
        AIGM_CONFIG=str(folder / "aigm.toml"),
    )
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    config = uvicorn.Config(
        create_app(providers_factory=fake_providers),
        host="127.0.0.1",
        port=port,
        log_level="warning",
    )
    running = uvicorn.Server(config)
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    for _ in range(100):
        if running.started:
            break
        time.sleep(0.05)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        running.should_exit = True
        thread.join(5)
        os.environ.clear()
        os.environ.update(saved)
        patch.undo()
