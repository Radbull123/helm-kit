"""What the browser can reach through the front-end server, and what the API refuses behind it: real Vite, real API."""

from __future__ import annotations

import socket
from http import HTTPStatus

import pytest

from control_plane.tests.control_plane_runs import FETCH_SECONDS, LOOPBACK, fetch

pytestmark = pytest.mark.front_end

OWNER_HOST_NAME = "helm-cp.localhost"
FOREIGN_HOST_NAME = "evil.test"  # a name a rebinding page's own Host would carry
VITE_SOURCE = "/src/main.ts"  # a file Vite serves itself, not through its proxy


def status_without_host(port: int, path: str) -> int:
    """HTTP/1.0 may leave Host out, which an HTTP/1.1 parser refuses before any app sees it; so this request reaches the gate."""
    with socket.create_connection((LOOPBACK, port), timeout=FETCH_SECONDS) as connection:
        connection.sendall(f"GET {path} HTTP/1.0\r\n\r\n".encode())
        status_line = connection.makefile("rb").readline()
    return int(status_line.split()[1])


def test_control_plane__when_a_request_names_a_host__then_only_a_loopback_name_with_the_public_port_is_answered(
    project, owner_environ, start_harness_web
):
    web = start_harness_web(project, owner_environ)
    port = web.port()
    api = web.record()["api_port"]
    # Vite answers any *.localhost and passes Host on unchanged, so those cases reach the API's own gate through it.
    # Vite refuses LOCALHOST before its proxy, so that case and a missing Host go to the API's socket directly.
    sent = {
        "the owner host": fetch(port, "/api/home", f"{OWNER_HOST_NAME}:{port}").status,
        "127.0.0.1": fetch(port, "/api/home", f"{LOOPBACK}:{port}").status,
        "localhost": fetch(port, "/api/home", f"localhost:{port}").status,
        "localhost one port up": fetch(port, "/api/home", f"localhost:{port + 1}").status,
        "a look-alike of the owner host": fetch(port, "/api/home", f"evil.{OWNER_HOST_NAME}:{port}").status,
        "a foreign host": fetch(port, "/api/home", f"{FOREIGN_HOST_NAME}:{port}").status,
        "a foreign host asking Vite": fetch(port, VITE_SOURCE, f"{FOREIGN_HOST_NAME}:{port}").status,
        "LOCALHOST, to the API": fetch(api, "/api/home", f"LOCALHOST:{port}").status,
        "no Host, to the API": status_without_host(api, "/api/home"),
        "a foreign host, to the API": fetch(api, "/api/home", f"{FOREIGN_HOST_NAME}:{api}").status,
        "the API's own port": fetch(api, "/api/home", f"{LOOPBACK}:{api}").status,
        # Without the gate in front of routing, a POST here is 405.
        "a POST from a foreign host, to the API": fetch(api, "/api/home", f"{FOREIGN_HOST_NAME}:{port}", "POST").status,
    }
    answered = {"the owner host", "127.0.0.1", "localhost"}
    assert sent == {case: HTTPStatus.OK if case in answered else HTTPStatus.FORBIDDEN for case in sent}

