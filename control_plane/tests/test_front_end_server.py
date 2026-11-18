"""What the browser can reach through the front-end server, and what the API refuses behind it: real Vite, real API."""

from __future__ import annotations

import json
import math
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlencode

import pytest

from control_plane.tests.control_plane_runs import (
    LOOPBACK,
    MEMORY_FOLDER,
    MODULE,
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


def raw_file_path(file: Path) -> str:
    return "/@fs" + quote(str(file))


def test_control_plane__when_a_request_names_a_host_that_is_not_its_own__then_it_is_refused(
    project, owner_environ, start_harness_web
):
    web = start_harness_web(project, owner_environ)
    port = web.port()
    api = web.record()["api_port"]
    assert fetch(port, "/api/home", f"{OWNER_HOST_NAME}:{port}").status == 200
    assert fetch(port, "/api/home", f"{FOREIGN_HOST_NAME}:{port}").status == 403
    assert fetch(port, VITE_SOURCE, f"{FOREIGN_HOST_NAME}:{port}").status == 403
    assert fetch(api, "/api/home", f"{FOREIGN_HOST_NAME}:{api}").status == 403
    assert fetch(api, "/api/home", f"{LOOPBACK}:{api}").status == 403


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

    refused = fetch(port, "/owner/unlock", f"{OWNER_HOST_NAME}:{port}", "POST",
                    {**form, "Origin": f"http://{OWNER_HOST_NAME}:{api}"}, body)

    assert refused.status == 403
    added = log.read_text().splitlines()[len(lines_before):]
    assert [json.loads(line)["result"] for line in added] == ["refused: origin"]
    granted = fetch(port, "/owner/unlock", f"{OWNER_HOST_NAME}:{port}", "POST",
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
    for path in ("/", f"/board/{MODULE}", VITE_SOURCE):
        reply = fetch(port, path, f"{LOOPBACK}:{port}")
        assert reply.status == 200, path
        assert "frame-ancestors 'none'" in reply.headers.get("content-security-policy", ""), path
        assert reply.headers.get("x-frame-options") == "DENY", path
