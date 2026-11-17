"""The port the browser opens is not the socket's own behind Vite's proxy, so every name the owner checks compare is derived from it here."""

from __future__ import annotations

from pydantic import Field

from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.keys import OWNER_HOST_NAME
from harness_control_plane.settings import MAX_PORT

LOOPBACK_HOST = "127.0.0.1"
LOOPBACK_HOST_NAMES = (LOOPBACK_HOST, "localhost", OWNER_HOST_NAME)
COOKIE_PREFIX = "cp_owner_"
HTTP_SCHEME = "http://"


class PublicOrigin(FrozenModel):
    """The public port and what follows from it: the hosts a request may name, the owner host and origin, the login cookie."""

    port: int = Field(ge=1, le=MAX_PORT)

    def allowed_hosts(self) -> frozenset[str]:
        return frozenset(f"{name}:{self.port}" for name in LOOPBACK_HOST_NAMES)

    def owner_host(self) -> str:
        return f"{OWNER_HOST_NAME}:{self.port}"

    def owner_origin(self) -> str:
        return HTTP_SCHEME + self.owner_host()

    def cookie_name(self) -> str:
        """One cookie per port, so unlocking one Control Plane neither reads nor overwrites another's login in the same browser."""
        return f"{COOKIE_PREFIX}{self.port}"

    def url(self) -> str:
        return f"{HTTP_SCHEME}{LOOPBACK_HOST}:{self.port}/"

    def owner_url(self, path: str = "/") -> str:
        return self.owner_origin() + path
