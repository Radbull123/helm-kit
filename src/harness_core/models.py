"""The one base of every shape that nothing changes once it is made. It imports nothing of the harness, so every package can stand on it."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class FrozenModel(BaseModel):
    """A value of the wrong type is refused and never converted, and so is a field the model does not name."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)
