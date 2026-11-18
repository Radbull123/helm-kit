"""The owner's API through the real app, over a real memory, on the owner host: the login, the writes and their refusals,
each with the one attempts-log line it leaves."""

from __future__ import annotations

import math
import time
from http.cookies import SimpleCookie
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from control_plane.tests.control_plane_runs import TEST_OWNER_KEY
from control_plane.tests.owner_runs import (
    COOKIE_NAME,
    MovableClock,
    attempt_results,
    fresh_code,
    log_in,
    owner_app,
    owner_client,
    post_form,
    unlock,
)
from harness_control_plane.owner.keys import KEY_NAME, MIN_KEY_BYTES, OwnerKey
from harness_control_plane.owner.unlock import UnlockCodes

SESSION = "/api/owner/session"
LOCK = "/api/owner/lock"
UNLOCK_ROUTE_END = "/unlock"
OTHER_KEY_TEXT = "o" * MIN_KEY_BYTES
NOT_A_CODE = "not-a-code"
LONGER_THAN_A_CODE_LIVES = 10 * 60  # a code lives 5 minutes (I6)


@pytest.fixture
def owner_key_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(KEY_NAME, TEST_OWNER_KEY)


@pytest.fixture
def no_owner_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """The developer's own shell may export a key; these cases are about a Control Plane started without one."""
    monkeypatch.delenv(KEY_NAME, raising=False)


def test_owner_write__when_there_is_no_owner_key__then_every_owner_post_but_unlock_is_not_allowed(read_memory_project, no_owner_key):
    app = owner_app(read_memory_project)
    # The document lists every route the API serves; FastAPI 0.162 puts an included router in app.routes as one _IncludedRouter.
    writes = [path for path, operations in app.openapi()["paths"].items() if "post" in operations and not path.endswith(UNLOCK_ROUTE_END)]
    client = owner_client(app)

    answered = {path: post_form(client, path, {"csrf": "any"}).status_code for path in writes}

    assert LOCK in answered
    assert answered == dict.fromkeys(writes, 405)


def test_unlock__when_there_is_no_owner_key__then_it_is_not_found(read_memory_project, no_owner_key):
    reply = unlock(owner_client(owner_app(read_memory_project)), fresh_code(time.time()))
    assert (reply.status_code, reply.json()) == (404, {"schema": 2, "error": "not found"})


def test_owner_session__when_there_is_no_owner_key__then_it_is_off_naming_where_the_key_goes(read_memory_project, no_owner_key):
    reply = owner_client(owner_app(read_memory_project)).get(SESSION)
    view = reply.json()["view"]
    assert (reply.status_code, view["state"], view["csrf"], view["unlock_url"]) == (200, "off", "", "")
    assert Path(view["env_file"]).expanduser().resolve() == (read_memory_project.workspace_root / ".env").resolve()


def test_unlock__when_granted__then_its_cookie_is_httponly_samesite_strict_for_every_path(read_memory_project, owner_key_set):
    granted = unlock(owner_client(owner_app(read_memory_project)), fresh_code(time.time()))
    attributes = {part.strip().lower() for part in granted.headers["set-cookie"].split(";")[1:]}
    assert granted.status_code == 200, granted.text
    assert {"httponly", "samesite=strict", "path=/"} <= attributes


def code_made_with_another_key(client: TestClient, clock: MovableClock) -> str:
    other_key = OwnerKey.from_text(OTHER_KEY_TEXT)
    assert other_key is not None
    return UnlockCodes(other_key).mint(math.ceil(clock.now))


def text_that_is_no_code(client: TestClient, clock: MovableClock) -> str:
    return NOT_A_CODE


def code_older_than_it_lives(client: TestClient, clock: MovableClock) -> str:
    code = fresh_code(clock.now)
    clock.advance(LONGER_THAN_A_CODE_LIVES)
    return code


def code_used_before(client: TestClient, clock: MovableClock) -> str:
    code = fresh_code(clock.now)
    assert unlock(client, code).status_code == 200
    client.cookies.clear()
    return code


def code_while_a_login_is_active(client: TestClient, clock: MovableClock) -> str:
    assert unlock(client, fresh_code(clock.now)).status_code == 200
    client.cookies.clear()
    return fresh_code(clock.now + 1)  # a second later, so it is another code, not the same one used again


@pytest.mark.parametrize(("typed", "status", "error"), [
    pytest.param(code_made_with_another_key, 403, "refused: forged", id="made with another key"),
    pytest.param(text_that_is_no_code, 400, "refused: malformed", id="not a code"),
    pytest.param(code_older_than_it_lives, 403, "refused: expired", id="older than five minutes"),
    pytest.param(code_used_before, 403, "refused: used", id="used before"),
    pytest.param(code_while_a_login_is_active, 409, "refused: login active", id="a login is active"),
])
def test_unlock__when_the_code_is_refused__then_it_starts_no_login_naming_why_in_one_log_line(
    read_memory_project, owner_key_set, typed, status, error
):
    clock = MovableClock()
    client = owner_client(owner_app(read_memory_project, clock=clock))
    code = typed(client, clock)
    lines_before = len(attempt_results(read_memory_project))

    refused = unlock(client, code)

    assert (refused.status_code, refused.json()["error"]) == (status, error)
    assert "set-cookie" not in refused.headers
    assert attempt_results(read_memory_project)[lines_before:] == [error]


def test_lock__when_the_owner_locks__then_nothing_of_the_login_is_left(read_memory_project, owner_key_set):
    client = owner_client(owner_app(read_memory_project))
    login = log_in(client, time.time())

    locked = post_form(client, LOCK, {"csrf": login.csrf}, login.headers())

    cleared = SimpleCookie(locked.headers["set-cookie"])[COOKIE_NAME]
    assert (locked.status_code, locked.json()["view"]["state"]) == (200, "locked")
    assert (cleared.value, cleared["max-age"]) == ("", "0")
    assert client.get(SESSION, headers=login.headers()).json()["view"]["state"] == "locked"
