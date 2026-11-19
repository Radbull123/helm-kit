"""The owner's JSON routes: the session and unlock, then previews, replies and lock behind the write gate. Writes go only through the CLI runner."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from starlette.status import HTTP_200_OK, HTTP_404_NOT_FOUND, HTTP_405_METHOD_NOT_ALLOWED

from harness_control_plane.api.envelope import Envelope, EnvelopeResponse, ErrorEnvelope, envelope
from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.keys import ENV_FILE_NAME
from harness_control_plane.owner.refusal import HTTP_BAD_REQUEST, HTTP_CONFLICT
from harness_control_plane.owner.runner import CliResult
from harness_control_plane.owner.sessions import LOGIN_MAX_SECONDS, OwnerSession
from harness_control_plane.owner.transport import (
    FORM_TYPE,
    HTTP_FORBIDDEN,
    HTTP_LENGTH_REQUIRED,
    HTTP_TOO_LARGE,
    HTTP_TOO_MANY,
    HTTP_UNSUPPORTED_TYPE,
)
from harness_control_plane.settings import shown_from_home
from harness_control_plane.views.queue import ReplyType, reply_type_of
from harness_control_plane.web.services import Services, ServicesDep
from harness_control_plane.web.write_gate import DeskDep, OwnerRequestDep, TypedCodeDep, session_of, write_gate

ENDS_AT_FORMAT = "%Y-%m-%d %H:%M UTC"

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


# Without an owner key the unlock answers 404 (require_desk) and never 405; every write answers 405 (writes_off) and never 404.
UNLOCK_REFUSALS = refusals_of(*TRANSPORT_REFUSALS, HTTP_404_NOT_FOUND)
WRITE_REFUSALS = refusals_of(*TRANSPORT_REFUSALS, HTTP_405_METHOD_NOT_ALLOWED)


def ends_at(session: OwnerSession) -> str:
    return datetime.fromtimestamp(session.created + LOGIN_MAX_SECONDS, UTC).strftime(ENDS_AT_FORMAT)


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
    desk = services.desk
    if desk is None:
        return OwnerSessionView(state="off", env_file=shown_from_home(services.settings.workspace_root / ENV_FILE_NAME))
    if session is None:
        return OwnerSessionView(state="locked", unlock_url=services.origin.unlock_url())
    return OwnerSessionView(state="unlocked", csrf=desk.csrf_for(session), ends_at=ends_at(session))


def owner_reply(services: Services, view: BaseModel) -> EnvelopeResponse:
    """Every owner success reply is built here and carries the /api headers itself: these routers have no dependency to add them, and
    unlock and lock must build their own reply to set or delete the cookie on it."""
    return EnvelopeResponse(envelope(services.cache.current(), services.settings, view), status_code=HTTP_200_OK)


@owner_session_router.get("/session", response_model=Envelope[OwnerSessionView])
def read_session(request: Request, services: ServicesDep) -> EnvelopeResponse:
    """No gate: without an owner key the session is off, which is how the screens learn to offer no owner action."""
    desk = services.desk
    session = session_of(request, desk) if desk is not None else None
    return owner_reply(services, session_view(services, session))


@owner_session_router.post("/unlock", response_model=Envelope[OwnerSessionView], openapi_extra=FORM_BODY, responses=UNLOCK_REFUSALS)
def start_login(request: Request, code: TypedCodeDep, desk: DeskDep, services: ServicesDep) -> EnvelopeResponse:
    """The first valid code wins; the reply is the new session, and it sets the cookie named for the public port."""
    session = desk.log_in(request.url.path, code)
    reply = owner_reply(services, session_view(services, session))
    reply.set_cookie(desk.cookie_name(), desk.cookie_for(session), path="/", httponly=True, samesite="strict")
    return reply


@owner_writes_router.post("/lock", response_model=Envelope[OwnerSessionView], openapi_extra=FORM_BODY)
def end_login(request: Request, owner: OwnerRequestDep, desk: DeskDep, services: ServicesDep) -> EnvelopeResponse:
    desk.lock(request.url.path, owner.session)
    reply = owner_reply(services, session_view(services, None))
    reply.delete_cookie(desk.cookie_name(), path="/", httponly=True, samesite="strict")
    return reply


class PreviewView(FrozenModel):
    """What the write would do, as the CLI's dry run says; `confirm` lets this login write exactly it within 10 minutes;
    `waiting_type` is the type the item has in Waiting for you ("open-question" for an open question it does not list), None when it
    is neither."""

    result: CliResult
    confirm: str
    waiting_type: ReplyType | None


@owner_writes_router.post("/previews", response_model=Envelope[PreviewView], openapi_extra=FORM_BODY)
def make_preview(request: Request, owner: OwnerRequestDep, desk: DeskDep, services: ServicesDep) -> EnvelopeResponse:
    """A dry run of the owner's action; the CLI's refusal, a changed text among them, is a 409 that names its reason."""
    outcome = desk.preview(request.url.path, owner)
    snapshot = services.cache.current()
    waiting_type = reply_type_of(snapshot.repository, snapshot.waiting, outcome.action.target_id, is_verdict=outcome.action.kind == "verdict")
    return owner_reply(services, PreviewView(result=outcome.result, confirm=outcome.confirm, waiting_type=waiting_type))


@owner_writes_router.post("/replies", response_model=Envelope[CliResult], openapi_extra=FORM_BODY)
def make_reply(request: Request, owner: OwnerRequestDep, desk: DeskDep, services: ServicesDep) -> EnvelopeResponse:
    """Spends the confirm token before the CLI runs, so a double click writes once, then answers the CLI's result: written or stopped,
    or a 409 naming why it refused. Memory is read again after every write the gate admitted, before either answer,
    so the next read shows what the CLI saw."""
    try:
        result = desk.write(request.url.path, owner)
    finally:
        services.cache.refresh_now()
    return owner_reply(services, result)
