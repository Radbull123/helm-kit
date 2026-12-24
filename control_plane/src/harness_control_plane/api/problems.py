"""The one error body, RFC 9457 with about:blank: every refusal reads the same, and the document names one error schema. The front
end writes the sentence for each reason, except where `detail` carries the server's own: the CLI's reason, the chat's refusals,
and what harness cannot read."""

from __future__ import annotations

from collections.abc import Mapping
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from pydantic import Field
from starlette.status import (
    HTTP_403_FORBIDDEN,
    HTTP_404_NOT_FOUND,
    HTTP_405_METHOD_NOT_ALLOWED,
    HTTP_422_UNPROCESSABLE_CONTENT,
    HTTP_500_INTERNAL_SERVER_ERROR,
)

from harness_control_plane.api.owner_forms_doc import SCHEMA_REF, form_schemas
from harness_control_plane.api.responses import ScrubbedJSONResponse
from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.refusal import RefusalReason

ABOUT_BLANK = "about:blank"
PROBLEM_MEDIA_TYPE = "application/problem+json"
PROBLEM_SCHEMA_NAME = "Problem"
PROBLEM_SCHEMA_REF = f"#/components/schemas/{PROBLEM_SCHEMA_NAME}"
DAY_VIEW_SCHEMA_NAME = "DayView"
DAY_VIEW_REF = SCHEMA_REF.format(model=DAY_VIEW_SCHEMA_NAME)
# The host gate, another method and a crash can answer any /api route.
EVERY_ROUTE_ERRORS = (HTTP_403_FORBIDDEN, HTTP_405_METHOD_NOT_ALLOWED, HTTP_500_INTERNAL_SERVER_ERROR)
# 422 too: FastAPI documents its own HTTPValidationError on a route with a parameter, unless a 422 is declared.
RECORD_ROUTE_ERRORS = (HTTP_404_NOT_FOUND, HTTP_422_UNPROCESSABLE_CONTENT)
# 422 alone where a route cannot miss a record: it takes query parameters, or an id memory does not hold is a plain answer.
QUERY_ROUTE_ERRORS = (HTTP_422_UNPROCESSABLE_CONTENT,)


def without_default(schema: dict[str, Any]) -> None:
    """A field the body leaves out when it is None is optional, not defaulted: a default would make the generated types require it."""
    schema.pop("default", None)


class Problem(FrozenModel):
    type: str = ABOUT_BLANK
    title: str
    status: int
    reason: RefusalReason | None = Field(None, description="The owner check that refused the request; only an owner route sends it.",
                                         json_schema_extra=without_default)
    detail: str | None = Field(None, description="The refusal's own sentence: the CLI's reason with reason cli, the chat's sentence with a "
                                                 "chat reason, with not written the CLI's reason in it, and with no reason, on a 502, the sentence that says the turn "
                                                 "may have been written, or, on a digest read's 503, the command that shows why, or, on the waiting list's 503, "
                                                 "harness's own reason; left out otherwise.", json_schema_extra=without_default)
    reply: str | None = Field(None, description="The session's reply that memory did not keep; sent only with reason not written.",
                              json_schema_extra=without_default)
    refusal: str | None = Field(None, description="The kind of the CLI's refusal: stale, busy, other, or empty when it named none "
                                "or could not start; sent only with reason cli.", json_schema_extra=without_default)
    current_status: str | None = Field(None, description="The feature's status as the CLI read it; sent only with reason cli on a "
                                       "change.", json_schema_extra=without_default)


class ProblemResponse(ScrubbedJSONResponse):
    media_type = PROBLEM_MEDIA_TYPE


def problem_response(status: int, headers: Mapping[str, str] | None = None, *, reason: RefusalReason | None = None,
                     detail: str | None = None, reply: str | None = None, refusal: str | None = None,
                     current_status: str | None = None) -> ProblemResponse:
    """The title is the status phrase, protocol vocabulary rather than screen text; a member not given is left out of the body."""
    body = Problem(title=HTTPStatus(status).phrase, status=status, reason=reason, detail=detail, reply=reply, refusal=refusal,
                   current_status=current_status)
    return ProblemResponse(body.model_dump(exclude_none=True), status_code=status, headers=headers)


def problem_responses(statuses: tuple[int, ...]) -> dict[int | str, dict[str, Any]]:
    """How the document names these statuses on a route: each one the problem body, under its own media type."""
    return {
        status: {"description": HTTPStatus(status).phrase, "content": {PROBLEM_MEDIA_TYPE: {"schema": {"$ref": PROBLEM_SCHEMA_REF}}}}
        for status in statuses
    }


PROBLEM_RESPONSES = problem_responses(EVERY_ROUTE_ERRORS)
RECORD_PROBLEM_RESPONSES = problem_responses(RECORD_ROUTE_ERRORS)
QUERY_PROBLEM_RESPONSES = problem_responses(QUERY_ROUTE_ERRORS)


def day_view_schemas() -> dict[str, Any]:
    """harness's DayView and the models in it, which the day route names by reference. Imported here: only the document needs
    harness_core, so importing the app does not."""
    from harness_core.digest_day import DayView

    schema = DayView.model_json_schema(ref_template=SCHEMA_REF, mode="serialization")
    return {**schema.pop("$defs", {}), DAY_VIEW_SCHEMA_NAME: schema}


def api_openapi(app: FastAPI) -> dict[str, Any]:
    """FastAPI's documented way to extend the document: a response "model" would be filed under the route's own media type,
    application/json, so the content names the schema by reference and the schema is added here."""
    if app.openapi_schema is None:
        document = get_openapi(title=app.title, version=app.version, routes=app.routes)
        schemas = document.setdefault("components", {}).setdefault("schemas", {})
        schemas[PROBLEM_SCHEMA_NAME] = Problem.model_json_schema()
        schemas.update(form_schemas())  # the owner POSTs name their forms by reference only
        schemas.update(day_view_schemas())
        app.openapi_schema = document
    return app.openapi_schema
