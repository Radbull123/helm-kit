"""The owner's API through the real app, over a real memory, on the owner host: the login, the writes and their refusals, each
with the one attempts-log line it leaves."""

from __future__ import annotations

import math
import re
import time
from datetime import UTC, datetime
from http.cookies import SimpleCookie
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from control_plane.tests.control_plane_runs import PUBLIC_PORT, TEST_OWNER_KEY
from control_plane.tests.owner_runs import (  # noqa: F401 - a fixture registers by being imported
    ACCESS,
    COOKIE_NAME,
    LOCK,
    OWNER_API,
    OWNER_HOST,
    OWNER_POST_HEADERS,
    SESSION,
    UNLOCK,
    MovableClock,
    attempt_results,
    fresh_code,
    log_in,
    no_owner_key,
    owner_app,
    owner_client,
    owner_key_set,
    owner_project,
    post_form,
    unlock,
)
from harness_control_plane.owner.keys import KEY_NAME, MIN_KEY_BYTES, OwnerKey
from harness_control_plane.owner.unlock import UnlockCodes


def test_owner_write__when_there_is_no_owner_key__then_every_owner_post_but_unlock_is_not_allowed(owner_project, no_owner_key):
    app = owner_app(owner_project)
    # The document lists every route the API serves, so an owner POST added later is asked here too.
    writes = [path for path, operations in app.openapi()["paths"].items() if path.startswith(OWNER_API) and "post" in operations and path != UNLOCK]
    client = owner_client(app)

    answered = {path: (reply.status_code, reply.headers.get("allow")) for path in writes for reply in [post_form(client, path, {"csrf": "any"})]}

    assert LOCK in answered
    assert answered == dict.fromkeys(writes, (405, "GET"))


OTHER_KEY_TEXT = "o" * MIN_KEY_BYTES
NOT_A_CODE = "not-a-code"
LONGER_THAN_A_CODE_LIVES = 10 * 60  # a code lives 5 minutes
TWELVE_HOURS = 12 * 60 * 60  # a login's longest life, written out so a changed constant in the code goes red here
LOOPBACK_HOST = f"127.0.0.1:{PUBLIC_PORT}"
PAGE_UNLOCK, PAGE_LOCK = "/owner/unlock", "/owner/lock"
NOT_FOUND = {"type": "about:blank", "title": "Not Found", "status": 404}
LOCKED = {"state": "locked", "csrf": None, "ends_at": None}
CSRF_SHAPE = re.compile("[0-9a-f]{64}")
# Every owner door that does not exist without a key; Task 7 adds the target read.
OWNER_SURFACE = [pytest.param("POST", UNLOCK, id="unlock"), pytest.param("GET", SESSION, id="the session read")]
# Every owner read asked the wrong way, and the check that refuses it; Task 7 adds the target read's two.
READ_REFUSALS = [
    pytest.param(SESSION, {"Host": LOOPBACK_HOST}, "host", id="the session read on another host"),
    pytest.param(SESSION, {"Sec-Fetch-Site": "cross-site"}, "fetch site", id="the session read from another site"),
]


@pytest.mark.parametrize(("method", "path"), OWNER_SURFACE)
def test_owner_surface__when_there_is_no_owner_key__then_unlock_and_the_owner_reads_are_not_found(owner_project, no_owner_key, method, path):
    reply = owner_client(owner_app(owner_project)).request(method, path, content=b"code=any", headers=OWNER_POST_HEADERS)

    assert (reply.status_code, reply.json()) == (404, NOT_FOUND)


@pytest.mark.parametrize("typed", [lambda code: code, lambda code: code.lower().replace("-", " ")],
                         ids=["as printed", "in lower case with spaces"])
def test_unlock__when_granted__then_its_cookie_is_httponly_samesite_strict_for_every_path(owner_project, owner_key_set, typed):
    granted = unlock(owner_client(owner_app(owner_project)), typed(fresh_code(time.time())))

    attributes = {part.strip().lower() for part in granted.headers["set-cookie"].split(";")[1:]}
    reply = granted.json()
    assert (granted.status_code, reply["state"], CSRF_SHAPE.fullmatch(reply["csrf"] or "") is not None) == (200, "unlocked", True)
    assert {"httponly", "samesite=strict", "path=/"} <= attributes


def code_made_with_another_key(client: TestClient, clock: MovableClock) -> dict[str, str]:
    other_key = OwnerKey.from_text(OTHER_KEY_TEXT)
    assert other_key is not None
    return {"code": UnlockCodes(other_key).mint(math.ceil(clock.now))}


def text_that_is_no_code(client: TestClient, clock: MovableClock) -> dict[str, str]:
    return {"code": NOT_A_CODE}


def code_older_than_it_lives(client: TestClient, clock: MovableClock) -> dict[str, str]:
    code = fresh_code(clock.now)
    clock.advance(LONGER_THAN_A_CODE_LIVES)
    return {"code": code}


def code_used_before(client: TestClient, clock: MovableClock) -> dict[str, str]:
    code = fresh_code(clock.now)
    assert unlock(client, code).status_code == 200
    client.cookies.clear()
    return {"code": code}


def code_while_a_login_is_active(client: TestClient, clock: MovableClock) -> dict[str, str]:
    assert unlock(client, fresh_code(clock.now)).status_code == 200
    client.cookies.clear()
    return {"code": fresh_code(clock.now + 1)}  # a second later, so it is another code, not the same one used again


def a_code_and_another_field(client: TestClient, clock: MovableClock) -> dict[str, str]:
    return {"code": fresh_code(clock.now), "csrf": "any"}


@pytest.mark.parametrize(("typed", "status", "reason"), [
    pytest.param(code_made_with_another_key, 403, "forged", id="made with another key"),
    pytest.param(text_that_is_no_code, 400, "malformed", id="not a code"),
    pytest.param(code_older_than_it_lives, 403, "expired", id="older than five minutes"),
    pytest.param(code_used_before, 403, "used", id="used before"),
    pytest.param(code_while_a_login_is_active, 409, "login active", id="a login is active"),
    pytest.param(a_code_and_another_field, 400, "form", id="a field besides the code"),
])
def test_unlock__when_the_code_is_refused__then_it_starts_no_login_naming_why_in_one_log_line(owner_project, owner_key_set, typed, status, reason):
    clock = MovableClock()
    client = owner_client(owner_app(owner_project, clock=clock))
    fields = typed(client, clock)
    lines_before = len(attempt_results(owner_project))

    refused = post_form(client, UNLOCK, fields)

    assert (refused.status_code, refused.json().get("reason"), "set-cookie" in refused.headers) == (status, reason, False)
    assert attempt_results(owner_project)[lines_before:] == [f"refused: {reason}"]


def test_lock__when_the_owner_locks__then_nothing_of_the_login_is_left(owner_project, owner_key_set):
    client = owner_client(owner_app(owner_project))
    login = log_in(client, time.time())

    locked = post_form(client, LOCK, {"csrf": login.csrf}, login.headers())

    cleared = SimpleCookie(locked.headers["set-cookie"])[COOKIE_NAME]
    assert (locked.status_code, locked.json()) == (200, LOCKED)
    assert (cleared.value, cleared["max-age"]) == ("", "0")
    assert client.get(SESSION, headers=login.headers()).json() == LOCKED


@pytest.mark.parametrize(("path", "changes", "reason"), READ_REFUSALS)
def test_owner_read__when_not_a_same_origin_request_on_the_owner_host__then_it_is_refused(owner_project, owner_key_set, path, changes, reason):
    client = owner_client(owner_app(owner_project))
    login = log_in(client, time.time())
    lines_before = len(attempt_results(owner_project))

    refused = client.get(path, headers={"Host": OWNER_HOST, **login.headers(), **changes})

    assert (refused.status_code, refused.json().get("reason")) == (403, reason)
    assert attempt_results(owner_project)[lines_before:] == [f"refused: {reason}"]


def test_owner_session__when_read_on_the_owner_host__then_it_names_the_login_s_state(owner_project, owner_key_set):
    clock = MovableClock()
    client = owner_client(owner_app(owner_project, clock=clock))
    login = log_in(client, clock.now)

    without_cookie = client.get(SESSION).json()
    with_cookie = client.get(SESSION, headers=login.headers()).json()

    assert without_cookie == LOCKED
    assert {**with_cookie, "ends_at": datetime.fromisoformat(with_cookie["ends_at"])} == {
        "state": "unlocked", "csrf": login.csrf, "ends_at": datetime.fromtimestamp(clock.now + TWELVE_HOURS, UTC)}


def test_owner_login__when_opened_through_the_api__then_the_server_pages_share_it(owner_project, owner_key_set):
    clock = MovableClock()
    client = owner_client(owner_app(owner_project, clock=clock))
    login = log_in(client, clock.now)

    page_unlock = post_form(client, PAGE_UNLOCK, {"code": fresh_code(clock.now + 1)})  # another code, a second later
    logged = attempt_results(owner_project)[-1]
    page_lock = post_form(client, PAGE_LOCK, {"csrf": login.csrf}, login.headers())

    assert (page_unlock.status_code, logged, page_lock.status_code) == (409, "refused: login active", 200)
    assert client.get(SESSION, headers=login.headers()).json() == LOCKED


ACCESS_WHEN_ON = {"writes": "on", "env_file": None}


@pytest.mark.parametrize("key_set", [False, True], ids=["no owner key", "an owner key"])
def test_access__when_read__then_it_says_whether_writes_are_on_naming_the_key_file_only_when_off(owner_project, monkeypatch, key_set):
    if key_set:
        monkeypatch.setenv(KEY_NAME, TEST_OWNER_KEY)
    else:
        monkeypatch.delenv(KEY_NAME, raising=False)

    reply = owner_client(owner_app(owner_project)).get(ACCESS).json()

    env_file = reply.get("env_file")
    named = None if env_file is None else Path(env_file).expanduser().resolve()
    expected = ("on", None) if key_set else ("off", (owner_project.workspace_root / ".env").resolve())
    assert (sorted(reply), reply.get("writes"), named) == (["env_file", "writes"], *expected)


@pytest.mark.parametrize("host", [f"127.0.0.1:{PUBLIC_PORT}", f"localhost:{PUBLIC_PORT}", OWNER_HOST], ids=["127.0.0.1", "localhost", "the owner host"])
def test_access__when_sent_the_live_cookie__then_it_carries_no_login_state_or_token(owner_project, owner_key_set, host):
    client = owner_client(owner_app(owner_project))
    login = log_in(client, time.time())

    reply = client.get(ACCESS, headers={"Host": host, **login.headers()})

    assert (reply.status_code, reply.json(), "set-cookie" in reply.headers) == (200, ACCESS_WHEN_ON, False)
