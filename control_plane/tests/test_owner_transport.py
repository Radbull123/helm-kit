"""The owner's JSON routes, on the real app over a real memory: what an owner POST's headers must say, judged in a fixed order
before its body is read. A lock with no login is the probe: once its headers pass, it is refused for its session."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from httpx2 import Response
from starlette.testclient import TestClient

from control_plane.tests.control_plane_runs import OTHER_PORT, PUBLIC_PORT, TEST_OWNER_KEY
from control_plane.tests.owner_runs import OWNER_POST_HEADERS, MovableClock, owner_app, owner_client
from harness_control_plane.owner.keys import KEY_NAME

LOCK = "/api/owner/lock"
PROBE_FORM = b"csrf=any"
PADDING_FIELD = b"&pad="
# The answer that says every transport check passed: the lock reaches its session check, and no login is active.
PAST_THE_TRANSPORT = (403, "refused: session")
# The transport limits, written out so a changed constant in the code goes red here.
BODY_LIMIT = 8192
WRITES_PER_MINUTE = 20
RATE_WINDOW_SECONDS = 60
FRONT_END_TYPE = "application/x-www-form-urlencoded;charset=UTF-8"  # what a browser's fetch of URLSearchParams sends
IN_CHUNKS = None  # the probe form sent in chunks, so the request states no Content-Length
# A host the API serves but the owner does not: a foreign host never reaches the owner routes, the API's host gate answers it.
LOOPBACK_HOST = f"127.0.0.1:{PUBLIC_PORT}"


@pytest.fixture(autouse=True)
def owner_key_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(KEY_NAME, TEST_OWNER_KEY)


def a_body_of(size: int) -> bytes:
    return PROBE_FORM + PADDING_FIELD + b"x" * (size - len(PROBE_FORM) - len(PADDING_FIELD))


def in_chunks(body: bytes) -> Iterator[bytes]:
    yield body


def lock_with(client: TestClient, changes: dict[str, str | None], body: bytes | None = PROBE_FORM) -> Response:
    """A lock with the front end's headers, some changed; None leaves a header out, and a body of None is sent in chunks."""
    headers = {name: value for name, value in {**OWNER_POST_HEADERS, **changes}.items() if value is not None}
    return client.post(LOCK, content=in_chunks(PROBE_FORM) if body is None else body, headers=headers)


def answer(reply: Response) -> tuple[int, str]:
    return reply.status_code, reply.json()["error"]


@pytest.mark.parametrize(("changes", "body"), [
    pytest.param({"Sec-Fetch-Site": "same-origin", "Content-Type": FRONT_END_TYPE}, PROBE_FORM, id="as the front end sends them"),
    pytest.param({}, PROBE_FORM, id="without Sec-Fetch-Site, as an older browser sends"),
    pytest.param({}, a_body_of(BODY_LIMIT), id="a body of exactly the limit"),
])
def test_owner_post__when_its_headers_say_what_an_owner_post_must__then_it_passes_the_transport(read_memory_project, changes, body):
    assert answer(lock_with(owner_client(owner_app(read_memory_project)), changes, body)) == PAST_THE_TRANSPORT


@pytest.mark.parametrize(("changes", "body", "refused"), [
    pytest.param({"Host": LOOPBACK_HOST}, PROBE_FORM, (403, "refused: host"), id="another host"),
    pytest.param({"Origin": f"http://helm-cp.localhost:{OTHER_PORT}"}, PROBE_FORM, (403, "refused: origin"), id="another origin"),
    pytest.param({"Sec-Fetch-Site": "cross-site"}, PROBE_FORM, (403, "refused: fetch site"), id="a cross-site fetch"),
    pytest.param({"Content-Type": "application/json"}, PROBE_FORM, (415, "refused: content type"), id="another body type"),
    pytest.param({}, IN_CHUNKS, (411, "refused: length required"), id="no length"),
    pytest.param({}, a_body_of(BODY_LIMIT + 1), (413, "refused: too large"), id="a byte past the limit"),
    pytest.param({"Host": LOOPBACK_HOST, "Origin": "http://evil.test", "Sec-Fetch-Site": "cross-site", "Content-Type": "text/plain"},
                 a_body_of(BODY_LIMIT + 1), (403, "refused: host"), id="every check failing: the host first"),
    pytest.param({"Origin": "http://evil.test", "Content-Type": "text/plain"}, PROBE_FORM, (403, "refused: origin"), id="origin before type"),
    pytest.param({"Sec-Fetch-Site": "cross-site"}, IN_CHUNKS, (403, "refused: fetch site"), id="fetch site before length"),
])
def test_owner_post__when_a_header_fails__then_the_first_failing_check_in_the_fixed_order_refuses_it(read_memory_project, changes, body, refused):
    assert answer(lock_with(owner_client(owner_app(read_memory_project)), changes, body)) == refused


def test_owner_post__when_a_minute_holds_more_than_its_limit__then_the_next_waits_for_the_window(read_memory_project):
    clock = MovableClock()
    client = owner_client(owner_app(read_memory_project, clock=clock))
    assert [answer(lock_with(client, {})) for _ in range(WRITES_PER_MINUTE)] == [PAST_THE_TRANSPORT] * WRITES_PER_MINUTE

    clock.advance(RATE_WINDOW_SECONDS - 1)
    assert answer(lock_with(client, {})) == (429, "refused: rate limit")
    clock.advance(1)
    assert answer(lock_with(client, {})) == PAST_THE_TRANSPORT
