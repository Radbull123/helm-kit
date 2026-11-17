"""OwnerGate: the transport checks every owner POST passes, then the session and CSRF checks a write passes."""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable
from typing import Literal

from fastapi import HTTPException, Request

from harness_control_plane.contract import PAGE_SECURITY_HEADERS
from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.attempts import Attempt, AttemptLog, utc_text
from harness_control_plane.owner.forms import CSRF_FIELD, FormRefused, OwnerAction, form_fields
from harness_control_plane.owner.keys import OWNER_HOST_NAME, LaunchKeys
from harness_control_plane.owner.results import KeptResult, ResultStore, SpentConfirms
from harness_control_plane.owner.runner import CliResult
from harness_control_plane.owner.sessions import OwnerSession, SessionStore, UnlockOutcome, UnlockResult
from harness_control_plane.owner.tokens import CONFIRM_SEPARATOR, confirm_is_valid, csrf_matches, csrf_token, issue_confirm
from harness_control_plane.owner.unlock import UnlockCodes

COOKIE_NAME = "cp_owner"
FORM_TYPE = "application/x-www-form-urlencoded"
SAME_ORIGIN = "same-origin"
MAX_BODY_BYTES = 8192
WRITES_PER_MINUTE = 20
RATE_WINDOW_SECONDS = 60
HTTP_BAD_REQUEST = 400
HTTP_FORBIDDEN = 403
HTTP_LENGTH_REQUIRED = 411
HTTP_TOO_LARGE = 413
HTTP_UNSUPPORTED_TYPE = 415
HTTP_TOO_MANY = 429
ConfirmState = Literal["fresh", "invalid", "spent"]
UNLOCK_LOG_RESULT: dict[UnlockResult, str] = {"granted": "granted", "login-active": "refused: login active", "malformed": "refused: malformed",
                                              "used": "refused: used", "expired": "refused: expired", "forged": "refused: forged"}


class RateLimiter:
    """At most `limit` owner POSTs in any window of `window_seconds`, counted per server launch."""

    def __init__(self, limit: int = WRITES_PER_MINUTE, window_seconds: float = RATE_WINDOW_SECONDS) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self.seen: deque[float] = deque()
        self.lock = threading.Lock()

    def allow(self, now: float) -> bool:
        with self.lock:
            while self.seen and now - self.seen[0] >= self.window_seconds:
                self.seen.popleft()
            if len(self.seen) >= self.limit:
                return False
            self.seen.append(now)
            return True


class OwnerRequest(FrozenModel):
    session: OwnerSession
    fields: dict[str, str]


def server_port(request: Request) -> int | None:
    server = request.scope.get("server")
    return server[1] if server else None


class OwnerGate:
    """Holds this launch's login state; refuses with the security headers and one attempts-log line per refusal."""

    def __init__(self, sessions: SessionStore, keys: LaunchKeys, codes: UnlockCodes, log: AttemptLog, clock: Callable[[], float], limiter: RateLimiter | None = None) -> None:
        self.sessions = sessions
        self.keys = keys
        self.codes = codes
        self.log = log
        self.clock = clock
        self.limiter = limiter or RateLimiter()
        self.spent_confirms = SpentConfirms()
        self.results = ResultStore()

    def owner_origin(self, request: Request) -> str:
        return f"http://{OWNER_HOST_NAME}:{server_port(request)}"

    def on_owner_host(self, request: Request) -> bool:
        return request.headers.get("host") == f"{OWNER_HOST_NAME}:{server_port(request)}"

    def record(self, request: Request, result: str, **details: object) -> None:
        self.log.append(Attempt(at=utc_text(self.clock()), route=request.url.path, result=result, **details))  # type: ignore[arg-type]

    def refuse(self, request: Request, status_code: int, reason: str) -> HTTPException:
        self.record(request, f"refused: {reason}")
        return HTTPException(status_code=status_code, detail=f"refused: {reason}", headers=PAGE_SECURITY_HEADERS)

    def check_transport(self, request: Request) -> None:
        """Host, Origin, Sec-Fetch-Site, rate, type and length, all before the body is read."""
        if not self.on_owner_host(request):
            raise self.refuse(request, HTTP_FORBIDDEN, "host")
        if request.headers.get("origin") != self.owner_origin(request):
            raise self.refuse(request, HTTP_FORBIDDEN, "origin")
        if request.headers.get("sec-fetch-site", SAME_ORIGIN) != SAME_ORIGIN:
            raise self.refuse(request, HTTP_FORBIDDEN, "fetch site")
        if not self.limiter.allow(self.clock()):
            raise self.refuse(request, HTTP_TOO_MANY, "rate limit")
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != FORM_TYPE:
            raise self.refuse(request, HTTP_UNSUPPORTED_TYPE, "content type")
        declared_length = request.headers.get("content-length", "")
        if not declared_length.isdigit():
            raise self.refuse(request, HTTP_LENGTH_REQUIRED, "length required")
        if int(declared_length) > MAX_BODY_BYTES:
            raise self.refuse(request, HTTP_TOO_LARGE, "too large")

    async def read_form(self, request: Request) -> dict[str, str]:
        try:
            return form_fields(await request.body())
        except FormRefused as error:
            raise self.refuse(request, HTTP_BAD_REQUEST, "form") from error

    def session_of(self, request: Request) -> OwnerSession | None:
        cookie = request.cookies.get(COOKIE_NAME, "")
        return self.sessions.find(cookie, self.clock()) if cookie and self.on_owner_host(request) else None

    async def admit_unlock(self, request: Request) -> dict[str, str]:
        """The one owner POST without a session: the transport checks and the strictly parsed form."""
        self.check_transport(request)
        return await self.read_form(request)

    async def admit(self, request: Request) -> OwnerRequest:
        """A write: the transport checks, the session cookie, then the CSRF field bound to that session."""
        self.check_transport(request)
        session = self.session_of(request)
        if session is None:
            raise self.refuse(request, HTTP_FORBIDDEN, "session")
        fields = await self.read_form(request)
        if not csrf_matches(self.keys.csrf, session.session_id, fields.get(CSRF_FIELD, "")):
            raise self.refuse(request, HTTP_FORBIDDEN, "csrf")
        return OwnerRequest(session=session, fields=fields)

    def log_in(self, request: Request, typed_code: str) -> UnlockOutcome:
        """The first valid code wins while no login is active; every outcome is logged."""
        now = self.clock()
        outcome = self.sessions.unlock(self.codes.read(typed_code, now), now)
        self.record(request, UNLOCK_LOG_RESULT[outcome.result])
        return outcome

    def log_out(self, request: Request, session: OwnerSession) -> None:
        self.sessions.end(session.session_id)
        self.record(request, "locked")

    def cookie_for(self, session: OwnerSession) -> str:
        return self.sessions.cookie_value(session)

    def csrf_for(self, session: OwnerSession) -> str:
        return csrf_token(self.keys.csrf, session.session_id)

    def confirm_for(self, session: OwnerSession, action: OwnerAction, preview_digest: str) -> str:
        return issue_confirm(self.keys.confirm, session.session_id, action, preview_digest, self.clock())

    def take_confirm(self, session: OwnerSession, action: OwnerAction, token: str) -> ConfirmState:
        """The write repeats, word for word and within 10 minutes, the action this session previewed, and its token is spent once."""
        if not confirm_is_valid(self.keys.confirm, session.session_id, action, token, self.clock()):
            return "invalid"
        return "fresh" if self.spent_confirms.spend(token.rpartition(CONFIRM_SEPARATOR)[2], self.clock()) else "spent"

    def keep_result(self, session: OwnerSession, action: OwnerAction, result: CliResult) -> str:
        return self.results.keep(session.session_id, action, result, self.clock())

    def kept_result(self, request: Request, result_id: str) -> KeptResult | None:
        session = self.session_of(request)
        return None if session is None else self.results.find(result_id, session.session_id, self.clock())
