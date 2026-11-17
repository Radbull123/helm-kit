"""The one owner login of this server launch: the first valid code wins, 12 hours at most, and every code works once."""

from __future__ import annotations

import hmac
import math
import secrets
import threading
from typing import Literal

from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.keys import keyed_digest
from harness_control_plane.owner.unlock import CODE_LIFETIME_SECONDS, CodeReading

UnlockResult = Literal["granted", "login-active", "used", "expired", "forged", "malformed"]

LOGIN_MAX_SECONDS = 12 * 60 * 60
SESSION_ID_BYTES = 32
COOKIE_SEPARATOR = "."


class OwnerSession(FrozenModel):
    session_id: str
    created: float


class UnlockOutcome(FrozenModel):
    result: UnlockResult
    session: OwnerSession | None = None


class SessionStore:
    """Codes minted before this launch started count as expired, so the in-memory used-code set is enough across a restart.

    A used code is kept while `UnlockCodes.read` would still accept it: up to and including whole second issued + lifetime.
    """

    def __init__(self, session_key: bytes, started_at: float) -> None:
        self.__session_key = session_key
        self.earliest_issue = math.ceil(started_at)
        self.active: OwnerSession | None = None
        self.used_codes: dict[bytes, int] = {}
        self.lock = threading.Lock()

    def mac_of(self, session_id: str) -> str:
        return keyed_digest(self.__session_key, session_id.encode("ascii")).hex()

    def cookie_value(self, session: OwnerSession) -> str:
        return f"{session.session_id}{COOKIE_SEPARATOR}{self.mac_of(session.session_id)}"

    def live_session(self, now: float) -> OwnerSession | None:
        if self.active is not None and now - self.active.created >= LOGIN_MAX_SECONDS:
            self.active = None
        return self.active

    def unlock(self, reading: CodeReading, now: float) -> UnlockOutcome:
        if reading.verdict != "valid":
            return UnlockOutcome(result=reading.verdict)
        if reading.issued < self.earliest_issue:
            return UnlockOutcome(result="expired")
        with self.lock:
            self.used_codes = {raw: until for raw, until in self.used_codes.items() if until >= int(now)}
            if reading.raw in self.used_codes:
                return UnlockOutcome(result="used")
            self.used_codes[reading.raw] = reading.issued + CODE_LIFETIME_SECONDS
            if self.live_session(now) is not None:
                return UnlockOutcome(result="login-active")
            self.active = OwnerSession(session_id=secrets.token_urlsafe(SESSION_ID_BYTES), created=now)
            return UnlockOutcome(result="granted", session=self.active)

    def find(self, cookie: str, now: float) -> OwnerSession | None:
        session_id, _, mac = cookie.rpartition(COOKIE_SEPARATOR)
        if not session_id or not cookie.isascii() or not hmac.compare_digest(self.mac_of(session_id), mac):
            return None
        with self.lock:
            active = self.live_session(now)
            if active is None or not hmac.compare_digest(active.session_id, session_id):
                return None
            return active

    def end(self, session_id: str) -> None:
        with self.lock:
            if self.active is not None and hmac.compare_digest(self.active.session_id, session_id):
                self.active = None
