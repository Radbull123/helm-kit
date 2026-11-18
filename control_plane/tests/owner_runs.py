"""What the owner API's tests share: the real app over a real memory, asked on the owner host the way the front end asks it,
a login made from a freshly minted code, and a clock the test moves. The scripted `harness owner` is allowed above the CLI
boundary because test_owner_runner.py's real-CLI test and the slice's e2e cross it."""

from __future__ import annotations

import json
import math
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from fastapi import FastAPI
from httpx2 import Response
from starlette.testclient import TestClient

from control_plane.tests.control_plane_runs import PUBLIC_PORT, REPOSITORY_ROOT, TEST_OWNER_KEY
from harness_control_plane.app import create_app
from harness_control_plane.layout import HarnessLayout, ProjectLocations
from harness_control_plane.models import FrozenModel
from harness_control_plane.origin import PublicOrigin
from harness_control_plane.owner.forms import OwnerAction
from harness_control_plane.owner.keys import OwnerKey
from harness_control_plane.owner.runner import CliPreview, CliRecord, CliResult, OwnerRunner
from harness_control_plane.owner.unlock import UnlockCodes
from harness_control_plane.settings import WebSettings

OWNER_HOST = f"helm-cp.localhost:{PUBLIC_PORT}"
OWNER_ORIGIN = f"http://{OWNER_HOST}"
COOKIE_NAME = f"cp_owner_{PUBLIC_PORT}"
FORM_TYPE = "application/x-www-form-urlencoded"
# What a same-origin fetch from the owner host sends with every owner POST.
OWNER_POST_HEADERS = {"Host": OWNER_HOST, "Origin": OWNER_ORIGIN, "Content-Type": FORM_TYPE}
ATTEMPTS_LOG = Path(".claude") / "state" / "control-pane" / "attempts.jsonl"
READ_ON_EVERY_REQUEST = 0


class MovableClock:
    """The app's clock, from a whole second at or after the wall clock: a code minted from it is fresh, and a token issued at it
    is exactly as old as the test says; it moves only when the test moves it."""

    def __init__(self) -> None:
        self.now = float(math.ceil(time.time()))

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def owner_app(locations: ProjectLocations, runner: OwnerRunner | None = None, clock: Callable[[], float] = time.time,
              refresh_seconds: float = READ_ON_EVERY_REQUEST) -> FastAPI:
    """The real app over a real memory at a public port nothing binds; the owner key comes from the test's environment."""
    settings = WebSettings(project=locations, refresh_seconds=refresh_seconds)
    return create_app(settings, PublicOrigin(port=PUBLIC_PORT), layout=HarnessLayout(root=REPOSITORY_ROOT), runner=runner, clock=clock)


def owner_client(app: FastAPI) -> TestClient:
    return TestClient(app, base_url=OWNER_ORIGIN)


def fresh_code(now: float) -> str:
    """A code issued in the whole second at or after `now`: the server refuses one issued before the second it started in."""
    owner_key = OwnerKey.from_text(TEST_OWNER_KEY)
    assert owner_key is not None
    return UnlockCodes(owner_key).mint(math.ceil(now))


def post_form(client: TestClient, path: str, fields: dict[str, str], headers: dict[str, str] | None = None) -> Response:
    return client.post(path, content=urlencode(fields), headers={**OWNER_POST_HEADERS, **(headers or {})})


def unlock(client: TestClient, code: str) -> Response:
    return post_form(client, "/api/owner/unlock", {"code": code})


class OwnerLogin(FrozenModel):
    """What the owner's browser holds after a granted unlock: the cookie, and the CSRF token the reply gave."""

    cookie: str
    csrf: str

    def headers(self) -> dict[str, str]:
        return {"Cookie": f"{COOKIE_NAME}={self.cookie}"}


def log_in(client: TestClient, now: float) -> OwnerLogin:
    granted = unlock(client, fresh_code(now))
    assert granted.status_code == 200, granted.text
    cookie = granted.cookies[COOKIE_NAME]
    client.cookies.clear()  # each request below names the cookie it sends
    return OwnerLogin(cookie=cookie, csrf=granted.json()["view"]["csrf"])


def attempt_lines(locations: ProjectLocations) -> list[dict[str, Any]]:
    log = locations.workspace_root / ATTEMPTS_LOG
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def attempt_results(locations: ProjectLocations) -> list[str]:
    return [line["result"] for line in attempt_lines(locations)]


def with_last_character_changed(text: str) -> str:
    """A token one character off: it cannot pass by accident, as an empty or random one might. A digit is swapped, not a letter's
    case, because unlock codes are read upper-cased and every token here is hex or Crockford, so a digit never reads the same."""
    return text[:-1] + ("1" if text[-1] != "1" else "2")


class RunnerCall(FrozenModel):
    action: OwnerAction
    dry_run: bool


PREVIEWED = CliResult(status="preview", rec_tag="rec:dd0a9124",
                      preview=CliPreview(statement="ok", files=["decisions/D-CTO-0007.md"], source="Mira via control plane; rec:dd0a9124"))
WRITTEN = CliResult(status="written", rec_tag="rec:dd0a9124", commits=["c0ffee1"], echo="Recorded via control plane: D-CTO-0007 = 'ok'",
                    records=[CliRecord(step="verdict", id="D-CTO-0007", commit="c0ffee1")])


class ScriptedRunner:
    """Answers a dry run and a write as scripted and records every call; `on_write` stands for what the write changes in memory."""

    def __init__(self, previewed: CliResult = PREVIEWED, written: CliResult = WRITTEN, on_write: Callable[[], None] = lambda: None) -> None:
        self.previewed = previewed
        self.written = written
        self.on_write = on_write
        self.calls: list[RunnerCall] = []

    def run(self, action: OwnerAction, dry_run: bool) -> CliResult:
        self.calls.append(RunnerCall(action=action, dry_run=dry_run))
        if dry_run:
            return self.previewed
        self.on_write()
        return self.written

    def writes(self) -> list[RunnerCall]:
        return [call for call in self.calls if not call.dry_run]
