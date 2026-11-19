"""OwnerDesk: this launch's one owner login and every owner write, each attempt leaving one attempts-log line. It knows no HTTP
beyond the status a refusal carries, so the routes stay a thin mapping and the rules have one home."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Literal, TypeVar

from harness_control_plane.models import FrozenModel
from harness_control_plane.origin import PublicOrigin
from harness_control_plane.owner.attempts import Attempt, AttemptLog, utc_text
from harness_control_plane.owner.forms import CSRF_FIELD, FormRefused, OwnerAction, OwnerForm, form_fields, owner_form, unlock_code
from harness_control_plane.owner.keys import LaunchKeys
from harness_control_plane.owner.runner import CliResult, OwnerRunner
from harness_control_plane.owner.sessions import OwnerSession, SessionStore, UnlockResult
from harness_control_plane.owner.spent_confirms import SpentConfirms
from harness_control_plane.owner.tokens import CONFIRM_SEPARATOR, confirm_is_valid, csrf_matches, csrf_token, issue_confirm
from harness_control_plane.owner.refusal import HTTP_BAD_REQUEST, HTTP_CONFLICT, REFUSED_PREFIX, OwnerRefused, Refusal
from harness_control_plane.owner.transport import HTTP_FORBIDDEN, TransportCheck
from harness_control_plane.owner.unlock import UnlockCodes

ConfirmState = Literal["fresh", "invalid", "spent"]
ParsedIn = TypeVar("ParsedIn")
Parsed = TypeVar("Parsed")
REASON_LIMIT = 200
GRANTED = "granted"
LOCKED = "locked"
FORM_REFUSAL = Refusal(status_code=HTTP_BAD_REQUEST, reason="form")
SESSION_REFUSAL = Refusal(status_code=HTTP_FORBIDDEN, reason="session")
CSRF_REFUSAL = Refusal(status_code=HTTP_FORBIDDEN, reason="csrf")
CONFIRM_REFUSAL = Refusal(status_code=HTTP_FORBIDDEN, reason="confirm")
CONFIRM_SPENT = Refusal(status_code=HTTP_CONFLICT, reason="confirm spent")
# A code that starts no login, and the status and reason the owner is told (I6).
UNLOCK_OUTCOME_REFUSALS: dict[UnlockResult, Refusal] = {
    "login-active": Refusal(status_code=HTTP_CONFLICT, reason="login active"),
    "malformed": Refusal(status_code=HTTP_BAD_REQUEST, reason="malformed"),
    "used": Refusal(status_code=HTTP_FORBIDDEN, reason="used"),
    "expired": Refusal(status_code=HTTP_FORBIDDEN, reason="expired"),
    "forged": Refusal(status_code=HTTP_FORBIDDEN, reason="forged"),
}


class OwnerRequest(FrozenModel):
    session: OwnerSession
    fields: dict[str, str]


class PreviewOutcome(FrozenModel):
    action: OwnerAction
    result: CliResult
    confirm: str


class OwnerDesk:
    """Login, preview, write and lock for the one owner of this launch; `route` names the attempt in its log line."""

    def __init__(self, sessions: SessionStore, keys: LaunchKeys, codes: UnlockCodes, log: AttemptLog, origin: PublicOrigin,
                 transport: TransportCheck, runner: OwnerRunner, clock: Callable[[], float]) -> None:
        self.sessions = sessions
        self.keys = keys
        self.codes = codes
        self.log = log
        self.origin = origin
        self.transport = transport
        self.runner = runner
        self.clock = clock
        self.spent_confirms = SpentConfirms()

    def cookie_name(self) -> str:
        return self.origin.cookie_name()

    def record(self, route: str, result: str, action: OwnerAction | None = None, commits: list[str] | None = None) -> None:
        about = {"kind": action.kind, "id": action.target_id, "rec_tag": action.rec_tag} if action is not None else {}
        self.log.append(Attempt(at=utc_text(self.clock()), route=route, result=result, commits=commits or [], **about))

    def refused(self, route: str, refusal: Refusal, action: OwnerAction | None = None) -> OwnerRefused:
        self.record(route, f"{REFUSED_PREFIX}{refusal.reason}", action)
        return OwnerRefused(refusal)

    def check_transport(self, route: str, headers: Mapping[str, str]) -> None:
        refusal = self.transport.verdict(headers, self.clock())
        if refusal is not None:
            raise self.refused(route, refusal)

    def session(self, cookie: str, host: str) -> OwnerSession | None:
        """A login is read only from its cookie, and only on the owner host (I3)."""
        return self.sessions.find(cookie, self.clock()) if cookie and host == self.origin.owner_host() else None

    def parsed(self, route: str, parse: Callable[[ParsedIn], Parsed], value: ParsedIn) -> Parsed:
        """What `parse` reads from `value`; a form it refuses is a 400 with the attempt's log line."""
        try:
            return parse(value)
        except FormRefused as error:
            raise self.refused(route, FORM_REFUSAL) from error

    def read_form(self, route: str, body: bytes) -> dict[str, str]:
        return self.parsed(route, form_fields, body)

    def logged_in(self, route: str, session: OwnerSession | None) -> OwnerSession:
        """The session a write needs, asked before its body is read."""
        if session is None:
            raise self.refused(route, SESSION_REFUSAL)
        return session

    def admit(self, route: str, session: OwnerSession, body: bytes) -> OwnerRequest:
        """A write's strictly parsed form, then the CSRF token bound to the session `logged_in` found (I8)."""
        fields = self.read_form(route, body)
        if not csrf_matches(self.keys.csrf, session.session_id, fields.get(CSRF_FIELD, "")):
            raise self.refused(route, CSRF_REFUSAL)
        return OwnerRequest(session=session, fields=fields)

    def typed_code(self, route: str, body: bytes) -> str:
        return self.parsed(route, unlock_code, self.read_form(route, body))

    def log_in(self, route: str, typed_code: str) -> OwnerSession:
        """The first valid code wins while no login is active; every outcome is logged."""
        now = self.clock()
        outcome = self.sessions.unlock(self.codes.read(typed_code, now), now)
        if outcome.session is None:
            raise self.refused(route, UNLOCK_OUTCOME_REFUSALS[outcome.result])
        self.record(route, GRANTED)
        return outcome.session

    def lock(self, route: str, session: OwnerSession) -> None:
        self.sessions.end(session.session_id)
        self.record(route, LOCKED)

    def csrf_for(self, session: OwnerSession) -> str:
        return csrf_token(self.keys.csrf, session.session_id)

    def cookie_for(self, session: OwnerSession) -> str:
        return self.sessions.cookie_value(session)

    def action_form(self, route: str, owner: OwnerRequest) -> OwnerForm:
        return self.parsed(route, owner_form, owner.fields)

    def record_result(self, route: str, action: OwnerAction, result: CliResult) -> None:
        outcome = f"{REFUSED_PREFIX}{result.reason[:REASON_LIMIT]}" if result.status == "refused" else result.status
        self.record(route, outcome, action, result.commits)

    def preview(self, route: str, owner: OwnerRequest) -> PreviewOutcome:
        """A dry run; its confirmation binds a write to this session, this action word for word, and this preview (I9)."""
        form = self.action_form(route, owner)
        result = self.runner.run(form.action, dry_run=True)
        self.record_result(route, form.action, result)
        if result.status != "preview" or result.preview is None:
            # record_result has already logged this attempt, so this raises without a second line.
            raise OwnerRefused(Refusal(status_code=HTTP_CONFLICT, reason=result.reason))
        confirm = issue_confirm(self.keys.confirm, owner.session.session_id, form.action, result.preview_digest(), self.clock())
        return PreviewOutcome(action=form.action, result=result, confirm=confirm)

    def write(self, route: str, owner: OwnerRequest) -> CliResult:
        """The confirmation is spent before the CLI runs, so a double click writes once; a refusal of the CLI raises with its reason."""
        form = self.action_form(route, owner)
        match self.confirm_state(owner.session, form.action, form.confirm):
            case "invalid":
                raise self.refused(route, CONFIRM_REFUSAL)
            case "spent":
                raise self.refused(route, CONFIRM_SPENT, form.action)
            case "fresh":
                pass
        result = self.runner.run(form.action, dry_run=False)
        self.record_result(route, form.action, result)
        if result.status == "refused":
            # record_result has already logged this attempt, so this raises without a second line.
            raise OwnerRefused(Refusal(status_code=HTTP_CONFLICT, reason=result.reason))
        return result

    def confirm_state(self, session: OwnerSession, action: OwnerAction, token: str) -> ConfirmState:
        """The write repeats, word for word and within 10 minutes, the action this session previewed, and its token is spent once."""
        if not confirm_is_valid(self.keys.confirm, session.session_id, action, token, self.clock()):
            return "invalid"
        return "fresh" if self.spent_confirms.spend(token.rpartition(CONFIRM_SEPARATOR)[2], self.clock()) else "spent"
