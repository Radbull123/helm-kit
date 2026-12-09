"""What the browser can reach through the front-end server, and what the API refuses behind it: real Vite, real API."""

from __future__ import annotations

import contextlib
import http.server
import json
import math
import os
import re
import socket
import subprocess
import threading
import time
from http import HTTPStatus
from pathlib import Path
from urllib.parse import quote, urlencode

import pytest

from control_plane.tests.control_plane_runs import (
    FETCH_SECONDS,
    LOOPBACK,
    MEMORY_FOLDER,
    MODULE,
    OTHER_PORT,
    REPOSITORY_ROOT,
    START_SECONDS,
    STOP_SECONDS,
    TEST_OWNER_KEY,
    UNLOCK_CODE,
    WEB_FOLDER,
    accepts,
    fetch,
    free_ports,
    run_unlock,
    start_front_end,
    stop_in_session,
    wait_until,
)
from harness_control_plane.owner.keys import KEY_NAME

pytestmark = pytest.mark.front_end

OWNER_HOST_NAME = "helm-cp.localhost"
PROJECT_ATTEMPTS_LOG = Path(".harness") / "state" / "control-pane" / "attempts.jsonl"
FORM_TYPE = "application/x-www-form-urlencoded"
FOREIGN_HOST_NAME = "evil.test"  # a name a rebinding page's own Host would carry
VITE_SOURCE = "/src/main.ts"  # a file Vite serves itself, not through its proxy
# Another dev server on the same machine: a loopback origin, so only a CORS policy that is off keeps it out.
OTHER_LOCAL_ORIGIN = "http://localhost:5173"
ALLOW_ORIGIN = "access-control-allow-origin"
CROSS_ORIGIN_PATHS = (VITE_SOURCE, "/api/memory")  # Vite's own file, and a reply its proxy carries from the API
# Files inside the front end's own folder that Vite's default deny list keeps back; a list that drops them serves them.
WEB_SECRETS = {".npmrc": "//registry.npmjs.org/:_authToken=npm-test-token\n", "x.key": "-----BEGIN PRIVATE KEY-----\n",
               ".env.local": "VITE_TOKEN=local-test-token\n"}
CONFIGURATION_PATHS = ("/package.json", "/package-lock.json", "/tsconfig.json", "/vite.config.ts", "/vitest.config.ts", "/eslint.config.js")


def raw_file_path(file: Path) -> str:
    return "/@fs" + quote(str(file))


def status_without_host(port: int, path: str) -> int:
    """HTTP/1.0 may leave Host out, which an HTTP/1.1 parser refuses before any app sees it; so this request reaches the gate."""
    with socket.create_connection((LOOPBACK, port), timeout=FETCH_SECONDS) as connection:
        connection.sendall(f"GET {path} HTTP/1.0\r\n\r\n".encode())
        status_line = connection.makefile("rb").readline()
    return int(status_line.split()[1])


def test_control_plane__when_a_request_names_a_host__then_only_a_loopback_name_with_the_public_port_is_answered(
    project, owner_environ, start_control_plane
):
    web = start_control_plane(project, owner_environ)
    port = web.web_port
    api = web.api_port
    # Vite answers any *.localhost and passes Host on unchanged, so those cases reach the API's own gate through it.
    # Vite refuses LOCALHOST before its proxy, so that case and a missing Host go to the API's socket directly.
    sent = {
        "the owner host": fetch(port, "/api/memory", f"{OWNER_HOST_NAME}:{port}").status,
        "127.0.0.1": fetch(port, "/api/memory", f"{LOOPBACK}:{port}").status,
        "localhost": fetch(port, "/api/memory", f"localhost:{port}").status,
        "localhost one port up": fetch(port, "/api/memory", f"localhost:{port + 1}").status,
        "a look-alike of the owner host": fetch(port, "/api/memory", f"evil.{OWNER_HOST_NAME}:{port}").status,
        "a foreign host": fetch(port, "/api/memory", f"{FOREIGN_HOST_NAME}:{port}").status,
        "a foreign host asking Vite": fetch(port, VITE_SOURCE, f"{FOREIGN_HOST_NAME}:{port}").status,
        "LOCALHOST, to the API": fetch(api, "/api/memory", f"LOCALHOST:{port}").status,
        "no Host, to the API": status_without_host(api, "/api/memory"),
        "a foreign host, to the API": fetch(api, "/api/memory", f"{FOREIGN_HOST_NAME}:{api}").status,
        "the API's own port": fetch(api, "/api/memory", f"{LOOPBACK}:{api}").status,
        # Without the gate in front of routing, a POST here is 405.
        "a POST from a foreign host, to the API": fetch(api, "/api/memory", f"{FOREIGN_HOST_NAME}:{port}", "POST").status,
    }
    answered = {"the owner host", "127.0.0.1", "localhost"}
    assert sent == {case: HTTPStatus.OK if case in answered else HTTPStatus.FORBIDDEN for case in sent}



def test_owner_unlock__when_its_origin_is_not_the_owner_host_on_the_public_port__then_it_is_refused_for_its_origin(
    project, owner_environ, start_control_plane
):
    web = start_control_plane(project, owner_environ)
    port = web.web_port
    api = web.api_port
    # The API refuses a code issued in the second it started, as it would one from before a restart.
    started = web.started_at
    wait_until(lambda: time.time() >= math.ceil(started), STOP_SECONDS, "the second after the start")
    code = UNLOCK_CODE.search(run_unlock(project, owner_environ, port).stdout).group(1)
    body = urlencode({"code": code}).encode()
    form = {"Content-Type": FORM_TYPE, "Sec-Fetch-Site": "same-origin"}
    log = project / PROJECT_ATTEMPTS_LOG
    lines_before = log.read_text().splitlines() if log.exists() else []

    refused = fetch(port, "/api/owner/unlock", f"{OWNER_HOST_NAME}:{port}", "POST",
                    {**form, "Origin": f"http://{OWNER_HOST_NAME}:{api}"}, body)

    assert refused.status == 403
    added = log.read_text().splitlines()[len(lines_before):]
    assert [json.loads(line)["result"] for line in added] == ["refused: origin"]
    granted = fetch(port, "/api/owner/unlock", f"{OWNER_HOST_NAME}:{port}", "POST",
                    {**form, "Origin": f"http://{OWNER_HOST_NAME}:{port}"}, body)
    assert granted.status == 200, granted
    assert granted.headers["set-cookie"].startswith("cp_owner=")


def test_front_end_server__when_asked_for_a_file_outside_its_folder__then_it_refuses(
    project, owner_environ, start_control_plane
):
    (project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")
    port = start_control_plane(project, owner_environ).web_port
    host = f"{LOOPBACK}:{port}"
    # The memory file is no secret, so only the folder rule keeps it back; Vite's deny list alone already refuses .env.
    for outside in (project / ".env", project / MEMORY_FOLDER / "STANDARD.md"):
        assert fetch(port, raw_file_path(outside), host).status == 403, outside.name
    assert fetch(port, VITE_SOURCE, host).status == 200


def test_front_end_server__when_asked_for_a_secret_file_inside_its_folder__then_it_refuses(
    project, owner_environ, start_control_plane
):
    for name, text in WEB_SECRETS.items():
        (project / WEB_FOLDER / name).write_text(text)
    port = start_control_plane(project, owner_environ).web_port
    host = f"{LOOPBACK}:{port}"
    for name in WEB_SECRETS:
        assert fetch(port, raw_file_path(project / WEB_FOLDER / name), host).status == 403, name
    assert fetch(port, raw_file_path(project / WEB_FOLDER / "index.html"), host).status == 200


def test_front_end_server__when_another_origin_asks__then_no_reply_allows_it(project, owner_environ, start_control_plane):
    port = start_control_plane(project, owner_environ).web_port
    allowed = {
        path: fetch(port, path, f"{LOOPBACK}:{port}", headers={"Origin": OTHER_LOCAL_ORIGIN}).headers.get(ALLOW_ORIGIN)
        for path in CROSS_ORIGIN_PATHS
    }
    assert allowed == dict.fromkeys(CROSS_ORIGIN_PATHS)


def test_page__when_the_browser_loads_it__then_it_cannot_be_framed(project, owner_environ, start_control_plane):
    port = start_control_plane(project, owner_environ).web_port
    for path in ("/", "/no/such/screen", f"/modules/{MODULE}/board", VITE_SOURCE):
        reply = fetch(port, path, f"{LOOPBACK}:{port}")
        assert reply.status == 200, path
        assert "frame-ancestors 'none'" in reply.headers.get("content-security-policy", ""), path
        assert reply.headers.get("x-frame-options") == "DENY", path


def test_front_end_server__when_asked_for_its_own_configuration__then_it_refuses(project, owner_environ, start_control_plane):
    # The secrets Vite's default deny list covers sit in the web folder, so a default dropped from `deny` goes red.
    for name, text in WEB_SECRETS.items():
        (project / WEB_FOLDER / name).write_text(text)
    # A file the folder lacks falls back to the app's page, so each one asked for must exist to reach the deny rule.
    for path in CONFIGURATION_PATHS:
        config_file = project / WEB_FOLDER / path.lstrip("/")
        if not config_file.exists():
            config_file.write_text("{}\n")
    asked = (*CONFIGURATION_PATHS, *(f"/{name}" for name in WEB_SECRETS))
    port = start_control_plane(project, owner_environ).web_port
    statuses = {path: fetch(port, path, f"{LOOPBACK}:{port}").status for path in asked}
    assert statuses == dict.fromkeys(asked, HTTPStatus.FORBIDDEN)


FRONT_END_SETTINGS = {"HELM_WEB_HOST": LOOPBACK, "HELM_WEB_PORT": str(OTHER_PORT), "HELM_CP_API_ORIGIN": f"http://{LOOPBACK}:{OTHER_PORT + 1}"}


@pytest.mark.parametrize("missing", list(FRONT_END_SETTINGS))
def test_front_end__when_a_setting_it_needs_is_missing__then_it_refuses_to_start_naming_it(project, owner_environ, missing):
    environ = {"PATH": owner_environ["PATH"], "HOME": owner_environ["HOME"],
               **{name: value for name, value in FRONT_END_SETTINGS.items() if name != missing}}

    started = subprocess.run(["node", "node_modules/vite/bin/vite.js"], cwd=project / WEB_FOLDER, env=environ,
                             capture_output=True, text=True, timeout=START_SECONDS, check=False)

    assert started.returncode != 0
    assert f"{missing} is not set" in started.stdout + started.stderr


CROSS_SITE_NAVIGATION = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"}
VITE_CLIENT = "/@vite/client"  # served by Vite itself, whatever the app's sources hold


@pytest.mark.parametrize("headers", [{}, CROSS_SITE_NAVIGATION], ids=["same origin", "a navigation from another site"])
def test_front_end_server__when_a_page_asks_it_to_open_a_file_in_the_editor__then_it_answers_not_found(
    project, owner_environ, start_control_plane, tmp_path, headers
):
    file_to_open = tmp_path / "opened-by-a-page.txt"
    file_to_open.write_text("x")
    port = start_control_plane(project, owner_environ).web_port
    reply = fetch(port, f"/__open-in-editor?file={quote(str(file_to_open))}", f"{LOOPBACK}:{port}", headers=headers)
    assert reply.status == HTTPStatus.NOT_FOUND


@pytest.mark.parametrize(("host_name", "status"), [(FOREIGN_HOST_NAME, HTTPStatus.FORBIDDEN), (OWNER_HOST_NAME, HTTPStatus.OK)],
                         ids=["a host outside the allowed set", "the owner host"])
def test_front_end_server__when_a_request_names_a_host__then_vite_answers_only_the_hosts_it_allows(
    project, owner_environ, start_control_plane, host_name, status
):
    # Vite already answers any *.localhost name, so the owner-host case only guards against a change in Vite's default.
    port = start_control_plane(project, owner_environ).web_port
    assert fetch(port, VITE_CLIENT, f"{host_name}:{port}").status == status


FRONT_END_PAGE = b'<div id="app"></div>'
# Every address but /api is the app's: the server's old page addresses too, which open its Not found screen.
APP_PATHS = ["/", "/questions", f"/questions?module={MODULE}", "/decisions", "/search?q=invoice", f"/modules/{MODULE}/board",
             "/questions/Q-billing-9001", "/decisions/D-T-9001", "/tasks/BIL-001", "/waiting", "/waiting?type=decision&type=held-default",
             "/nothing", "/design", "/design/", f"/board/{MODULE}", "/r/BIL-001", "/owner/unlock", "/apiary"]


def drawn_by_the_app(port: int, path: str) -> bool:
    return FRONT_END_PAGE in fetch(port, path, f"{LOOPBACK}:{port}").body


def test_page__when_asked_through_the_front_end__then_the_app_draws_every_address_the_old_server_ones_included(
    project, owner_environ, start_control_plane
):
    port = start_control_plane(project, owner_environ).web_port
    assert {path: drawn_by_the_app(port, path) for path in APP_PATHS} == dict.fromkeys(APP_PATHS, True)


class HeaderRecorder(http.server.BaseHTTPRequestHandler):
    """The API's stand-in for V6: the upstream is not the boundary under test, the proxy in front of it is."""

    server: RecordingServer

    def do_GET(self) -> None:
        self.server.seen = {name.lower(): value for name, value in self.headers.items()}
        self.send_response(HTTPStatus.OK)
        self.end_headers()

    def log_message(self, *_: object) -> None:
        return


class RecordingServer(http.server.ThreadingHTTPServer):
    """Keeps the headers of the last request it served, so each test reads its own recorder's."""

    def __init__(self) -> None:
        super().__init__((LOOPBACK, 0), HeaderRecorder)
        self.seen: dict[str, str] = {}


def test_api_proxy__when_the_browser_asks__then_the_api_sees_its_own_host_origin_and_fetch_site():
    # Undone last-in first-out: the front end stops, then the recorder's loop, then its listening socket closes.
    with contextlib.ExitStack() as cleanup:
        recorder = cleanup.enter_context(RecordingServer())
        threading.Thread(target=recorder.serve_forever, daemon=True).start()
        cleanup.callback(recorder.shutdown)
        port = free_ports(1)[0]
        front_end = start_front_end(REPOSITORY_ROOT / "control_plane" / "web", os.environ, port, f"http://{LOOPBACK}:{recorder.server_address[1]}")
        cleanup.callback(stop_in_session, front_end)
        wait_until(lambda: accepts(LOOPBACK, port), START_SECONDS, "the front end listening")
        sent = {"origin": f"http://{LOOPBACK}:{port}", "sec-fetch-site": "same-origin"}
        fetch(port, "/api/anything", f"{LOOPBACK}:{port}", headers=sent)
    seen = {name: recorder.seen.get(name) for name in ("host", "origin", "sec-fetch-site")}
    assert seen == {"host": f"{LOOPBACK}:{port}", **sent}


CROSS_SITE_SCRIPT = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "no-cors", "Sec-Fetch-Dest": "script"}
SAME_ORIGIN_SCRIPT = {"Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "no-cors", "Sec-Fetch-Dest": "script"}
# Another port on this machine: the browser calls it the same site, since a site ignores the port.
SAME_SITE_SCRIPT = {"Sec-Fetch-Site": "same-site", "Sec-Fetch-Mode": "no-cors", "Sec-Fetch-Dest": "script"}


def test_front_end_server__when_another_site_asks_for_its_paths__then_only_a_navigation_to_a_page_is_answered(
    project, owner_environ, start_control_plane
):
    port = start_control_plane(project, owner_environ).web_port
    host = f"{LOOPBACK}:{port}"
    index_file = raw_file_path(project / WEB_FOLDER / "index.html")
    asked = {
        "/@vite/client from another site": (fetch(port, VITE_CLIENT, host, headers=CROSS_SITE_SCRIPT).status, HTTPStatus.FORBIDDEN),
        "/src/main.ts from another site": (fetch(port, VITE_SOURCE, host, headers=CROSS_SITE_SCRIPT).status, HTTPStatus.FORBIDDEN),
        "/@fs index.html from another site": (fetch(port, index_file, host, headers=CROSS_SITE_SCRIPT).status, HTTPStatus.FORBIDDEN),
        "/api/memory from another site": (fetch(port, "/api/memory", host, headers=CROSS_SITE_SCRIPT).status, HTTPStatus.FORBIDDEN),
        "a navigation to a record from another site": (fetch(port, "/decisions/D-T-9001", host, headers=CROSS_SITE_NAVIGATION).status, HTTPStatus.OK),
        "/@vite/client from another port on this machine": (fetch(port, VITE_CLIENT, host, headers=SAME_SITE_SCRIPT).status,
                                                             HTTPStatus.FORBIDDEN),
        "/@vite/client from the app itself": (fetch(port, VITE_CLIENT, host, headers=SAME_ORIGIN_SCRIPT).status, HTTPStatus.OK),
    }
    assert {case: got for case, (got, _) in asked.items()} == {case: wanted for case, (_, wanted) in asked.items()}


WS_KEY = "dGhlIHNhbXBsZSBub25jZQ=="  # RFC 6455's sample key
SWITCHING = b"HTTP/1.1 101"
TOKEN = re.compile(rb'wsToken = "([^"]+)"')  # the token Vite writes into /@vite/client


def upgrade_answer(port: int, origin: str, token: str) -> bytes:
    """The first bytes Vite answers a WebSocket upgrade with; b"" when it closes the socket unanswered."""
    request = (f"GET /?token={token} HTTP/1.1\r\nHost: {LOOPBACK}:{port}\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n"
               f"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: {WS_KEY}\r\nSec-WebSocket-Protocol: vite-hmr\r\nOrigin: {origin}\r\n\r\n")
    with socket.create_connection((LOOPBACK, port), timeout=FETCH_SECONDS) as connection:
        connection.sendall(request.encode())
        try:
            return connection.recv(len(SWITCHING))
        except ConnectionResetError:
            return b""


@pytest.mark.parametrize(("origin", "opens"), [(f"http://{LOOPBACK}:{{port}}", True), (f"http://{OWNER_HOST_NAME}:{{port}}", True),
                                               (f"http://{FOREIGN_HOST_NAME}", False)], ids=["127.0.0.1", "the owner host", "another site"])
def test_hmr_socket__when_a_page_opens_it__then_only_the_control_plane_s_own_origins_get_101(
    project, owner_environ, start_control_plane, origin, opens
):
    port = start_control_plane(project, owner_environ).web_port
    token = TOKEN.search(fetch(port, VITE_CLIENT, f"{LOOPBACK}:{port}").body).group(1).decode()
    assert upgrade_answer(port, origin.format(port=port), token).startswith(SWITCHING) is opens
