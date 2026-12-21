"""The refusal every owner check raises, which the reply carries as the problem body, and the words that name it in the log
and the reply."""

from __future__ import annotations

from http import HTTPStatus
from typing import Literal

from harness_control_plane.models import FrozenModel

# Today's attempts-log words, so one vocabulary names a refusal in the log, on the wire and in the tests; "cli" is the wire's alone.
RefusalReason = Literal["host", "origin", "fetch site", "rate limit", "content type", "length required", "too large", "session", "form",
                        "csrf", "confirm", "confirm spent", "malformed", "forged", "expired", "used", "login active", "cli",
                        "chat off", "conversation full", "turn running", "chat worker", "not written"]

# Every status an owner check refuses with, here and nowhere else, each named from the standard library's table.
HTTP_BAD_REQUEST = HTTPStatus.BAD_REQUEST.value
HTTP_FORBIDDEN = HTTPStatus.FORBIDDEN.value
HTTP_CONFLICT = HTTPStatus.CONFLICT.value
HTTP_LENGTH_REQUIRED = HTTPStatus.LENGTH_REQUIRED.value
HTTP_TOO_LARGE = HTTPStatus.REQUEST_ENTITY_TOO_LARGE.value
HTTP_UNSUPPORTED_TYPE = HTTPStatus.UNSUPPORTED_MEDIA_TYPE.value
HTTP_TOO_MANY = HTTPStatus.TOO_MANY_REQUESTS.value
HTTP_UNAVAILABLE = HTTPStatus.SERVICE_UNAVAILABLE.value
HTTP_BAD_GATEWAY = HTTPStatus.BAD_GATEWAY.value
REFUSED_PREFIX = "refused: "


class Refusal(FrozenModel):
    status_code: int
    reason: RefusalReason
    detail: str | None = None


CONFIRM_REFUSED = Refusal(status_code=HTTP_FORBIDDEN, reason="confirm")
CONFIRM_SPENT = Refusal(status_code=HTTP_CONFLICT, reason="confirm spent")


class OwnerRefused(Exception):
    """An owner request stopped before anything was written; the reply carries its status and reason."""

    def __init__(self, refusal: Refusal) -> None:
        super().__init__(refusal.reason)
        self.refusal = refusal
