"""Every owner POST's transport, on the real app over a real memory: what its headers must say, judged in a fixed order before
its body or its session is read; each refusal names its check, leaves one attempts-log line and asks the CLI nothing. A lock with
no login is the probe: once its headers pass, it is refused for its session."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from http import HTTPStatus
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from control_plane.tests.control_plane_runs import OTHER_PORT, PUBLIC_PORT
from control_plane.tests.owner_runs import (  # noqa: F401 - a fixture registers by being imported
    LOCK,
    OWNER_POST_HEADERS,
    PREVIEWS,
    SESSION,
    UNLOCK,
    WRITES,
    MovableClock,
    ScriptedRunner,
    attempt_results,
    owner_app,
    owner_client,
    owner_key_set,
    owner_project,
)
from harness_control_plane.models import FrozenModel

pytestmark = pytest.mark.usefixtures("owner_key_set")

OWNER_POSTS = [UNLOCK, LOCK, PREVIEWS, WRITES]  # every owner POST; each later task adds its route here, so every header case runs on it
SESSION_FIRST_POSTS = [LOCK, PREVIEWS, WRITES]  # the owner POSTs that check a login before reading a body
PAGE_PREVIEW = "/owner/preview"  # the pages' door to the same gate
PROBE_FORM = b"csrf=any"
PADDING_FIELD = b"&pad="
# The transport limits, written out so a changed constant in the code goes red here.
BODY_LIMIT = 8192
WRITES_PER_MINUTE = 20
RATE_WINDOW_SECONDS = 60
FRONT_END_TYPE = "application/x-www-form-urlencoded;charset=UTF-8"  # what a browser's fetch of URLSearchParams sends
IN_CHUNKS = None  # the probe form sent in chunks, so the request states no Content-Length
# A host the API serves but the owner does not: the API's host gate lets it through, so the owner check is the one asked.
LOOPBACK_HOST = f"127.0.0.1:{PUBLIC_PORT}"
FOREIGN_ORIGIN = "http://evil.test"
API_POLICY = "default-src 'none'; frame-ancestors 'none'"
PAGE_POLICY = "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"


def a_body_of(size: int) -> bytes:
    return PROBE_FORM + PADDING_FIELD + b"x" * (size - len(PROBE_FORM) - len(PADDING_FIELD))


def in_chunks(body: bytes) -> Iterator[bytes]:
    yield body


def post_with(client: TestClient, path: str, changes: dict[str, str | None], body: bytes | None) -> Response:
    """An owner POST with the front end's headers, some changed; None leaves a header out, and a body of None is sent in chunks."""
    headers = {name: value for name, value in {**OWNER_POST_HEADERS, **changes}.items() if value is not None}
    return client.post(path, content=in_chunks(PROBE_FORM) if body is None else body, headers=headers)


class Answered(FrozenModel):
    status: int
    reason: str | None


def answered(reply: Response) -> Answered:
    return Answered(status=reply.status_code, reason=reply.json().get("reason"))


PAST_THE_TRANSPORT = Answered(status=403, reason="session")  # the lock reached its session check, and no login is active


@pytest.mark.parametrize(("changes", "body"), [
    pytest.param({"Sec-Fetch-Site": "same-origin", "Content-Type": FRONT_END_TYPE}, PROBE_FORM, id="as the front end sends them"),
    pytest.param({}, PROBE_FORM, id="without Sec-Fetch-Site, as an older browser sends"),
    pytest.param({}, a_body_of(BODY_LIMIT), id="a body of exactly the limit"),
])
def test_owner_post__when_its_headers_say_what_an_owner_post_must__then_it_passes_the_transport(owner_project, changes, body):
    assert answered(post_with(owner_client(owner_app(owner_project)), LOCK, changes, body)) == PAST_THE_TRANSPORT


# Each case: its name, the headers it changes, its body, and the status and reason of the check that must refuse it.
HEADER_FAILURES = [
    ("another host", {"Host": LOOPBACK_HOST}, PROBE_FORM, 403, "host"),
    ("another origin", {"Origin": f"http://helm-cp.localhost:{OTHER_PORT}"}, PROBE_FORM, 403, "origin"),
    ("no origin", {"Origin": None}, PROBE_FORM, 403, "origin"),
    ("a cross-site fetch", {"Sec-Fetch-Site": "cross-site"}, PROBE_FORM, 403, "fetch site"),
    ("another body type", {"Content-Type": "application/json"}, PROBE_FORM, 415, "content type"),
    ("no length", {}, IN_CHUNKS, 411, "length required"),
    ("a length and chunks", {"Transfer-Encoding": "chunked", "Content-Length": str(len(PROBE_FORM))}, PROBE_FORM, 411, "length required"),
    ("a byte past the limit", {}, a_body_of(BODY_LIMIT + 1), 413, "too large"),
    ("every check failing: the host first", {"Host": LOOPBACK_HOST, "Origin": FOREIGN_ORIGIN, "Sec-Fetch-Site": "cross-site",
                                             "Content-Type": "text/plain"}, a_body_of(BODY_LIMIT + 1), 403, "host"),
    ("origin before fetch site", {"Origin": FOREIGN_ORIGIN, "Sec-Fetch-Site": "cross-site"}, PROBE_FORM, 403, "origin"),
    ("fetch site before type", {"Sec-Fetch-Site": "cross-site", "Content-Type": "text/plain"}, PROBE_FORM, 403, "fetch site"),
    ("type before length", {"Content-Type": "text/plain"}, IN_CHUNKS, 415, "content type"),
]


class SeenRefusal(FrozenModel):
    """What one refused POST answered and left: its status, its whole body, its policy header, its log lines and its CLI calls."""

    status: int
    body: dict[str, Any]
    policy: str
    logged: list[str]
    cli_calls: int


def api_refusal(status: int, reason: str) -> SeenRefusal:
    # The title is the standard library's phrase for the status, which the API takes as it is.
    body = {"type": "about:blank", "title": HTTPStatus(status).phrase, "status": status, "reason": reason}
    return SeenRefusal(status=status, body=body, policy=API_POLICY, logged=[f"refused: {reason}"], cli_calls=0)


PAGE_ORIGIN_REFUSAL = SeenRefusal(status=403, body={"detail": "refused: origin"}, policy=PAGE_POLICY, logged=["refused: origin"], cli_calls=0)


@pytest.mark.parametrize(("path", "changes", "body", "expected"), [
    *(pytest.param(path, changes, body, api_refusal(status, reason), id=f"{path} {case}")
      for path in OWNER_POSTS for case, changes, body, status, reason in HEADER_FAILURES),
    pytest.param(PAGE_PREVIEW, {"Origin": FOREIGN_ORIGIN}, PROBE_FORM, PAGE_ORIGIN_REFUSAL, id="a page's form from another origin"),
])
def test_owner_post__when_a_header_fails__then_the_first_failing_check_in_the_fixed_order_refuses_it(owner_project, path, changes, body, expected):
    runner = ScriptedRunner()
    reply = post_with(owner_client(owner_app(owner_project, runner=runner)), path, changes, body)

    seen = SeenRefusal(status=reply.status_code, body=reply.json(), policy=reply.headers["content-security-policy"],
                       logged=attempt_results(owner_project), cli_calls=len(runner.calls))
    assert seen == expected


def test_owner_post__when_a_minute_holds_more_than_its_limit__then_the_next_waits_for_the_window_and_only_after_the_fetch_site_check(owner_project):
    """Also pins the rate's place in the order: a foreign request is refused before it counts, and the rate refuses before the type is read."""
    clock = MovableClock()
    client = owner_client(owner_app(owner_project, clock=clock))
    foreign = answered(post_with(client, LOCK, {"Sec-Fetch-Site": "cross-site"}, PROBE_FORM))
    within = [answered(post_with(client, LOCK, {}, PROBE_FORM)) for _ in range(WRITES_PER_MINUTE)]
    over_with_wrong_type = answered(post_with(client, LOCK, {"Content-Type": "text/plain"}, PROBE_FORM))
    clock.advance(RATE_WINDOW_SECONDS - 1)
    over = answered(post_with(client, LOCK, {}, PROBE_FORM))
    clock.advance(1)
    after = answered(post_with(client, LOCK, {}, PROBE_FORM))

    assert (foreign, within, over_with_wrong_type, over, after) == (
        Answered(status=403, reason="fetch site"), [PAST_THE_TRANSPORT] * WRITES_PER_MINUTE,
        Answered(status=429, reason="rate limit"), Answered(status=429, reason="rate limit"), PAST_THE_TRANSPORT)
    assert attempt_results(owner_project) == ["refused: fetch site", *["refused: session"] * WRITES_PER_MINUTE, "refused: rate limit",
                                              "refused: rate limit", "refused: session"]


def test_owner_read__when_more_are_asked_than_a_minute_of_posts_allows__then_the_posts_after_them_still_pass_the_rate_check(owner_project):
    client = owner_client(owner_app(owner_project, clock=MovableClock()))
    reads = [client.get(SESSION).status_code for _ in range(WRITES_PER_MINUTE + 1)]

    posts = [answered(post_with(client, LOCK, {}, PROBE_FORM)) for _ in range(WRITES_PER_MINUTE)]

    assert (reads, posts) == ([200] * (WRITES_PER_MINUTE + 1), [PAST_THE_TRANSPORT] * WRITES_PER_MINUTE)


class RawAnswer(FrozenModel):
    statuses: list[int]
    reason: str | None
    body_reads: list[str]


def raw_post(app: Any, path: str, changes: dict[str, str], body: bytes = PROBE_FORM) -> RawAnswer:
    """A form posted straight to the ASGI app, noting every time the app asks for the request body."""
    body_reads: list[str] = []
    sent: list[dict[str, Any]] = []
    headers = {**OWNER_POST_HEADERS, "Content-Length": str(len(PROBE_FORM)), **changes}
    scope = {"type": "http", "method": "POST", "path": path, "raw_path": path.encode(), "query_string": b"", "scheme": "http",
             "http_version": "1.1", "server": ("testserver", 80), "client": ("testclient", 50000), "root_path": "",
             "headers": [(name.lower().encode(), value.encode("latin-1")) for name, value in headers.items()]}  # ASGI carries header bytes as latin-1

    async def receive() -> dict[str, Any]:
        body_reads.append("read")
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    # Its own thread: a browser test earlier in the run can leave an event loop running in this one.
    with ThreadPoolExecutor(max_workers=1) as thread:
        thread.submit(asyncio.run, app(scope, receive, send)).result()

    reply_body = b"".join(message["body"] for message in sent if message["type"] == "http.response.body")
    return RawAnswer(statuses=[message["status"] for message in sent if message["type"] == "http.response.start"],
                     reason=json.loads(reply_body).get("reason"), body_reads=body_reads)


@pytest.mark.parametrize("path", SESSION_FIRST_POSTS)
def test_owner_post__when_there_is_no_login__then_it_is_refused_before_its_body_is_read(owner_project, path):
    answer = raw_post(owner_app(owner_project, runner=ScriptedRunner()), path, {})

    assert (answer.statuses, answer.reason, answer.body_reads) == ([403], "session", [])


# A small Content-Length beside a chunked encoding and a body past the limit: the length check alone would pass it, and the server would read
# the chunks without end.
CHUNKED_PAST_THE_LIMIT = {"Transfer-Encoding": "chunked"}
BODY_PAST_THE_LIMIT = a_body_of(BODY_LIMIT + 1)


@pytest.mark.parametrize(("path", "changes", "body", "status", "reason"), [
    *(pytest.param(path, {"Origin": FOREIGN_ORIGIN}, PROBE_FORM, 403, "origin", id=f"{path} another origin") for path in OWNER_POSTS),
    *(pytest.param(path, CHUNKED_PAST_THE_LIMIT, BODY_PAST_THE_LIMIT, 411, "length required", id=f"{path} a length and chunks")
      for path in OWNER_POSTS),
])
def test_owner_post__when_a_header_check_refuses_it__then_it_is_refused_before_its_body_is_read(owner_project, path, changes, body, status, reason):
    answer = raw_post(owner_app(owner_project, runner=ScriptedRunner()), path, changes, body)

    assert (answer.statuses, answer.reason, answer.body_reads) == ([status], reason, [])


def test_owner_post__when_the_declared_length_is_a_digit_that_is_not_ascii__then_it_is_refused_as_a_missing_length(owner_project):
    answer = raw_post(owner_app(owner_project, runner=ScriptedRunner()), LOCK, {"Content-Length": "\u00b2"})  # superscript two: isdigit() is true

    assert (answer.statuses, answer.reason, answer.body_reads) == ([411], "length required", [])
