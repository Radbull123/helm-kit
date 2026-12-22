"""What the routes may know of the daily digest: the day list's entry, the reader they ask and the one way a read fails. A day's view
is harness_core's own JSON, so it has no shape here."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from harness_control_plane.models import FrozenModel


class DigestListed(FrozenModel):
    day: str
    label: str
    waits: int


class DigestUnreadable(Exception):
    """harness could not read what was asked; `detail` is the sentence the screen shows."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


@runtime_checkable
class DigestReader(Protocol):
    async def days(self) -> list[DigestListed]:
        """Every digest day, newest first; DigestUnreadable when they cannot be read."""
        ...

    async def day(self, raw_day: str) -> dict[str, Any] | None:
        """The day's view as JSON, None when `raw_day` names no digest day; DigestUnreadable when it cannot be read."""
        ...
