"""The JSON the pane mod reads: every API reply is an envelope {schema, modules, view} or {schema, error}."""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import ConfigDict, Field
from starlette.responses import JSONResponse

from harness_control_plane.memory.graph import MemoryIndex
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

ViewT = TypeVar("ViewT")


class Envelope(FrozenModel, Generic[ViewT]):
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    schema_version: int = Field(SCHEMA_VERSION, serialization_alias="schema")
    modules: list[str]
    view: ViewT


class ErrorEnvelope(FrozenModel):
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    schema_version: int = Field(SCHEMA_VERSION, serialization_alias="schema")
    error: str


def envelope(index: MemoryIndex, view: Any) -> Envelope[Any]:
    return Envelope(modules=index.modules, view=view)


def error(message: str) -> ErrorEnvelope:
    return ErrorEnvelope(error=message)


class EnvelopeResponse(JSONResponse):
    """The one response class of every /api/ route: FastAPI's own compact JSON output plus no-store."""

    def __init__(self, content: Envelope[Any] | ErrorEnvelope, status_code: int = 200) -> None:
        super().__init__(content=content.model_dump(mode="json", by_alias=True), status_code=status_code, headers=NO_STORE)
