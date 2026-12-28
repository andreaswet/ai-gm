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
        return self._check(
            hmac.compare_digest(self._password, submitted.encode(errors="replace")), forgive=True
        )

    def check_key(self, known: bool) -> bool:
        """Count a player's key (D-410) against the same budget. A good key forgives no wrong
        passwords, or a player could guess the owner's password without end."""
        return self._check(known, forgive=False)

    def _check(self, valid: bool, forgive: bool) -> bool:
        # One shared budget for everybody, independent of proxy headers.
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
            if valid:
                if forgive:
                    self._failures.clear()
                return True
            self._failures.append(now)
            return False
