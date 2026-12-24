"""What the owner API's tests share: the real app over a real memory, asked on the owner host the way the front end asks it,
a login made from a freshly minted code, a clock the test moves, and a scripted `harness owner`. The scripted runner stands
above the CLI boundary, which test_owner_runner.py's real-CLI test and test_owner_flow.py's browser test cross."""

from __future__ import annotations

import asyncio
import json
import math
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response

from control_plane.tests.control_plane_runs import MEMORY_FOLDER, PUBLIC_PORT, REPOSITORY_ROOT, TEST_OWNER_KEY, memory_locations, opened
from control_plane.tests.loop_runs import in_own_loop
from control_plane.tests.owner_memory import OWNER_MEMORY_FILES, SHOWN_TAG, VERDICT_ON
from harness_control_plane.layout import HarnessLayout, ProjectLocations
from harness_control_plane.main import create_app
from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.forms import CliAction
from harness_control_plane.owner.keys import KEY_NAME, OwnerKey
from harness_control_plane.owner.unlock import UnlockCodes
from harness_control_plane.services.owner_port import CliPreview, CliRecord, CliResult, OwnerRunner
from harness_control_plane.settings import WebSettings
from kit.tests.helm_kit_runs import make_repo

ATTEMPTS_LOG = Path("control-pane") / "attempts.jsonl"  # below the project's state folder, written out so a moved log shows
OWNER_HOST = f"helm-cp.localhost:{PUBLIC_PORT}"
OWNER_ORIGIN = f"http://{OWNER_HOST}"
COOKIE_NAME = "cp_owner"
FORM_TYPE = "application/x-www-form-urlencoded"
# What a same-origin fetch from the owner host sends with every owner POST.
OWNER_POST_HEADERS = {"Host": OWNER_HOST, "Origin": OWNER_ORIGIN, "Content-Type": FORM_TYPE}
READ_ON_EVERY_REQUEST = 0
OWNER_API = "/api/owner"
UNLOCK, LOCK, PREVIEWS, WRITES = f"{OWNER_API}/unlock", f"{OWNER_API}/lock", f"{OWNER_API}/previews", f"{OWNER_API}/writes"
CHANGES = f"{OWNER_API}/changes"
SESSION, TARGETS, ACCESS = f"{OWNER_API}/session", f"{OWNER_API}/targets", "/api/access"
HOLD_SECONDS = 10  # the most a held write waits to be let go; past it the write raises, so the test fails


@pytest.fixture
def owner_key_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(KEY_NAME, TEST_OWNER_KEY)


@pytest.fixture
def no_owner_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """The developer's own shell may export a key; these cases are about a Control Plane started without one."""
    monkeypatch.delenv(KEY_NAME, raising=False)


@pytest.fixture
def owner_project(tmp_path: Path, git_environ: dict[str, str]) -> ProjectLocations:
    workspace = tmp_path / "project"
    return memory_locations(workspace, make_repo(workspace / MEMORY_FOLDER, git_environ, OWNER_MEMORY_FILES))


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
    settings = WebSettings(project=locations, port=PUBLIC_PORT, refresh_seconds=refresh_seconds)
    return create_app(settings, layout=HarnessLayout(root=REPOSITORY_ROOT), runner=runner, clock=clock)


def owner_client(app: FastAPI) -> TestClient:
    return opened(TestClient(app, base_url=OWNER_ORIGIN))


def fresh_code(now: float) -> str:
    """A code issued in the whole second at or after `now`: the server refuses one issued before the second it started in."""
    owner_key = OwnerKey.from_text(TEST_OWNER_KEY)
    assert owner_key is not None
    return UnlockCodes(owner_key).mint(math.ceil(now))


def post_form(client: TestClient, path: str, fields: dict[str, str], headers: dict[str, str] | None = None) -> Response:
    """A lone surrogate goes out as its percent-escaped bytes, as a hand-made POST could send it; no browser form would."""
    return client.post(path, content=urlencode(fields, errors="surrogatepass"), headers={**OWNER_POST_HEADERS, **(headers or {})})


def unlock(client: TestClient, code: str) -> Response:
    return post_form(client, UNLOCK, {"code": code})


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
    return OwnerLogin(cookie=cookie, csrf=granted.json()["csrf"])


def attempt_lines(locations: ProjectLocations) -> list[dict[str, Any]]:
    log = locations.state_dir / ATTEMPTS_LOG
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def attempt_results(locations: ProjectLocations) -> list[str]:
    return [line["result"] for line in attempt_lines(locations)]


def with_last_character_changed(text: str) -> str:
    """A token one character off: it cannot pass by accident, as an empty or random one might. A digit is swapped, not a letter's
    case, because unlock codes are read upper-cased and every token here is hex or Crockford, so a digit never reads the same."""
    return text[:-1] + ("1" if text[-1] != "1" else "2")


def run_as_shown(runner: OwnerRunner, action: CliAction) -> CliResult:
    """An answer or a verdict as the page sends one: previewed, then written with the digest of what that preview showed."""
    previewed = in_own_loop(runner.run(action, dry_run=True))
    return in_own_loop(runner.run(action, dry_run=False, shown_sha256=previewed.preview_digest()))


class RunnerCall(FrozenModel):
    action: CliAction
    dry_run: bool


PREVIEWED = CliResult(status="preview", rec_tag=SHOWN_TAG, preview=CliPreview(statement="ok", files=[f"decisions/{VERDICT_ON}.md"],
                                                                              source=f"the owner via control plane; {SHOWN_TAG}"))
WRITTEN = CliResult(status="written", rec_tag=SHOWN_TAG, commits=["c0ffee1"], echo=f"Recorded via control plane: {VERDICT_ON} = 'ok'",
                    records=[CliRecord(step="verdict", id=VERDICT_ON, commit="c0ffee1")])


class ScriptedRunner:
    """Answers a dry run and a write as scripted and records every call; `on_write` stands for what the write changes in memory.
    A `held` runner keeps each write running until the test sets `release_writes`, as a slow CLI would; unreleased after
    HOLD_SECONDS, the write raises instead of answering."""

    def __init__(self, previewed: CliResult = PREVIEWED, written: CliResult = WRITTEN, on_write: Callable[[], None] = lambda: None,
                 held: bool = False) -> None:
        self.previewed = previewed
        self.written = written
        self.on_write = on_write
        self.calls: list[RunnerCall] = []
        self.write_started = threading.Event()
        self.release_writes = threading.Event()
        if not held:
            self.release_writes.set()

    async def run(self, action: CliAction, dry_run: bool, shown_sha256: str = "") -> CliResult:
        self.calls.append(RunnerCall(action=action, dry_run=dry_run))
        if dry_run:
            return self.previewed
        self.write_started.set()
        if not self.release_writes.is_set() and not await asyncio.to_thread(self.release_writes.wait, HOLD_SECONDS):
            raise TimeoutError("the test never let the held write go")
        self.on_write()
        return self.written

    async def finish_writes(self) -> None:
        """A scripted write leaves no child to wait for."""

    def writes(self) -> list[RunnerCall]:
        return [call for call in self.calls if not call.dry_run]
