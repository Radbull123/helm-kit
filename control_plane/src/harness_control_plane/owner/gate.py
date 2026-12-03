"""OwnerGate: this launch's one owner login, and whether a request may act as the owner. The pages and the API both ask it, so
the two doors share one login, one rate window and one set of spent confirms."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from fastapi import Request, Response

from harness_control_plane.models import FrozenModel
from harness_control_plane.origin import PublicOrigin
from harness_control_plane.owner.attempts import Attempt, AttemptLog, utc_text
from harness_control_plane.owner.forms import CSRF_FIELD, FormRefused, OwnerAction, form_fields
from harness_control_plane.owner.keys import LaunchKeys
from harness_control_plane.owner.refusal import HTTP_BAD_REQUEST, HTTP_CONFLICT, HTTP_FORBIDDEN, REFUSED_PREFIX, OwnerRefused, Refusal
from harness_control_plane.owner.results import KeptResult, ResultStore, SpentConfirms
from harness_control_plane.owner.runner import CliResult
from harness_control_plane.owner.sessions import OwnerSession, SessionStore, UnlockOutcome, UnlockResult
from harness_control_plane.owner.tokens import CONFIRM_SEPARATOR, confirm_is_valid, csrf_matches, csrf_token, issue_confirm
from harness_control_plane.owner.transport import SAME_ORIGIN, TransportCheck
from harness_control_plane.owner.unlock import UnlockCodes

COOKIE_NAME = "cp_owner"
# Where the login cookie goes and how: every path, never to a script, never sent on a cross-site request.
COOKIE_ATTRIBUTES: dict[str, Any] = {"path": "/", "httponly": True, "samesite": "strict"}
ConfirmState = Literal["fresh", "invalid", "spent"]
GRANTED = "granted"
HOST_REFUSED = Refusal(status_code=HTTP_FORBIDDEN, reason="host")
FETCH_SITE_REFUSED = Refusal(status_code=HTTP_FORBIDDEN, reason="fetch site")
# A refused code, named by today's log word, with the status both doors answer it with.
UNLOCK_REFUSALS: dict[UnlockResult, Refusal] = {
    "login-active": Refusal(status_code=HTTP_CONFLICT, reason="login active"),
    "malformed": Refusal(status_code=HTTP_BAD_REQUEST, reason="malformed"),
    "used": Refusal(status_code=HTTP_FORBIDDEN, reason="used"),
    "expired": Refusal(status_code=HTTP_FORBIDDEN, reason="expired"),
    "forged": Refusal(status_code=HTTP_FORBIDDEN, reason="forged"),
}
SESSION_REFUSED = Refusal(status_code=HTTP_FORBIDDEN, reason="session")
CSRF_REFUSED = Refusal(status_code=HTTP_FORBIDDEN, reason="csrf")
FORM_REFUSED = Refusal(status_code=HTTP_BAD_REQUEST, reason="form")
CONFIRM_REFUSED = Refusal(status_code=HTTP_FORBIDDEN, reason="confirm")


class OwnerRequest(FrozenModel):
    session: OwnerSession
    fields: dict[str, str]


class OwnerGate:
    """Holds this launch's login state; every refusal is one attempts-log line and an OwnerRefused each door answers in its own form."""

    def __init__(self, sessions: SessionStore, keys: LaunchKeys, codes: UnlockCodes, log: AttemptLog, clock: Callable[[], float], origin: PublicOrigin) -> None:
        self.sessions = sessions
        self.keys = keys
        self.codes = codes
        self.log = log
        self.clock = clock
        self.origin = origin
        self.transport = TransportCheck(origin)
        self.spent_confirms = SpentConfirms()
        self.results = ResultStore()

    def on_owner_host(self, request: Request) -> bool:
        return request.headers.get("host") == self.origin.owner_host()

    def record(self, request: Request, result: str, **details: object) -> None:
        self.log.append(Attempt(at=utc_text(self.clock()), route=request.url.path, result=result, **details))  # type: ignore[arg-type]

    def refuse(self, request: Request, refusal: Refusal) -> OwnerRefused:
        self.record(request, REFUSED_PREFIX + refusal.reason)
        return OwnerRefused(refusal)

    def check_transport(self, request: Request) -> None:
        """Host, Origin, Sec-Fetch-Site, rate, type and length, all before the body is read."""
        refusal = self.transport.verdict(request.headers, self.clock())
        if refusal is not None:
            raise self.refuse(request, refusal)

    def check_read(self, request: Request) -> None:
        """An owner read: the owner host, then a same-origin fetch; no rate, type or length, since a read has no body and must not
        use up the POST window."""
        if not self.on_owner_host(request):
            raise self.refuse(request, HOST_REFUSED)
        if request.headers.get("sec-fetch-site", SAME_ORIGIN) != SAME_ORIGIN:
            raise self.refuse(request, FETCH_SITE_REFUSED)

    async def read_form(self, request: Request) -> dict[str, str]:
        try:
            return form_fields(await request.body())
        except FormRefused as error:
            raise self.refuse(request, FORM_REFUSED) from error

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
            raise self.refuse(request, SESSION_REFUSED)
        fields = await self.read_form(request)
        if not csrf_matches(self.keys.csrf, session.session_id, fields.get(CSRF_FIELD, "")):
            raise self.refuse(request, CSRF_REFUSED)
        return OwnerRequest(session=session, fields=fields)

    def log_in(self, request: Request, typed_code: str) -> UnlockOutcome:
        """The first valid code wins while no login is active; every outcome is logged."""
        now = self.clock()
        outcome = self.sessions.unlock(self.codes.read(typed_code, now), now)
        refusal = UNLOCK_REFUSALS.get(outcome.result)
        self.record(request, GRANTED if refusal is None else REFUSED_PREFIX + refusal.reason)
        return outcome

    def log_out(self, request: Request, session: OwnerSession) -> None:
        self.sessions.end(session.session_id)
        self.record(request, "locked")

    def cookie_for(self, session: OwnerSession) -> str:
        return self.sessions.cookie_value(session)

    def set_login_cookie(self, response: Response, session: OwnerSession) -> None:
        response.set_cookie(COOKIE_NAME, self.cookie_for(session), **COOKIE_ATTRIBUTES)

    def clear_login_cookie(self, response: Response) -> None:
        response.delete_cookie(COOKIE_NAME, **COOKIE_ATTRIBUTES)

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
