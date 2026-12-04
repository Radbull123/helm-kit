"""The two ports the Control Plane publishes, from the variables it is launched with, and the old port settings that no longer set one."""

from __future__ import annotations

import socket
from collections.abc import Mapping
from typing import Self

from pydantic import Field, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from harness_control_plane.settings import LOOPBACK_HOST, MAX_PORT, setting_reason

WEB_PORT_VARIABLE = "HELM_WEB_PORT"
API_PORT_VARIABLE = "HELM_API_PORT"
DEFAULT_PORTS = {WEB_PORT_VARIABLE: 18766, API_PORT_VARIABLE: 18767}
LEGACY_PORT_VARIABLE = "HARNESS_WEB_PORT"
LEGACY_VARIABLE_REFUSED = (
    "{variable} is no longer read: the Control Plane's ports are HELM_WEB_PORT and HELM_API_PORT, given at launch; unset "
    "{variable}"
)
PORT_REFUSED = "{variable}: {reason}; set it to a port from 1 to {max_port}, or unset it to use {default}"
PORT_IN_USE = "port {port} on 127.0.0.1 is in use; set {variable} to a free port"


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


def legacy_port_refusals(environ: Mapping[str, str]) -> list[str]:
    """The old variable, named as typed: the settings read variables whatever their case."""
    return [LEGACY_VARIABLE_REFUSED.format(variable=name) for name in environ if name.upper() == LEGACY_PORT_VARIABLE]


def port_refusals(error: ValidationError) -> list[str]:
    """One sentence per refused variable; the equal-ports sentence names both already."""
    return [PORT_REFUSED.format(variable=detail["loc"][0], reason=setting_reason(detail), max_port=MAX_PORT,
                                default=DEFAULT_PORTS[detail["loc"][0]]) if detail["loc"] else setting_reason(detail)
            for detail in error.errors()]


def taken_port_refusals(ports: LaunchPorts) -> list[str]:
    """Bound the way a publish binds, with address reuse, so a port only a closing connection holds counts as free."""
    refusals = []
    for port, variable in ((ports.web_port, WEB_PORT_VARIABLE), (ports.api_port, API_PORT_VARIABLE)):
        try:
            socket.create_server((LOOPBACK_HOST, port)).close()
        except OSError:
            refusals.append(PORT_IN_USE.format(port=port, variable=variable))
    return refusals
