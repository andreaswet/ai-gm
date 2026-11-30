"""Signed browser sessions and failed-login throttling."""

import hmac
import time
from collections import deque
from threading import Lock

from fastapi import HTTPException

COOKIE_NAME = "aigm_session"
SESSION_SECONDS = 12 * 60 * 60
MAX_FAILURES = 5
FAILURE_WINDOW = 60


class Auth:
    def __init__(self, password: str) -> None:
        self._password = password.encode()
        self._failures: deque[float] = deque()
        self._lock = Lock()

    def check_password(self, submitted: str) -> bool:
        # One shared budget for this single-user app, independent of proxy headers.
        with self._lock:
            now = time.monotonic()
            while self._failures and self._failures[0] <= now - FAILURE_WINDOW:
                self._failures.popleft()
            if len(self._failures) >= MAX_FAILURES:
                raise HTTPException(
                    429,
                    "Too many login attempts. Try again in a minute.",
                    headers={"Retry-After": str(FAILURE_WINDOW)},
                )
            if hmac.compare_digest(self._password, submitted.encode()):
                self._failures.clear()
                return True
            self._failures.append(now)
            return False
