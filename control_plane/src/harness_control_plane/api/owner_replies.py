"""The owner replies' shapes, data only: a login's state, a preview with its confirm token, and what a reply to a record binds
to. No word in them is there only to be shown; every sentence is the screen's."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from harness_control_plane.models import FrozenModel

OwnerState = Literal["locked", "unlocked"]


class OwnerSessionReply(FrozenModel):
    state: OwnerState
    csrf: str | None = Field(description="This login's CSRF token, which every owner POST but unlock posts back; null when locked.")
    ends_at: datetime | None = Field(description="When this login ends at the latest; null when locked.")
