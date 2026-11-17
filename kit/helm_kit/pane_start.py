"""The loopback port the project's control plane would take, free now, which the control plane step names.

Nothing is stored. Each project starts its search at a port derived from its path, so two projects installed one
after the other rarely get the same port even when neither pane runs yet.
"""

from __future__ import annotations

import hashlib
import socket
from collections.abc import Callable
from pathlib import Path

PANE_PORT_FIRST = 18766
PANE_PORT_COUNT = 100
LOOPBACK_HOST = "127.0.0.1"
ANY_FREE_PORT = "<a free port>"

PortProbe = Callable[[int], bool]


def loopback_port_is_free(port: int) -> bool:
    with socket.socket() as probe:
        try:
            probe.bind((LOOPBACK_HOST, port))
        except OSError:
            return False
    return True


def pane_port(project: Path, port_is_free: PortProbe = loopback_port_is_free) -> int | None:
    """The first free port of the pane range, searched from this project's own start; None when all are busy."""
    starting_offset = int(hashlib.sha256(str(project).encode()).hexdigest(), 16) % PANE_PORT_COUNT
    for step in range(PANE_PORT_COUNT):
        port = PANE_PORT_FIRST + (starting_offset + step) % PANE_PORT_COUNT
        if port_is_free(port):
            return port
    return None


def pane_port_text(project: Path, port_is_free: PortProbe = loopback_port_is_free) -> str:
    port = pane_port(project, port_is_free)
    return ANY_FREE_PORT if port is None else str(port)
