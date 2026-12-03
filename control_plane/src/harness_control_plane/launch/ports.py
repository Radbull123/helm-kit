"""The port a start tries first, one rule for the launcher and for `harness web check`, which builds the app at that port
without importing the launcher."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from harness_control_plane.settings import MAX_PORT, WebSettings

PREFERRED_PORT_FIRST = 18766
PREFERRED_PORT_COUNT = 100


def preferred_port(workspace_root: Path, memory_root: Path) -> int:
    """Each project and memory folder has a port of its own to try first, so a bookmark keeps working across restarts."""
    digest = hashlib.sha256(f"{workspace_root.resolve()}\0{memory_root.resolve()}".encode()).hexdigest()
    return PREFERRED_PORT_FIRST + int(digest, 16) % PREFERRED_PORT_COUNT


def first_port(settings: WebSettings) -> int:
    """The pinned port when one is set, else the project's preferred port."""
    if settings.port is not None:
        return settings.port
    return preferred_port(settings.workspace_root, settings.memory_root)


WEB_PORT_VARIABLE = "HELM_WEB_PORT"
API_PORT_VARIABLE = "HELM_API_PORT"
DEFAULT_PORTS = {WEB_PORT_VARIABLE: 18766, API_PORT_VARIABLE: 18767}


class LaunchPorts(BaseSettings):
    """The two ports published on 127.0.0.1, from the launch variables, else the defaults the README names; each variable is
    read under its exact name, so a refusal names it as the owner typed it."""

    model_config = SettingsConfigDict(case_sensitive=True, frozen=True, extra="ignore")

    web_port: int = Field(DEFAULT_PORTS[WEB_PORT_VARIABLE], ge=1, le=MAX_PORT, validation_alias=WEB_PORT_VARIABLE)
    api_port: int = Field(DEFAULT_PORTS[API_PORT_VARIABLE], ge=1, le=MAX_PORT, validation_alias=API_PORT_VARIABLE)

    @model_validator(mode="after")
    def ports_differ(self) -> Self:
        if self.web_port == self.api_port:
            raise ValueError(f"{WEB_PORT_VARIABLE} and {API_PORT_VARIABLE} are both {self.web_port}; give them different ports")
        return self
