"""How every /api reply is sent: nothing in it may be stored, sniffed or framed, and no text in it may carry a secret."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from fastapi.responses import JSONResponse
from starlette.status import HTTP_200_OK

from harness_control_plane.memory.rectag import NO_TAG, TAG_HEX_LENGTH, TAG_PREFIX
from harness_control_plane.memory.redact import scrub_value
from harness_control_plane.owner.forms import CONFIRM_FIELD, CSRF_FIELD
from harness_control_plane.owner.tokens import CONFIRM_PARTS, CONFIRM_SEPARATOR, MAX_ISSUED_DIGITS

API_REPLY_HEADERS: dict[str, str] = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
}
SHA256_HEX = "[0-9a-f]{64}"
REC_TAG_FIELD = "rec_tag"
# The values the browser posts back, each shaped from the constants of the module that makes it, and matched whole.
PROTOCOL_SHAPES: dict[str, re.Pattern[str]] = {
    CONFIRM_FIELD: re.compile(re.escape(CONFIRM_SEPARATOR).join([f"[0-9]{{1,{MAX_ISSUED_DIGITS}}}", *[SHA256_HEX] * (CONFIRM_PARTS - 1)])),
    CSRF_FIELD: re.compile(SHA256_HEX),
    REC_TAG_FIELD: re.compile(f"(?:{re.escape(TAG_PREFIX)}[0-9a-f]{{{TAG_HEX_LENGTH}}}|{re.escape(NO_TAG)})"),
}


class ScrubbedJSONResponse(JSONResponse):
    """The /api reply class: every string, keys included, passes the scrub again as the reply is rendered, so a field a later
    slice builds outside the memory layer is covered too; the scrub is idempotent, so text scrubbed at read is unchanged."""

    def __init__(self, content: Any, status_code: int = HTTP_200_OK, headers: Mapping[str, str] | None = None,
                 **options: Any) -> None:
        super().__init__(content, status_code=status_code, headers={**API_REPLY_HEADERS, **(headers or {})}, **options)

    def scrubbed(self, content: Any) -> Any:
        """The one seam a subclass may change: what the scrub makes of the content before the parent renders it."""
        return scrub_value(content)

    def render(self, content: Any) -> bytes:
        return super().render(self.scrubbed(content))


class OwnerJSONResponse(ScrubbedJSONResponse):
    """An owner reply, scrubbed as every /api reply is, except the values the browser must post back unchanged: they keep their
    bytes at the top-level fields the route names, and only when the whole value has its protocol shape."""

    def __init__(self, content: Any, status_code: int = HTTP_200_OK, headers: Mapping[str, str] | None = None, *,
                 protocol_fields: frozenset[str] = frozenset(), **options: Any) -> None:
        self.protocol_fields = protocol_fields  # set first: the parent's constructor calls render
        super().__init__(content, status_code, headers, **options)

    def scrubbed(self, content: Any) -> Any:
        scrubbed = super().scrubbed(content)
        for name in self.protocol_fields:
            value = content.get(name) if isinstance(content, dict) else None
            if isinstance(value, str) and PROTOCOL_SHAPES[name].fullmatch(value):
                scrubbed[name] = value
        return scrubbed
