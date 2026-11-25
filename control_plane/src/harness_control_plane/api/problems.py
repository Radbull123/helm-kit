"""The one error body of /api, RFC 9457 with about:blank: every refusal reads the same, the front end writes its own
sentence, and the document names one error schema."""

from __future__ import annotations

from collections.abc import Mapping
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

from harness_control_plane.api.responses import ScrubbedJSONResponse
from harness_control_plane.models import FrozenModel

ABOUT_BLANK = "about:blank"
PROBLEM_MEDIA_TYPE = "application/problem+json"
PROBLEM_SCHEMA_NAME = "Problem"
PROBLEM_SCHEMA_REF = f"#/components/schemas/{PROBLEM_SCHEMA_NAME}"
# 422 is declared too: FastAPI documents its own HTTPValidationError only where no 422 is.
DOCUMENTED_ERRORS = (403, 404, 405, 422, 500)


class Problem(FrozenModel):
    type: str = ABOUT_BLANK
    title: str
    status: int


class ProblemResponse(ScrubbedJSONResponse):
    media_type = PROBLEM_MEDIA_TYPE


def problem_response(status: int, headers: Mapping[str, str] | None = None) -> ProblemResponse:
    """The title is the status phrase, protocol vocabulary rather than screen text."""
    body = Problem(title=HTTPStatus(status).phrase, status=status)
    return ProblemResponse(body.model_dump(), status_code=status, headers=headers)


PROBLEM_RESPONSES: dict[int | str, dict[str, Any]] = {
    status: {"description": HTTPStatus(status).phrase, "content": {PROBLEM_MEDIA_TYPE: {"schema": {"$ref": PROBLEM_SCHEMA_REF}}}}
    for status in DOCUMENTED_ERRORS
}


def api_openapi(app: FastAPI) -> dict[str, Any]:
    """FastAPI's documented way to extend the document: a response "model" would be filed under the route's own media type,
    application/json, so the content names the schema by reference and the schema is added here."""
    if app.openapi_schema is None:
        document = get_openapi(title=app.title, version=app.version, routes=app.routes)
        document.setdefault("components", {}).setdefault("schemas", {})[PROBLEM_SCHEMA_NAME] = Problem.model_json_schema()
        app.openapi_schema = document
    return app.openapi_schema
