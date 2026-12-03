"""The owner's routes under /api/owner, on the one gate the pages use too: every check runs at the endpoint, on every call, in the
fixed order, and no route declares a body, so FastAPI reads none before the session is checked. Only `harness owner` writes."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from harness_control_plane.api.owner_forms_doc import LOCK_FORM, form_body
from harness_control_plane.api.owner_replies import OwnerSessionReply
from harness_control_plane.api.problems import PROBLEM_RESPONSES, problem_responses
from harness_control_plane.api.responses import OwnerJSONResponse
from harness_control_plane.owner.forms import CSRF_FIELD
from harness_control_plane.owner.gate import COOKIE_NAME
from harness_control_plane.owner.refusal import HTTP_BAD_REQUEST
from harness_control_plane.owner.transport import HTTP_LENGTH_REQUIRED, HTTP_TOO_LARGE, HTTP_TOO_MANY, HTTP_UNSUPPORTED_TYPE
from harness_control_plane.web.write_gate import OwnerGateDep, OwnerRequestDep

OWNER_API_PREFIX = "/api/owner"
# What any owner POST can be refused for besides every route's 403 and 405: its form, its length, its size, its type, its rate.
POST_REFUSALS = (HTTP_BAD_REQUEST, HTTP_LENGTH_REQUIRED, HTTP_TOO_LARGE, HTTP_UNSUPPORTED_TYPE, HTTP_TOO_MANY)
LOCK_RESPONSES = problem_responses(POST_REFUSALS)
CSRF_ONLY = frozenset({CSRF_FIELD})
LOCKED = OwnerSessionReply(state="locked", csrf=None, ends_at=None)

owner_api_router = APIRouter(prefix=OWNER_API_PREFIX, default_response_class=OwnerJSONResponse, responses=PROBLEM_RESPONSES)


def owner_reply(reply: BaseModel, protocol_fields: frozenset[str] = frozenset()) -> OwnerJSONResponse:
    """Built here rather than by FastAPI, so each route names the protocol values its reply carries and can set its cookie."""
    return OwnerJSONResponse(reply.model_dump(mode="json"), protocol_fields=protocol_fields)


@owner_api_router.post("/lock", response_model=OwnerSessionReply, responses=LOCK_RESPONSES, openapi_extra=form_body(LOCK_FORM))
def end_login(request: Request, owner: OwnerRequestDep, owner_gate: OwnerGateDep) -> Response:
    """Ends this login for both doors and clears its cookie."""
    owner_gate.log_out(request, owner.session)
    reply = owner_reply(LOCKED, CSRF_ONLY)
    reply.delete_cookie(COOKIE_NAME, path="/", httponly=True, samesite="strict")
    return reply
