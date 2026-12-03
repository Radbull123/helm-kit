"""The owner replies' shapes, data only: a login's state, and a preview with its confirm token. No word in them is there only
to be shown; every sentence is the screen's."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.runner import CliResult

OwnerState = Literal["locked", "unlocked"]


class OwnerSessionReply(FrozenModel):
    state: OwnerState
    csrf: str | None = Field(description="This login's CSRF token, which every owner POST but unlock posts back; null when locked.")
    ends_at: datetime | None = Field(description="When this login ends at the latest; null when locked.")


class PreviewReply(FrozenModel):
    result: CliResult
    confirm: str = Field(description="Lets this login write exactly this preview, once, within 10 minutes; posted back as issued.")
