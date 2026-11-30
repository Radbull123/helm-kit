"""How every /api reply is sent: nothing in it may be stored, sniffed or framed, and no text in it may carry a secret."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from fastapi.responses import JSONResponse
from starlette.status import HTTP_200_OK

from harness_control_plane.memory.redact import scrub_value

API_REPLY_HEADERS: dict[str, str] = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
}


class ScrubbedJSONResponse(JSONResponse):
    """The /api reply class: every string, keys included, passes the scrub again as the reply is rendered, so a field a later
    slice builds outside the memory layer is covered too; the scrub is idempotent, so text scrubbed at read is unchanged."""

    def __init__(self, content: Any, status_code: int = HTTP_200_OK, headers: Mapping[str, str] | None = None,
                 **options: Any) -> None:
        super().__init__(content, status_code=status_code, headers={**API_REPLY_HEADERS, **(headers or {})}, **options)

    def render(self, content: Any) -> bytes:
        return super().render(scrub_value(content))
