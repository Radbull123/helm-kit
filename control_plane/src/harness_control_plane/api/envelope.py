"""Every /api reply is an envelope {schema, modules, meta, view} or {schema, error}; `meta` says which read of memory the view came from."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, Generic, Self, TypeVar

from fastapi import Response
from pydantic import ConfigDict, Field
from starlette.responses import JSONResponse

from harness_control_plane.models import FrozenModel
from harness_control_plane.settings import WebSettings
from harness_control_plane.snapshot import Snapshot

SCHEMA_VERSION = 1
NOT_FOUND = "not found"
API_REPLY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
}

ViewT = TypeVar("ViewT")


class Meta(FrozenModel):
    """`failure_note` is empty unless the last re-read failed, and then names the copy shown."""

    memory_name: str
    modules: list[str]
    loaded_at: datetime
    failure_note: str
    waiting_total: int
    pr_url_base: str | None

    @classmethod
    def of(cls, snapshot: Snapshot, settings: WebSettings) -> Self:
        return cls(memory_name=settings.memory_root.name, modules=snapshot.repository.modules, loaded_at=datetime.fromtimestamp(snapshot.loaded_at, UTC),
                   failure_note=snapshot.failure_note(), waiting_total=len(snapshot.waiting), pr_url_base=settings.pr_url_base)


class VersionedReply(FrozenModel):
    """`alias`, not `serialization_alias`: FastAPI dumps a returned model by alias and validates the dump against the response model.

    Every reply carries `schema`, so the schema the front end's types come from marks it required, default or not.
    """

    model_config = ConfigDict(populate_by_name=True, json_schema_serialization_defaults_required=True)  # merged with FrozenModel's

    schema_version: int = Field(SCHEMA_VERSION, alias="schema")


class Envelope(VersionedReply, Generic[ViewT]):
    modules: list[str]
    meta: Meta
    view: ViewT


class ErrorEnvelope(VersionedReply):
    error: str


def envelope(snapshot: Snapshot, settings: WebSettings, view: Any) -> Envelope[Any]:
    return Envelope(modules=snapshot.repository.modules, meta=Meta.of(snapshot, settings), view=view)


def error(message: str) -> ErrorEnvelope:
    return ErrorEnvelope(error=message)


def api_reply_headers(response: Response) -> None:
    """A router dependency: FastAPI copies these onto the reply a route returns."""
    response.headers.update(API_REPLY_HEADERS)


class EnvelopeResponse(JSONResponse):
    """An error reply, built outside a route (an exception handler, the host gate), so it carries the /api headers itself."""

    def __init__(self, content: ErrorEnvelope, status_code: int, headers: Mapping[str, str] | None = None) -> None:
        """`headers` are the error's own, such as a 405's Allow; the /api headers are added to them."""
        super().__init__(content=content.model_dump(mode="json", by_alias=True), status_code=status_code, headers={**(headers or {}), **API_REPLY_HEADERS})
