"""What the browser can reach through the front-end server, and what the API refuses behind it: real Vite, real API."""

from __future__ import annotations

import json
import math
import socket
import time
from datetime import datetime
from http import HTTPStatus
from pathlib import Path
from urllib.parse import quote, urlencode

import pytest

from control_plane.tests.control_plane_runs import (
    FETCH_SECONDS,
    LOOPBACK,
    MEMORY_FOLDER,
    MODULE,
    ROADMAP,
    STOP_SECONDS,
    TEST_OWNER_KEY,
    UNLOCK_CODE,
    WEB_FOLDER,
    fetch,
    run_unlock,
    wait_until,
)
from harness_control_plane.owner.keys import KEY_NAME

pytestmark = pytest.mark.front_end

OWNER_HOST_NAME = "helm-cp.localhost"
FOREIGN_HOST_NAME = "evil.test"  # a name a rebinding page's own Host would carry
VITE_SOURCE = "/src/main.ts"  # a file Vite serves itself, not through its proxy
ATTEMPTS_LOG = Path(".claude") / "state" / "control-pane" / "attempts.jsonl"
FORM_TYPE = "application/x-www-form-urlencoded"
# Another dev server on the same machine: a loopback origin, so only a CORS policy that is off keeps it out.
OTHER_LOCAL_ORIGIN = "http://localhost:5173"
ALLOW_ORIGIN = "access-control-allow-origin"
CROSS_ORIGIN_PATHS = (VITE_SOURCE, "/api/home")  # Vite's own file, and a reply its proxy carries from the API
# Files inside the front end's own folder that Vite's default deny list keeps back; a list that drops them serves them.
WEB_SECRETS = {".npmrc": "//registry.npmjs.org/:_authToken=npm-test-token\n", "x.key": "-----BEGIN PRIVATE KEY-----\n",
               ".env.local": "VITE_TOKEN=local-test-token\n"}
FRONT_END_PAGE = b'<div id="app"></div>'
FEATURE_ID = ROADMAP["features"][0]["id"]  # a record the fixture project has
SEARCH_WORD = "invoice"  # a word of that record's title, so the search page lists it
CONFIG_FILES = ("/package.json", "/package-lock.json", "/tsconfig.json", "/vite.config.ts", "/vitest.config.ts", "/eslint.config.js")


def raw_file_path(file: Path) -> str:
    return "/@fs" + quote(str(file))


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


def test_owner_unlock__when_its_origin_is_not_the_owner_host_on_the_public_port__then_it_is_refused_for_its_origin(
    project, owner_environ, start_harness_web
):
    web = start_harness_web(project, owner_environ)
    port = web.port()
    record = web.record()
    api = record["api_port"]
    # The API refuses a code issued in the second it started, as it would one from before a restart.
    started = datetime.fromisoformat(record["started_at"]).timestamp()
    wait_until(lambda: time.time() >= math.ceil(started), STOP_SECONDS, "the second after the start")
    code = UNLOCK_CODE.search(run_unlock(project, owner_environ).stdout).group(1)
    body = urlencode({"code": code}).encode()
    form = {"Content-Type": FORM_TYPE}
    log = project / ATTEMPTS_LOG
    lines_before = log.read_text().splitlines() if log.exists() else []

    refused = fetch(port, "/api/owner/unlock", f"{OWNER_HOST_NAME}:{port}", "POST",
                    {**form, "Origin": f"http://{OWNER_HOST_NAME}:{api}"}, body)

    assert refused.status == 403
    added = log.read_text().splitlines()[len(lines_before):]
    assert [json.loads(line)["result"] for line in added] == ["refused: origin"]
    granted = fetch(port, "/api/owner/unlock", f"{OWNER_HOST_NAME}:{port}", "POST",
                    {**form, "Origin": f"http://{OWNER_HOST_NAME}:{port}"}, body)
    assert granted.status == 200, granted
    assert granted.headers["set-cookie"].startswith(f"cp_owner_{port}=")


def test_front_end_server__when_asked_for_a_file_outside_its_folder__then_it_refuses(
    project, owner_environ, start_harness_web
):
    (project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")
    port = start_harness_web(project, owner_environ).port()
    host = f"{LOOPBACK}:{port}"
    # The memory file is no secret, so only the folder rule keeps it back; Vite's deny list alone already refuses .env.
    for outside in (project / ".env", project / MEMORY_FOLDER / "STANDARD.md"):
        assert fetch(port, raw_file_path(outside), host).status == 403, outside.name
    assert fetch(port, VITE_SOURCE, host).status == 200


def test_front_end_server__when_asked_for_a_secret_file_inside_its_folder__then_it_refuses(
    project, owner_environ, start_harness_web
):
    for name, text in WEB_SECRETS.items():
        (project / WEB_FOLDER / name).write_text(text)
    port = start_harness_web(project, owner_environ).port()
    host = f"{LOOPBACK}:{port}"
    for name in WEB_SECRETS:
        assert fetch(port, raw_file_path(project / WEB_FOLDER / name), host).status == 403, name
    assert fetch(port, raw_file_path(project / WEB_FOLDER / "index.html"), host).status == 200


def test_front_end_server__when_another_origin_asks__then_no_reply_allows_it(project, owner_environ, start_harness_web):
    port = start_harness_web(project, owner_environ).port()
    allowed = {
        path: fetch(port, path, f"{LOOPBACK}:{port}", headers={"Origin": OTHER_LOCAL_ORIGIN}).headers.get(ALLOW_ORIGIN)
        for path in CROSS_ORIGIN_PATHS
    }
    assert allowed == dict.fromkeys(CROSS_ORIGIN_PATHS)


def test_page__when_the_browser_loads_it__then_it_cannot_be_framed(project, owner_environ, start_harness_web):
    port = start_harness_web(project, owner_environ).port()
    for path in ("/", "/design", "/no/such/screen", f"/modules/{MODULE}/board", VITE_SOURCE):
        reply = fetch(port, path, f"{LOOPBACK}:{port}")
        assert reply.status == 200, path
        assert "frame-ancestors 'none'" in reply.headers.get("content-security-policy", ""), path
        assert reply.headers.get("x-frame-options") == "DENY", path


# Every page a person may type or have bookmarked: the screens, an unknown path, and the old addresses that now show Not found.
FRONT_END_ADDRESSES = ("/", "/no/such/screen", f"/modules/{MODULE}/board", f"/board/{MODULE}", "/design", f"/tasks/{FEATURE_ID}",
                       f"/r/{FEATURE_ID}", f"//r//{FEATURE_ID}", "/questions", "/decisions", f"/search?q={SEARCH_WORD}", "/waiting", "/owner/unlock")


def drawn_by_the_front_end(port: int, path: str) -> bool:
    reply = fetch(port, path, f"{LOOPBACK}:{port}")
    return reply.status == HTTPStatus.OK and FRONT_END_PAGE in reply.body


def test_page__when_the_browser_asks_for_any_address_outside_the_api__then_the_front_end_answers(project, owner_environ, start_harness_web):
    port = start_harness_web(project, owner_environ).port()
    drawn = {path: drawn_by_the_front_end(port, path) for path in FRONT_END_ADDRESSES}
    assert drawn == dict.fromkeys(FRONT_END_ADDRESSES, True)


def test_front_end_server__when_asked_for_its_own_configuration__then_it_refuses(project, owner_environ, start_harness_web):
    # The secrets Vite's default deny list covers sit in the web folder, so a default dropped from `deny` goes red.
    for name, text in WEB_SECRETS.items():
        (project / WEB_FOLDER / name).write_text(text)
    asked = (*CONFIG_FILES, *(f"/{name}" for name in WEB_SECRETS))
    port = start_harness_web(project, owner_environ).port()
    statuses = {path: fetch(port, path, f"{LOOPBACK}:{port}").status for path in asked}
    assert statuses == dict.fromkeys(asked, HTTPStatus.FORBIDDEN)
