"""The error envelope {schema, error} the server still answers a refused or failed request with."""

from __future__ import annotations

from pydantic import ConfigDict, Field
from starlette.responses import JSONResponse

from harness_control_plane.models import FrozenModel

SCHEMA_VERSION = 1
NOT_FOUND = "not found"
NO_STORE = {"Cache-Control": "no-store"}
PAGE_SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    **NO_STORE,
}


class ErrorEnvelope(FrozenModel):
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    schema_version: int = Field(SCHEMA_VERSION, serialization_alias="schema")
    error: str


def error(message: str) -> ErrorEnvelope:
    return ErrorEnvelope(error=message)


class EnvelopeResponse(JSONResponse):
    """The error envelope as FastAPI's own compact JSON output, plus no-store."""

    def __init__(self, content: ErrorEnvelope, status_code: int = 200) -> None:
        super().__init__(content=content.model_dump(mode="json", by_alias=True), status_code=status_code, headers=NO_STORE)
