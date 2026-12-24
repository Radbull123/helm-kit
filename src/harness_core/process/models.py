"""The shape of a passage that may tell how a thing was done before."""

from __future__ import annotations

import textwrap

from pydantic import BaseModel, ConfigDict

from harness_core.text import CUT_MARK

SHOWN_CHARACTERS = 240


class Passage(BaseModel):
    """One sentence of a progress block or a handoff, or one evidence record, and where a reader opens it."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    module: str  # "" for a handoff, which names none
    place: str
    written: str  # an ISO day or time; "" when the file gives none
    text: str

    @property
    def shown(self) -> str:
        day = self.written.partition("T")[0]
        return " · ".join(filter(None, [self.place, day, textwrap.shorten(self.text, SHOWN_CHARACTERS, placeholder=f" {CUT_MARK}")]))
