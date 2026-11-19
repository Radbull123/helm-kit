"""The owner's API through the real app, over a real memory, on the owner host: the login, the writes and their refusals,
each with the one attempts-log line it leaves."""

from __future__ import annotations

import asyncio
import json
import math
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import urlencode

import pytest
from httpx2 import Response
from pydantic import BaseModel, ConfigDict
from starlette.testclient import TestClient

from control_plane.tests.control_plane_runs import NEVER_DUE_SECONDS, TEST_OWNER_KEY
from control_plane.tests.owner_runs import (
    ATTEMPTS_LOG,
    COOKIE_NAME,
    OWNER_POST_HEADERS,
    PREVIEWED,
    WRITTEN,
    MovableClock,
    OwnerLogin,
    ScriptedRunner,
    attempt_lines,
    attempt_results,
    fresh_code,
    log_in,
    owner_app,
    owner_client,
    post_form,
    unlock,
    with_last_character_changed,
)
from control_plane.tests.read_memory import OPEN_QUESTION_OUTSIDE_WAITING, READ_MEMORY_FILES, memory_locations
from harness_control_plane.owner.keys import KEY_NAME, MIN_KEY_BYTES, OwnerKey
from harness_control_plane.owner.runner import NOT_STARTED_REASON, CliResult
from harness_control_plane.owner.unlock import UnlockCodes

SESSION = "/api/owner/session"
LOCK = "/api/owner/lock"
UNLOCK_ROUTE_END = "/unlock"
OTHER_KEY_TEXT = "o" * MIN_KEY_BYTES
NOT_A_CODE = "not-a-code"
LONGER_THAN_A_CODE_LIVES = 10 * 60  # a code lives 5 minutes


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


PREVIEWS = "/api/owner/previews"
REPLIES = "/api/owner/replies"
# D-CTO-0007 is pending review and listed in read_memory.py's open digest: a decision item in Waiting for you.
VERDICT_ON = "D-CTO-0007"
SHOWN_TAG = "rec:dd0a9124"
OWNER_WORDS = "Keep the invoices for two years."
CHANGED_TAG = "rec:51ab66d6"
# What the CLI answers a preview whose bound text changed after the page showed it (bin/harness.py TagChanged).
CHANGED = CliResult(status="refused", rec_tag=SHOWN_TAG, current_rec_tag=CHANGED_TAG,
                    reason=f"{VERDICT_ON} changed after the page showed it: you saw {SHOWN_TAG}; it is now {CHANGED_TAG}. Reload and read it again")
CANNOT_START = CliResult(status="refused", reason=NOT_STARTED_REASON)
CONFIRM_LIFETIME = 600  # ten minutes, written out so a changed constant in the code goes red here
# Past Python's 4300-digit limit on reading an integer: an issue time of any length is refused as not fresh anyway, so only the
# length rule (MAX_ISSUED_DIGITS) stands between this one and a crash.
OVERLONG_ISSUE_TIME = "1" * 4301


def verdict_fields(csrf: str, verdict: str = "ok", words: str = "", confirm: str = "") -> dict[str, str]:
    fields = {"kind": "verdict", "decision_id": VERDICT_ON, "verdict": verdict, "rec_tag": SHOWN_TAG, "csrf": csrf}
    return {**fields, **({"words": words} if words else {}), **({"confirm": confirm} if confirm else {})}


def answer_fields(csrf: str, question_id: str) -> dict[str, str]:
    return {"kind": "answer", "question_id": question_id, "mode": "answer", "rec_tag": SHOWN_TAG, "words": OWNER_WORDS, "csrf": csrf}


def preview_confirm(client: TestClient, login: OwnerLogin, fields: dict[str, str]) -> str:
    previewed = post_form(client, PREVIEWS, fields, login.headers())
    assert previewed.status_code == 200, previewed.text
    return previewed.json()["view"]["confirm"]


def waiting_ids(client: TestClient) -> list[str]:
    return [item["id"] for item in client.get("/api/waiting").json()["view"]["items"]]


def test_reply__when_its_confirm_was_spent__then_nothing_runs(read_memory_project, owner_key_set):
    runner = ScriptedRunner()
    client = owner_client(owner_app(read_memory_project, runner=runner))
    login = log_in(client, time.time())
    confirm = preview_confirm(client, login, verdict_fields(login.csrf))
    first = post_form(client, REPLIES, verdict_fields(login.csrf, confirm=confirm), login.headers())

    again = post_form(client, REPLIES, verdict_fields(login.csrf, confirm=confirm), login.headers())

    assert first.status_code == 200, first.text
    assert (again.status_code, again.json()["error"], len(runner.writes())) == (409, "refused: confirm spent", 1)


@pytest.mark.parametrize("waited", [0, CONFIRM_LIFETIME], ids=["at once", "ten minutes later"])
def test_reply__when_confirmed_within_ten_minutes_of_its_preview__then_it_runs_once(read_memory_project, owner_key_set, waited):
    runner, clock = ScriptedRunner(), MovableClock()
    client = owner_client(owner_app(read_memory_project, runner=runner, clock=clock))
    login = log_in(client, clock.now)
    confirm = preview_confirm(client, login, verdict_fields(login.csrf))
    clock.advance(waited)

    reply = post_form(client, REPLIES, verdict_fields(login.csrf, confirm=confirm), login.headers())

    assert (reply.status_code, reply.json()["view"]["status"], len(runner.writes())) == (200, "written", 1)


def no_confirmation(confirm: str, clock: MovableClock) -> dict[str, str]:
    return {"confirm": ""}


def one_character_off(confirm: str, clock: MovableClock) -> dict[str, str]:
    return {"confirm": with_last_character_changed(confirm)}


def an_overlong_issue_time(confirm: str, clock: MovableClock) -> dict[str, str]:
    return {"confirm": OVERLONG_ISSUE_TIME + confirm[confirm.index("."):]}


def a_second_past_ten_minutes(confirm: str, clock: MovableClock) -> dict[str, str]:
    clock.advance(CONFIRM_LIFETIME + 1)
    return {"confirm": confirm}


def other_words(confirm: str, clock: MovableClock) -> dict[str, str]:
    return {"confirm": confirm, "words": "Keep the invoices for three years."}


@pytest.mark.parametrize("changed", [no_confirmation, one_character_off, an_overlong_issue_time, a_second_past_ten_minutes, other_words],
                         ids=["none", "one character off", "an issue time too long to read", "601 seconds old", "made for other words"])
def test_reply__when_its_confirm_does_not_match_its_preview__then_nothing_runs(read_memory_project, owner_key_set, changed):
    runner, clock = ScriptedRunner(), MovableClock()
    client = owner_client(owner_app(read_memory_project, runner=runner, clock=clock))
    login = log_in(client, clock.now)
    fields = verdict_fields(login.csrf, verdict="no", words=OWNER_WORDS)
    confirm = preview_confirm(client, login, fields)

    reply = post_form(client, REPLIES, {**fields, **changed(confirm, clock)}, login.headers())

    assert (reply.status_code, reply.json()["error"], runner.writes()) == (403, "refused: confirm", [])


def test_preview__when_the_item_changed_after_it_was_shown__then_it_is_refused_naming_the_new_tag(read_memory_project, owner_key_set):
    runner = ScriptedRunner(previewed=CHANGED)
    client = owner_client(owner_app(read_memory_project, runner=runner))
    login = log_in(client, time.time())

    refused = post_form(client, PREVIEWS, verdict_fields(login.csrf), login.headers())

    assert refused.status_code == 409
    assert CHANGED_TAG in refused.json()["error"]
    assert runner.writes() == []


def test_reply__when_the_cli_refuses_the_write__then_it_is_refused_naming_the_new_tag(read_memory_project, owner_key_set):
    runner = ScriptedRunner(written=CHANGED)
    client = owner_client(owner_app(read_memory_project, runner=runner))
    login = log_in(client, time.time())
    confirm = preview_confirm(client, login, verdict_fields(login.csrf))

    refused = post_form(client, REPLIES, verdict_fields(login.csrf, confirm=confirm), login.headers())

    assert refused.status_code == 409
    assert CHANGED_TAG in refused.json()["error"]


def test_reply__when_the_cli_refuses_because_the_record_changed__then_the_next_read_already_shows_the_change(read_memory_project, owner_key_set):
    decision = read_memory_project.memory_dir / "decisions" / f"{VERDICT_ON}.md"

    def the_record_changes_under_the_owner() -> None:
        decision.write_text(decision.read_text().replace("status: pending-review", "status: active"))

    runner = ScriptedRunner(written=CHANGED, on_write=the_record_changes_under_the_owner)
    client = owner_client(owner_app(read_memory_project, runner=runner, refresh_seconds=NEVER_DUE_SECONDS))
    login = log_in(client, time.time())
    assert VERDICT_ON in waiting_ids(client)
    confirm = preview_confirm(client, login, verdict_fields(login.csrf))

    refused = post_form(client, REPLIES, verdict_fields(login.csrf, confirm=confirm), login.headers())

    assert refused.status_code == 409
    assert VERDICT_ON not in waiting_ids(client)


def test_owner_post__when_there_is_no_login__then_it_is_refused_before_its_body_is_read(read_memory_project, owner_key_set):
    app = owner_app(read_memory_project, runner=ScriptedRunner())
    body_reads: list[str] = []
    answered: list[dict] = []
    body = urlencode(verdict_fields("any")).encode()
    headers = {**OWNER_POST_HEADERS, "Content-Length": str(len(body))}
    scope = {"type": "http", "method": "POST", "path": PREVIEWS, "raw_path": PREVIEWS.encode(), "query_string": b"", "scheme": "http",
             "http_version": "1.1", "server": ("testserver", 80), "client": ("testclient", 50000), "root_path": "",
             "headers": [(name.lower().encode(), value.encode()) for name, value in headers.items()]}

    async def receive() -> dict:
        body_reads.append("read")
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message: dict) -> None:
        answered.append(message)

    # Its own thread: a browser test earlier in the run can leave an event loop running in this one.
    with ThreadPoolExecutor(max_workers=1) as thread:
        thread.submit(asyncio.run, app(scope, receive, send)).result()

    assert [message["status"] for message in answered if message["type"] == "http.response.start"] == [403]
    reply_body = b"".join(message["body"] for message in answered if message["type"] == "http.response.body")
    assert json.loads(reply_body)["error"] == "refused: session"
    assert body_reads == []


SendAttempt = Callable[[], Response]


def preview_without_a_cookie(client: TestClient, login: OwnerLogin) -> SendAttempt:
    return lambda: post_form(client, PREVIEWS, verdict_fields(login.csrf))


def preview_with_a_changed_cookie(client: TestClient, login: OwnerLogin) -> SendAttempt:
    return lambda: post_form(client, PREVIEWS, verdict_fields(login.csrf), {"Cookie": f"{COOKIE_NAME}={with_last_character_changed(login.cookie)}"})


def preview_after_a_lock(client: TestClient, login: OwnerLogin) -> SendAttempt:
    assert post_form(client, LOCK, {"csrf": login.csrf}, login.headers()).status_code == 200
    return lambda: post_form(client, PREVIEWS, verdict_fields(login.csrf), login.headers())


def reply_with_a_wrong_csrf(client: TestClient, login: OwnerLogin) -> SendAttempt:
    return lambda: post_form(client, REPLIES, verdict_fields(with_last_character_changed(login.csrf), confirm="any"), login.headers())


def reply_without_a_csrf(client: TestClient, login: OwnerLogin) -> SendAttempt:
    fields = {name: value for name, value in verdict_fields(login.csrf, confirm="any").items() if name != "csrf"}
    return lambda: post_form(client, REPLIES, fields, login.headers())


def lock_with_a_wrong_csrf(client: TestClient, login: OwnerLogin) -> SendAttempt:
    return lambda: post_form(client, LOCK, {"csrf": with_last_character_changed(login.csrf)}, login.headers())


@pytest.mark.parametrize(("attempt", "error"), [
    pytest.param(preview_without_a_cookie, "refused: session", id="a preview without a cookie"),
    pytest.param(preview_with_a_changed_cookie, "refused: session", id="a preview with a changed cookie"),
    pytest.param(preview_after_a_lock, "refused: session", id="a preview after a lock"),
    pytest.param(reply_with_a_wrong_csrf, "refused: csrf", id="a reply with a wrong csrf"),
    pytest.param(reply_without_a_csrf, "refused: csrf", id="a reply without a csrf"),
    pytest.param(lock_with_a_wrong_csrf, "refused: csrf", id="a lock with a wrong csrf"),
])
def test_owner_post__when_the_login_does_not_vouch_for_it__then_it_is_refused_with_one_log_line(
    read_memory_project, owner_key_set, attempt, error
):
    runner = ScriptedRunner()
    client = owner_client(owner_app(read_memory_project, runner=runner))
    send = attempt(client, log_in(client, time.time()))
    lines_before = len(attempt_results(read_memory_project))

    refused = send()

    assert (refused.status_code, refused.json()["error"]) == (403, error)
    assert attempt_results(read_memory_project)[lines_before:] == [error]
    assert runner.calls == []


# Each body breaks one rule of owner/forms.py; `{csrf}` is the login's own token, so the form, not the login, is what is refused.
VALID_VERDICT = "kind=verdict&decision_id=D-CTO-0007&verdict=ok&rec_tag=rec%3Add0a9124&csrf={csrf}"
VALID_REJECTION = VALID_VERDICT.replace("verdict=ok", "verdict=no")
ANSWER_BASE = "kind=answer&question_id=Q-billing-0006&rec_tag=rec%3Add0a9124&csrf={csrf}"
BROKEN_FORMS = [
    pytest.param(VALID_REJECTION + "&words=%FF", id="words that are not UTF-8"),
    pytest.param(VALID_VERDICT + "&verdict=no", id="a field given twice"),
    pytest.param(VALID_VERDICT + "".join(f"&extra{number}=1" for number in range(8)), id="thirteen fields"),
    pytest.param(VALID_VERDICT.replace("kind=verdict", "kind=delete"), id="an unknown kind"),
    pytest.param(ANSWER_BASE.replace("Q-billing-0006", "Q-Billing-1") + "&mode=approve", id="a question id of the wrong form"),
    pytest.param(VALID_VERDICT.replace("D-CTO-0007", "D-X-0007"), id="a decision id of the wrong form"),
    pytest.param(ANSWER_BASE + "&mode=maybe&words=Yes", id="an unknown mode"),
    pytest.param(VALID_VERDICT.replace("verdict=ok", "verdict=yes"), id="an unknown verdict"),
    pytest.param(VALID_VERDICT.replace("rec%3Add0a9124", "rec%3AXYZ"), id="a tag of the wrong form"),
    pytest.param(VALID_VERDICT.replace("&rec_tag=rec%3Add0a9124", ""), id="no tag"),
    pytest.param(ANSWER_BASE + "&mode=approve&words=Yes", id="approve with words"),
    pytest.param(VALID_VERDICT + "&words=Fine", id="ok with words"),
    pytest.param(ANSWER_BASE + "&mode=answer", id="answer without words"),
    pytest.param(VALID_REJECTION, id="no without words"),
    pytest.param(VALID_VERDICT.replace("verdict=ok", "verdict=clarify") + "&words=%20%09", id="clarify with only whitespace"),
    pytest.param(VALID_REJECTION + "&words=" + "w" * 2001, id="words past 2000 characters"),
    pytest.param(VALID_REJECTION + "&words=a%01b", id="words with a control character"),
    pytest.param(VALID_VERDICT + "&note=x", id="a field no action has"),
]


@pytest.mark.parametrize("body", BROKEN_FORMS)
def test_owner_form__when_a_field_breaks_its_rule__then_it_is_refused_before_the_cli_is_asked(read_memory_project, owner_key_set, body):
    runner = ScriptedRunner()
    client = owner_client(owner_app(read_memory_project, runner=runner))
    login = log_in(client, time.time())

    refused = client.post(PREVIEWS, content=body.format(csrf=login.csrf), headers={**OWNER_POST_HEADERS, **login.headers()})

    assert (refused.status_code, refused.json()["error"], runner.calls) == (400, "refused: form", [])


def test_owner_form__when_the_words_hold_a_textarea_s_tab_newline_or_carriage_return__then_they_reach_the_cli_as_typed(
    read_memory_project, owner_key_set
):
    words = "Keep\tthem\r\nfor two years."
    runner = ScriptedRunner()
    client = owner_client(owner_app(read_memory_project, runner=runner))
    login = log_in(client, time.time())

    previewed = post_form(client, PREVIEWS, verdict_fields(login.csrf, verdict="no", words=words), login.headers())

    assert previewed.status_code == 200, previewed.text
    assert [call.action.words for call in runner.calls] == [words]


def a_foreign_origin(client: TestClient, login: OwnerLogin) -> SendAttempt:
    return lambda: post_form(client, PREVIEWS, verdict_fields(login.csrf), {**login.headers(), "Origin": "http://evil.test"})


def a_preview(client: TestClient, login: OwnerLogin) -> SendAttempt:
    return lambda: post_form(client, PREVIEWS, verdict_fields(login.csrf), login.headers())


def a_write(client: TestClient, login: OwnerLogin) -> SendAttempt:
    confirm = preview_confirm(client, login, verdict_fields(login.csrf))
    return lambda: post_form(client, REPLIES, verdict_fields(login.csrf, confirm=confirm), login.headers())


@pytest.mark.parametrize(("make_runner", "attempt", "result", "commits"), [
    pytest.param(ScriptedRunner, a_foreign_origin, "refused: origin", [], id="a gate refusal"),
    pytest.param(ScriptedRunner, a_preview, "preview", [], id="a preview"),
    pytest.param(ScriptedRunner, a_write, "written", WRITTEN.commits, id="a write, with its commit"),
    pytest.param(partial(ScriptedRunner, previewed=CHANGED), a_preview, f"refused: {CHANGED.reason}", [], id="a refusal of the CLI"),
    pytest.param(partial(ScriptedRunner, previewed=CANNOT_START), a_preview, f"refused: {NOT_STARTED_REASON}", [], id="a CLI that cannot start"),
])
def test_owner_attempt__when_made__then_exactly_one_log_line_names_its_result_with_its_commits(
    read_memory_project, owner_key_set, make_runner, attempt, result, commits
):
    client = owner_client(owner_app(read_memory_project, runner=make_runner()))
    send = attempt(client, log_in(client, time.time()))
    lines_before = len(attempt_lines(read_memory_project))

    send()

    assert [(line["result"], line["commits"]) for line in attempt_lines(read_memory_project)[lines_before:]] == [(result, commits)]


class OwnerFlow(BaseModel):
    """Every reply of one owner flow, by where the contract lets a secret appear, and every secret the flow carried."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    granted: Response  # the CSRF token in its view, the cookie in its Set-Cookie
    session: Response  # the CSRF token in its view
    previewed: Response  # the confirmation in its view
    others: list[Response]  # the write, three reads of an unlocked session, the lock: no secret anywhere
    secrets: dict[str, str]


def carry_out_an_owner_flow(client: TestClient) -> OwnerFlow:
    code = fresh_code(time.time())
    granted = unlock(client, code)
    cookie = granted.cookies[COOKIE_NAME]
    client.cookies.clear()
    csrf = granted.json()["view"]["csrf"]
    with_login = {"Cookie": f"{COOKIE_NAME}={cookie}"}
    session = client.get(SESSION, headers=with_login)
    fields = verdict_fields(csrf, verdict="no", words=OWNER_WORDS)
    previewed = post_form(client, PREVIEWS, fields, with_login)
    confirm = previewed.json()["view"]["confirm"]
    written = post_form(client, REPLIES, {**fields, "confirm": confirm}, with_login)
    reads = [client.get(path, headers=with_login) for path in ("/api/waiting", f"/api/decisions/{VERDICT_ON}", "/api/home")]
    locked = post_form(client, LOCK, {"csrf": csrf}, with_login)
    return OwnerFlow(granted=granted, session=session, previewed=previewed, others=[written, *reads, locked],
                     secrets={"key": TEST_OWNER_KEY, "code": code, "cookie": cookie, "csrf": csrf, "confirm": confirm})


def without_view_field(reply: Response, name: str) -> str:
    body = reply.json()
    return json.dumps({**body, "view": {field: value for field, value in body["view"].items() if field != name}})


def header_lines(reply: Response, except_name: str = "") -> list[str]:
    return [f"{name}: {value}" for name, value in reply.headers.items() if name != except_name]


def test_owner_flow__when_carried_out__then_each_secret_appears_only_where_the_contract_puts_it(read_memory_project, owner_key_set):
    flow = carry_out_an_owner_flow(owner_client(owner_app(read_memory_project, runner=ScriptedRunner())))

    shown = [without_view_field(flow.granted, "csrf"), without_view_field(flow.session, "csrf"), without_view_field(flow.previewed, "confirm"),
             *(reply.text for reply in flow.others), *header_lines(flow.granted, except_name="set-cookie"),
             *(line for reply in [flow.session, flow.previewed, *flow.others] for line in header_lines(reply))]

    assert [name for name, secret in flow.secrets.items() if any(secret in text for text in shown)] == []


def test_owner_log__when_an_owner_flow_is_carried_out__then_it_holds_no_secret_and_none_of_the_owner_s_words(read_memory_project, owner_key_set):
    flow = carry_out_an_owner_flow(owner_client(owner_app(read_memory_project, runner=ScriptedRunner())))
    log_text = (read_memory_project.workspace_root / ATTEMPTS_LOG).read_text()

    assert [name for name, secret in {**flow.secrets, "words": OWNER_WORDS}.items() if secret in log_text] == []


def test_reply__when_written__then_the_next_read_shows_it_without_waiting_for_the_refresh(read_memory_project, owner_key_set):
    decision = read_memory_project.memory_dir / "decisions" / f"{VERDICT_ON}.md"

    def the_cli_records_the_verdict() -> None:
        decision.write_text(decision.read_text().replace("status: pending-review", "status: active"))

    runner = ScriptedRunner(on_write=the_cli_records_the_verdict)
    client = owner_client(owner_app(read_memory_project, runner=runner, refresh_seconds=NEVER_DUE_SECONDS))
    login = log_in(client, time.time())
    assert VERDICT_ON in waiting_ids(client)
    confirm = preview_confirm(client, login, verdict_fields(login.csrf))

    post_form(client, REPLIES, verdict_fields(login.csrf, confirm=confirm), login.headers())

    assert VERDICT_ON not in waiting_ids(client)


def test_preview__when_the_cli_previews__then_the_reply_is_its_preview_with_a_confirmation(read_memory_project, owner_key_set):
    client = owner_client(owner_app(read_memory_project, runner=ScriptedRunner()))
    login = log_in(client, time.time())

    reply = post_form(client, PREVIEWS, verdict_fields(login.csrf), login.headers())

    view = reply.json()["view"]
    assert (reply.status_code, view["result"]) == (200, PREVIEWED.model_dump(mode="json"))
    assert view["confirm"] != ""


@pytest.mark.parametrize(("asked", "waiting_type"), [
    pytest.param(lambda csrf: verdict_fields(csrf), "decision", id="a decision"),
    pytest.param(lambda csrf: answer_fields(csrf, "Q-billing-0006"), "owner-question", id="an owner question"),
    pytest.param(lambda csrf: answer_fields(csrf, "Q-shipping-0008"), "open-question", id="an open question Waiting does not list"),
    pytest.param(lambda csrf: answer_fields(csrf, "Q-shipping-0004"), None, id="a question that does not wait"),
])
def test_preview__when_the_item_is_asked_about__then_the_reply_names_the_type_it_has_in_waiting(
    tmp_path, git_environ, owner_key_set, asked, waiting_type
):
    locations = memory_locations(tmp_path, git_environ, {**READ_MEMORY_FILES, **OPEN_QUESTION_OUTSIDE_WAITING})
    client = owner_client(owner_app(locations, runner=ScriptedRunner()))
    login = log_in(client, time.time())

    reply = post_form(client, PREVIEWS, asked(login.csrf), login.headers())

    assert (reply.status_code, reply.json()["view"]["waiting_type"]) == (200, waiting_type)
