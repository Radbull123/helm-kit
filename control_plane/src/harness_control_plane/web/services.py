"""An app's collaborators held once, typed, so a route names what it uses instead of reading loose attributes off app.state."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from pydantic import BaseModel, ConfigDict

from harness_control_plane.origin import PublicOrigin
from harness_control_plane.owner.desk import OwnerDesk
from harness_control_plane.settings import WebSettings
from harness_control_plane.snapshot import IndexCache


class Services(BaseModel):
    """Everything a route may use; `desk` is None without an owner key, and every owner write is then off."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    settings: WebSettings
    origin: PublicOrigin
    cache: IndexCache
    desk: OwnerDesk | None


def services_of(request: Request) -> Services:
    return request.app.state.services


ServicesDep = Annotated[Services, Depends(services_of)]
