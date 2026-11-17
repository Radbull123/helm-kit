"""An app's collaborators held once, typed, so a route names what it uses instead of reading loose attributes off app.state."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from pydantic import BaseModel, ConfigDict, SkipValidation

from harness_control_plane.origin import PublicOrigin
from harness_control_plane.owner.gate import OwnerGate
from harness_control_plane.owner.runner import OwnerRunner
from harness_control_plane.screens.pages import PageDrawer
from harness_control_plane.settings import WebSettings
from harness_control_plane.snapshot import IndexCache


class Services(BaseModel):
    """Everything a route may use; `owner_gate` is None with no owner key, and `runner` None with no owner key and no injected runner; writes are then off."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    settings: WebSettings
    origin: PublicOrigin
    cache: IndexCache
    drawer: PageDrawer
    owner_gate: OwnerGate | None
    runner: Annotated[OwnerRunner | None, SkipValidation]  # a Protocol that is not runtime-checkable cannot be isinstance-checked


def services_of(request: Request) -> Services:
    return request.app.state.services


ServicesDep = Annotated[Services, Depends(services_of)]
