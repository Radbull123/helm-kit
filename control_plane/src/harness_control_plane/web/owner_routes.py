"""The owner's JSON routes: the session and unlock, then previews, replies and lock behind the write gate. Writes go only through the CLI runner."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from starlette.status import HTTP_200_OK

from harness_control_plane.api.envelope import Envelope, EnvelopeResponse, ErrorEnvelope, envelope
from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.forms import FormRefused, OwnerForm, owner_form, unlock_code
from harness_control_plane.owner.gate import (
    FORM_TYPE,
    HTTP_BAD_REQUEST,
    HTTP_FORBIDDEN,
    HTTP_LENGTH_REQUIRED,
    HTTP_TOO_LARGE,
    HTTP_TOO_MANY,
    HTTP_UNSUPPORTED_TYPE,
    UNLOCK_LOG_RESULT,
    OwnerGate,
)
from harness_control_plane.owner.keys import ENV_FILE_NAME
from harness_control_plane.owner.runner import CliResult
from harness_control_plane.owner.sessions import LOGIN_MAX_SECONDS, OwnerSession, UnlockResult
from harness_control_plane.views.queue import ReplyType, reply_type_of
from harness_control_plane.settings import shown_from_home
from harness_control_plane.web.services import Services, ServicesDep
from harness_control_plane.web.write_gate import (
    METHOD_NOT_ALLOWED,
    OwnerGateDep,
    OwnerRequestDep,
    RunnerDep,
    UnlockFieldsDep,
    write_gate,
)

HTTP_CONFLICT = 409
CONFIRM_SPENT = "refused: confirm spent"
HTTP_NOT_FOUND = 404
REASON_LIMIT = 200
ENDS_AT_FORMAT = "%Y-%m-%d %H:%M UTC"
UNLOCK_STATUS: dict[UnlockResult, int] = {"granted": 200, "login-active": HTTP_CONFLICT, "malformed": HTTP_BAD_REQUEST,
                                          "used": HTTP_FORBIDDEN, "expired": HTTP_FORBIDDEN, "forged": HTTP_FORBIDDEN}

OWNER_API_PREFIX = "/api/owner"
OwnerState = Literal["off", "locked", "unlocked"]
# An owner POST's body is a urlencoded form of text fields, which owner/forms.py reads strictly; the schema says only that much,
# so the front end's generated types let it post one.
FORM_BODY: dict[str, Any] = {
    "requestBody": {"required": True, "content": {FORM_TYPE: {"schema": {"type": "object", "additionalProperties": {"type": "string"}}}}},
}
TRANSPORT_REFUSALS = (HTTP_BAD_REQUEST, HTTP_FORBIDDEN, HTTP_CONFLICT, HTTP_LENGTH_REQUIRED, HTTP_TOO_LARGE, HTTP_UNSUPPORTED_TYPE, HTTP_TOO_MANY)


def refusals_of(*statuses: int) -> dict[int | str, dict[str, Any]]:
    return {status: {"model": ErrorEnvelope} for status in statuses}


# Without an owner key the unlock answers 404 (require_owner_gate) and never 405; every write answers 405 (writes_off) and never 404.
UNLOCK_REFUSALS = refusals_of(*TRANSPORT_REFUSALS, HTTP_NOT_FOUND)
WRITE_REFUSALS = refusals_of(*TRANSPORT_REFUSALS, METHOD_NOT_ALLOWED)

def ends_at(session: OwnerSession) -> str:
    return datetime.fromtimestamp(session.created + LOGIN_MAX_SECONDS, UTC).strftime(ENDS_AT_FORMAT)


def parsed[Parsed](request: Request, owner_gate: OwnerGate, parse: Callable[[dict[str, str]], Parsed], fields: dict[str, str]) -> Parsed:
    """A body that is not exactly one well-formed form is a logged 400."""
    try:
        return parse(fields)
    except FormRefused as error:
        raise owner_gate.refuse(request, HTTP_BAD_REQUEST, "form") from error


def record_result(request: Request, owner_gate: OwnerGate, form: OwnerForm, result: CliResult) -> None:
    outcome = f"refused: {result.reason[:REASON_LIMIT]}" if result.status == "refused" else result.status
    owner_gate.record(request, outcome, kind=form.action.kind, id=form.action.target_id, rec_tag=form.action.rec_tag, commits=result.commits)


# Two trust zones under one prefix: the session and unlock answer without a key (off, not found), every write is behind write_gate.
owner_session_router = APIRouter(prefix=OWNER_API_PREFIX)
owner_writes_router = APIRouter(prefix=OWNER_API_PREFIX, dependencies=[Depends(write_gate)], responses=WRITE_REFUSALS)


class OwnerSessionView(FrozenModel):
    """off: no owner key, and `env_file` is where it goes; locked: no login for this cookie on this host, and `unlock_url` is where
    to type a code; unlocked: this login's CSRF token and when the login ends."""

    state: OwnerState
    csrf: str = ""
    ends_at: str = ""
    unlock_url: str = ""
    env_file: str = ""


def session_view(services: Services, session: OwnerSession | None) -> OwnerSessionView:
    owner_gate = services.owner_gate
    if owner_gate is None:
        return OwnerSessionView(state="off", env_file=shown_from_home(services.settings.workspace_root / ENV_FILE_NAME))
    if session is None:
        return OwnerSessionView(state="locked", unlock_url=services.origin.unlock_url())
    return OwnerSessionView(state="unlocked", csrf=owner_gate.csrf_for(session), ends_at=ends_at(session))


def owner_reply(services: Services, view: BaseModel) -> EnvelopeResponse:
    """Every owner success reply is built here and carries the /api headers itself: these routers have no dependency to add them, and
    unlock and lock must build their own reply to set or delete the cookie on it."""
    return EnvelopeResponse(envelope(services.cache.current(), services.settings, view), status_code=HTTP_200_OK)


@owner_session_router.get("/session", response_model=Envelope[OwnerSessionView])
def read_session(request: Request, services: ServicesDep) -> EnvelopeResponse:
    """No gate: without an owner key the session is off, which is how the screens learn to offer no owner action."""
    owner_gate = services.owner_gate
    return owner_reply(services, session_view(services, owner_gate.session_of(request) if owner_gate is not None else None))


@owner_session_router.post("/unlock", response_model=Envelope[OwnerSessionView], openapi_extra=FORM_BODY, responses=UNLOCK_REFUSALS)
def start_login(request: Request, fields: UnlockFieldsDep, owner_gate: OwnerGateDep, services: ServicesDep) -> EnvelopeResponse:
    """The first valid code wins; the reply is the new session, and it sets the cookie named for the public port."""
    outcome = owner_gate.log_in(request, parsed(request, owner_gate, unlock_code, fields))
    if outcome.session is None:
        raise HTTPException(status_code=UNLOCK_STATUS[outcome.result], detail=UNLOCK_LOG_RESULT[outcome.result])
    reply = owner_reply(services, session_view(services, outcome.session))
    reply.set_cookie(owner_gate.cookie_name(), owner_gate.cookie_for(outcome.session), path="/", httponly=True, samesite="strict")
    return reply


@owner_writes_router.post("/lock", response_model=Envelope[OwnerSessionView], openapi_extra=FORM_BODY)
def end_login(request: Request, owner: OwnerRequestDep, owner_gate: OwnerGateDep, services: ServicesDep) -> EnvelopeResponse:
    owner_gate.log_out(request, owner.session)
    reply = owner_reply(services, session_view(services, None))
    reply.delete_cookie(owner_gate.cookie_name(), path="/", httponly=True, samesite="strict")
    return reply


class PreviewView(FrozenModel):
    """What the write would do, as the CLI's dry run says; `confirm` lets this login write exactly it within 10 minutes;
    `waiting_type` is the type the item has in Waiting for you ("open-question" for an open question it does not list), None when it
    is neither."""

    result: CliResult
    confirm: str
    waiting_type: ReplyType | None


@owner_writes_router.post("/previews", response_model=Envelope[PreviewView], openapi_extra=FORM_BODY)
def make_preview(request: Request, owner: OwnerRequestDep, owner_gate: OwnerGateDep, runner: RunnerDep, services: ServicesDep) -> EnvelopeResponse:
    """A dry run of the owner's action; the CLI's refusal, a changed text among them, is a 409 that names its reason."""
    form = parsed(request, owner_gate, owner_form, owner.fields)
    result = runner.run(form.action, dry_run=True)
    record_result(request, owner_gate, form, result)
    if result.status != "preview" or result.preview is None:
        raise HTTPException(status_code=HTTP_CONFLICT, detail=f"refused: {result.reason}")
    snapshot = services.cache.current()
    waiting_type = reply_type_of(snapshot.repository, snapshot.waiting, form.action.target_id, is_verdict=form.action.kind == "verdict")
    confirm = owner_gate.confirm_for(owner.session, form.action, result.preview_digest())
    return owner_reply(services, PreviewView(result=result, confirm=confirm, waiting_type=waiting_type))


@owner_writes_router.post("/replies", response_model=Envelope[CliResult], openapi_extra=FORM_BODY)
def make_reply(request: Request, owner: OwnerRequestDep, owner_gate: OwnerGateDep, runner: RunnerDep, services: ServicesDep) -> EnvelopeResponse:
    """The confirm token is spent before the CLI runs, so a double click writes once; a written or stopped write is the CLI's result."""
    form = parsed(request, owner_gate, owner_form, owner.fields)
    match owner_gate.take_confirm(owner.session, form.action, form.confirm):
        case "invalid":
            raise owner_gate.refuse(request, HTTP_FORBIDDEN, "confirm")
        case "spent":
            owner_gate.record(request, CONFIRM_SPENT, kind=form.action.kind, id=form.action.target_id, rec_tag=form.action.rec_tag)
            raise HTTPException(status_code=HTTP_CONFLICT, detail=CONFIRM_SPENT)
        case "fresh":
            pass
    result = runner.run(form.action, dry_run=False)
    record_result(request, owner_gate, form, result)
    services.cache.refresh_now()
    if result.status == "refused":
        raise HTTPException(status_code=HTTP_CONFLICT, detail=f"refused: {result.reason}")
    return owner_reply(services, result)
