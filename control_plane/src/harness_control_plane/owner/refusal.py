"""The refusal every owner check raises, which each door answers in its own form, and the words that name it in the log and
the reply."""

from __future__ import annotations

from typing import Literal

from starlette import status

from harness_control_plane.models import FrozenModel

# Today's attempts-log words, so one vocabulary names a refusal in the log, on the wire and in the tests; "cli" is the wire's alone.
RefusalReason = Literal["host", "origin", "fetch site", "rate limit", "content type", "length required", "too large", "session", "form",
                        "csrf", "confirm", "confirm spent", "malformed", "forged", "expired", "used", "login active", "cli"]

# Every status an owner check refuses with, here and nowhere else, each named from starlette's table.
HTTP_BAD_REQUEST = status.HTTP_400_BAD_REQUEST
HTTP_FORBIDDEN = status.HTTP_403_FORBIDDEN
HTTP_CONFLICT = status.HTTP_409_CONFLICT
HTTP_LENGTH_REQUIRED = status.HTTP_411_LENGTH_REQUIRED
HTTP_TOO_LARGE = status.HTTP_413_CONTENT_TOO_LARGE
HTTP_UNSUPPORTED_TYPE = status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
HTTP_TOO_MANY = status.HTTP_429_TOO_MANY_REQUESTS
REFUSED_PREFIX = "refused: "


class Refusal(FrozenModel):
    status_code: int
    reason: RefusalReason


class OwnerRefused(Exception):
    """An owner request stopped before anything was written; the door it came through answers it with its status and reason."""

    def __init__(self, refusal: Refusal) -> None:
        super().__init__(refusal.reason)
        self.refusal = refusal
