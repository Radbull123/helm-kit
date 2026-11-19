"""The refusal every owner check raises, which the web layer answers with its status, and the words that name it in the log and the reply."""

from __future__ import annotations

from harness_control_plane.models import FrozenModel

HTTP_BAD_REQUEST = 400
HTTP_CONFLICT = 409
REFUSED_PREFIX = "refused: "


class Refusal(FrozenModel):
    status_code: int
    reason: str


class OwnerRefused(Exception):
    """An owner request stopped before anything was written; the web layer answers `refused: <reason>` with its status."""

    def __init__(self, refusal: Refusal) -> None:
        super().__init__(refusal.reason)
        self.refusal = refusal
