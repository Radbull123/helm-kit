"""The owner's routes under /api/owner, on the one gate the pages use too: every check runs at the endpoint, on every call, in the
fixed order, and no route declares a body, so FastAPI reads none before the session is checked. Only `harness owner` writes."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from starlette.status import HTTP_404_NOT_FOUND

from harness_control_plane.api.owner_forms_doc import LOCK_FORM, UNLOCK_FORM, form_body
from harness_control_plane.api.owner_replies import OwnerSessionReply
from harness_control_plane.api.problems import PROBLEM_RESPONSES, problem_responses
from harness_control_plane.api.responses import OwnerJSONResponse
from harness_control_plane.owner.forms import CSRF_FIELD, unlock_code
from harness_control_plane.owner.gate import UNLOCK_REFUSALS, OwnerGate
from harness_control_plane.owner.refusal import (
    HTTP_BAD_REQUEST,
    HTTP_CONFLICT,
    HTTP_LENGTH_REQUIRED,
    HTTP_TOO_LARGE,
    HTTP_TOO_MANY,
    HTTP_UNSUPPORTED_TYPE,
    OwnerRefused,
)
from harness_control_plane.owner.route_steps import parsed
from harness_control_plane.owner.sessions import LOGIN_MAX_SECONDS, OwnerSession
from harness_control_plane.web.write_gate import OwnerGateDep, OwnerReadDep, OwnerRequestDep, UnlockFieldsDep

OWNER_API_PREFIX = "/api/owner"
# What any owner POST can be refused for besides every route's 403 and 405: its form, its length, its size, its type, its rate.
POST_REFUSALS = (HTTP_BAD_REQUEST, HTTP_LENGTH_REQUIRED, HTTP_TOO_LARGE, HTTP_UNSUPPORTED_TYPE, HTTP_TOO_MANY)
LOCK_RESPONSES = problem_responses(POST_REFUSALS)
UNLOCK_RESPONSES = problem_responses((*POST_REFUSALS, HTTP_404_NOT_FOUND, HTTP_CONFLICT))
SESSION_RESPONSES = problem_responses((HTTP_404_NOT_FOUND,))
CSRF_ONLY = frozenset({CSRF_FIELD})
LOCKED = OwnerSessionReply(state="locked", csrf=None, ends_at=None)

owner_api_router = APIRouter(prefix=OWNER_API_PREFIX, default_response_class=OwnerJSONResponse, responses=PROBLEM_RESPONSES)


def owner_reply(reply: BaseModel, protocol_fields: frozenset[str] = frozenset()) -> OwnerJSONResponse:
    """Built here rather than by FastAPI, so each route names the protocol values its reply carries and can set its cookie."""
    return OwnerJSONResponse(reply.model_dump(mode="json"), protocol_fields=protocol_fields)


def session_reply(owner_gate: OwnerGate, session: OwnerSession | None) -> OwnerSessionReply:
    """Locked, or this login's CSRF token and the moment it ends at the latest."""
    if session is None:
        return LOCKED
    ends_at = datetime.fromtimestamp(session.created + LOGIN_MAX_SECONDS, UTC)
    return OwnerSessionReply(state="unlocked", csrf=owner_gate.csrf_for(session), ends_at=ends_at)


@owner_api_router.get("/session", response_model=OwnerSessionReply, responses=SESSION_RESPONSES)
def read_owner_session(request: Request, owner_gate: OwnerReadDep) -> Response:
    """This browser's login, for a same-origin fetch on the owner host."""
    return owner_reply(session_reply(owner_gate, owner_gate.session_of(request)), CSRF_ONLY)


@owner_api_router.post("/unlock", response_model=OwnerSessionReply, responses=UNLOCK_RESPONSES, openapi_extra=form_body(UNLOCK_FORM))
def start_login(request: Request, fields: UnlockFieldsDep, owner_gate: OwnerGateDep) -> Response:
    """The first valid code wins: the reply is the new login, its cookie set; a refused code names why, and no CSRF is asked of it."""
    outcome = owner_gate.log_in(request, parsed(request, owner_gate, unlock_code, fields))
    if outcome.session is None:
        raise OwnerRefused(UNLOCK_REFUSALS[outcome.result])  # log_in has written its line
    reply = owner_reply(session_reply(owner_gate, outcome.session), CSRF_ONLY)
    owner_gate.set_login_cookie(reply, outcome.session)
    return reply


@owner_api_router.post("/lock", response_model=OwnerSessionReply, responses=LOCK_RESPONSES, openapi_extra=form_body(LOCK_FORM))
def end_login(request: Request, owner: OwnerRequestDep, owner_gate: OwnerGateDep) -> Response:
    """Ends this login for both doors and clears its cookie."""
    owner_gate.log_out(request, owner.session)
    reply = owner_reply(LOCKED, CSRF_ONLY)
    owner_gate.clear_login_cookie(reply)
    return reply
