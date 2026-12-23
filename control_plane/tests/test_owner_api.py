"""The owner's API through the real app, over a real memory, on the owner host: the login, the writes and their refusals, each
with the one attempts-log line it leaves."""

from __future__ import annotations

import json
import math
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from functools import partial
from http.cookies import SimpleCookie
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from pydantic import BaseModel, ConfigDict

from control_plane.tests.chat_runs import CHAT_API, ScriptedAgent, chat_app, turn_on
from control_plane.tests.control_plane_runs import NEVER_DUE_SECONDS, PUBLIC_PORT, TEST_OWNER_KEY
from control_plane.tests.owner_memory import (
    ANSWERED_QUESTION,
    DECISION_TEXT,
    DIGEST_DAY,
    DIGIT_TAG,
    DIGIT_TAG_QUESTION,
    DIGIT_TAG_TEXT,
    DOTTED_NONE_QUESTION,
    DOTTED_NONE_TAG,
    DOTTED_NONE_TEXT,
    HELD_DECISION,
    HELD_QUESTION,
    HELD_TAG,
    HELD_TEXT,
    NO_RECOMMENDATION_QUESTION,
    NO_RECOMMENDATION_TAG,
    OUTSIDE_TAG,
    OUTSIDE_TEXT,
    OUTSIDE_WAITING,
    OWNER_QUESTION,
    QUESTION_TAG,
    QUESTION_TEXT,
    SHOWN_TAG,
    UNLISTED_DECISION,
    UNLISTED_TAG,
    UNLISTED_TEXT,
    VERDICT_ON,
)
from control_plane.tests.owner_runs import (  # noqa: F401 - a fixture registers by being imported
    ACCESS,
    ATTEMPTS_LOG,
    COOKIE_NAME,
    HOLD_SECONDS,
    LOCK,
    OWNER_API,
    OWNER_HOST,
    OWNER_POST_HEADERS,
    PREVIEWED,
    PREVIEWS,
    SESSION,
    TARGETS,
    UNLOCK,
    WRITES,
    WRITTEN,
    MovableClock,
    OwnerLogin,
    ScriptedRunner,
    attempt_lines,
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
    with_last_character_changed,
)
from harness_control_plane.layout import ProjectLocations
from harness_control_plane.owner.keys import KEY_NAME, MIN_KEY_BYTES, OwnerKey
from harness_control_plane.owner.runner import NOT_STARTED_REASON
from harness_control_plane.owner.unlock import UnlockCodes
from harness_control_plane.services.owner_port import CliResult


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
CODE_LIFETIME = 5 * 60  # a code's life, written out so a changed constant in the code goes red here
TWELVE_HOURS = 12 * 60 * 60  # a login's longest life, written out likewise
LOOPBACK_HOST = f"127.0.0.1:{PUBLIC_PORT}"
NOT_FOUND = {"type": "about:blank", "title": "Not Found", "status": 404}
LOCKED = {"state": "locked", "csrf": None, "ends_at": None}
CSRF_SHAPE = re.compile("[0-9a-f]{64}")
# Every owner door that does not exist without a key.
OWNER_SURFACE = [
    pytest.param("POST", UNLOCK, id="unlock"),
    pytest.param("GET", SESSION, id="the session read"),
    pytest.param("GET", f"{TARGETS}/{VERDICT_ON}", id="the target read"),
    pytest.param("GET", f"{OWNER_API}/chat/{VERDICT_ON}", id="the chat read"),
    pytest.param("GET", f"{OWNER_API}/chat", id="the bare chat read"),
]
# Every owner read asked the wrong way, and the check that refuses it.
READ_REFUSALS = [
    pytest.param(SESSION, {"Host": LOOPBACK_HOST}, "host", id="the session read on another host"),
    pytest.param(SESSION, {"Sec-Fetch-Site": "cross-site"}, "fetch site", id="the session read from another site"),
    pytest.param(f"{TARGETS}/{VERDICT_ON}", {"Host": LOOPBACK_HOST}, "host", id="the target read on another host"),
    pytest.param(f"{TARGETS}/{VERDICT_ON}", {"Sec-Fetch-Site": "cross-site"}, "fetch site", id="the target read from another site"),
    pytest.param(f"{OWNER_API}/chat/{VERDICT_ON}", {"Host": LOOPBACK_HOST}, "host", id="the chat read on another host"),
    pytest.param(f"{OWNER_API}/chat/{VERDICT_ON}", {"Sec-Fetch-Site": "cross-site"}, "fetch site", id="the chat read from another site"),
    pytest.param(f"{OWNER_API}/chat", {"Host": LOOPBACK_HOST}, "host", id="the bare chat read on another host"),
    pytest.param(f"{OWNER_API}/chat", {"Sec-Fetch-Site": "cross-site"}, "fetch site", id="the bare chat read from another site"),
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
    clock.advance(CODE_LIFETIME + 1)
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


def test_unlock__when_the_code_is_a_second_inside_its_life__then_it_opens_a_login(owner_project, owner_key_set):
    clock = MovableClock()
    client = owner_client(owner_app(owner_project, clock=clock))
    code = fresh_code(clock.now)
    clock.advance(CODE_LIFETIME - 1)

    granted = unlock(client, code)

    assert (granted.status_code, granted.json()["state"]) == (200, "unlocked")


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


OWNER_WORDS = "Keep the invoices for two years."
CHANGED_TAG = "rec:51ab66d6"
# What the CLI answers when the bound text changed after the screen showed it (src/harness_core/harness.py's
# changed-tag refusal).
CHANGED = CliResult(status="refused", rec_tag=SHOWN_TAG, current_rec_tag=CHANGED_TAG,
                    reason=f"{VERDICT_ON} changed after the page showed it: you saw {SHOWN_TAG}; it is now {CHANGED_TAG}. Reload and read it again")
CANNOT_START = CliResult(status="refused", reason=NOT_STARTED_REASON)
WITH_AN_EMAIL = CliResult(status="refused", reason="the CLI could not reach billing.lead@example.invalid; tell Helm")
WITH_AN_EMAIL_SHOWN = "the CLI could not reach [email]; tell Helm"  # the same reason as the scrub leaves it, written out by hand
# How the hand-off that carries a write to `harness owner` refuses it when nothing takes owner writes.
HAND_OFF_REFUSED = CliResult(status="refused", reason="harness web is not taking owner writes now, so nothing was sent; start harness web and try again")
# A confirm token's shape, written out by hand: a 10-digit issue time, then the preview digest and the MAC, 64 hex digits each.
ISSUED_CONFIRM = re.compile(r"[0-9]{10}\.[0-9a-f]{64}\.[0-9a-f]{64}")
SendAttempt = Callable[[], Response]


def verdict_fields(csrf: str, verdict: str = "ok", words: str = "", confirm: str = "") -> dict[str, str]:
    fields = {"kind": "verdict", "decision_id": VERDICT_ON, "verdict": verdict, "rec_tag": SHOWN_TAG, "csrf": csrf}
    return {**fields, **({"words": words} if words else {}), **({"confirm": confirm} if confirm else {})}


def answer_fields(csrf: str) -> dict[str, str]:
    return {"kind": "answer", "question_id": OWNER_QUESTION, "mode": "answer", "rec_tag": QUESTION_TAG, "words": OWNER_WORDS, "csrf": csrf}


def preview_confirm(client: TestClient, login: OwnerLogin, fields: dict[str, str]) -> str:
    """The confirm token as the browser gets it: read from the preview reply's JSON, never built by the test."""
    previewed = post_form(client, PREVIEWS, fields, login.headers())
    assert previewed.status_code == 200, previewed.text
    return previewed.json()["confirm"]


def a_preview(client: TestClient, login: OwnerLogin) -> SendAttempt:
    return lambda: post_form(client, PREVIEWS, verdict_fields(login.csrf), login.headers())


def a_foreign_origin(client: TestClient, login: OwnerLogin) -> SendAttempt:
    return lambda: post_form(client, PREVIEWS, verdict_fields(login.csrf), {**login.headers(), "Origin": "http://evil.test"})


def a_write(client: TestClient, login: OwnerLogin) -> SendAttempt:
    confirm = preview_confirm(client, login, verdict_fields(login.csrf))
    return lambda: post_form(client, WRITES, verdict_fields(login.csrf, confirm=confirm), login.headers())


def a_spent_write(client: TestClient, login: OwnerLogin) -> SendAttempt:
    confirm = preview_confirm(client, login, verdict_fields(login.csrf))
    assert post_form(client, WRITES, verdict_fields(login.csrf, confirm=confirm), login.headers()).status_code == 200
    return lambda: post_form(client, WRITES, verdict_fields(login.csrf, confirm=confirm), login.headers())


def test_preview__when_the_cli_previews__then_the_reply_is_its_preview_with_its_confirmation_unchanged(owner_project, owner_key_set):
    clock = MovableClock()
    client = owner_client(owner_app(owner_project, runner=ScriptedRunner(), clock=clock))
    login = log_in(client, clock.now)

    reply = post_form(client, PREVIEWS, verdict_fields(login.csrf), login.headers())

    confirm = reply.json().get("confirm", "")
    shaped = ISSUED_CONFIRM.fullmatch(confirm) is not None
    assert (reply.status_code, reply.json().get("result"), shaped, confirm.partition(".")[0]) == (
        200, PREVIEWED.model_dump(mode="json"), True, str(int(clock.now)))


# Each body breaks one rule of owner/forms.py; `{csrf}` is the login's own token, so the form, not the login, is what is refused.
# D-T-9102 and Q-billing-9101 with their tags, as owner_memory.py names them.
VALID_VERDICT = "kind=verdict&decision_id=D-T-9102&verdict=ok&rec_tag=rec%3Add0a9124&csrf={csrf}"
VALID_REJECTION = VALID_VERDICT.replace("verdict=ok", "verdict=no")
ANSWER_BASE = "kind=answer&question_id=Q-billing-9101&rec_tag=rec%3A4e9a21ef&csrf={csrf}"
BROKEN_FORMS = [
    pytest.param(VALID_REJECTION + "&words=%FF", id="words that are not UTF-8"),
    pytest.param(VALID_VERDICT + "&verdict=no", id="a field given twice"),
    pytest.param(VALID_VERDICT + "".join(f"&extra{number}=1" for number in range(8)), id="thirteen fields"),
    pytest.param(VALID_VERDICT.replace("kind=verdict", "kind=delete"), id="an unknown kind"),
    pytest.param(ANSWER_BASE.replace("Q-billing-9101", "Q-Billing-1") + "&mode=approve", id="a question id of the wrong form"),
    pytest.param(VALID_VERDICT.replace("D-T-9102", "D-X-9102"), id="a decision id of the wrong form"),
    pytest.param(ANSWER_BASE.replace("Q-billing-9101", "Q--billing-9101") + "&mode=approve", id="a question module that starts with a hyphen"),
    pytest.param(ANSWER_BASE.replace("Q-billing-9101", "Q-billing-910") + "&mode=approve", id="a question number of three digits"),
    pytest.param(VALID_VERDICT.replace("D-T-9102", "D-CEO-910"), id="a decision number of three digits"),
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
def test_owner_form__when_a_field_breaks_its_rule__then_it_is_refused_before_the_cli_is_asked(owner_project, owner_key_set, body):
    runner = ScriptedRunner()
    client = owner_client(owner_app(owner_project, runner=runner))
    login = log_in(client, time.time())

    refused = client.post(PREVIEWS, content=body.format(csrf=login.csrf), headers={**OWNER_POST_HEADERS, **login.headers()})

    assert (refused.status_code, refused.json().get("reason"), runner.calls) == (400, "form", [])


# Each is an id the CLI writes: a module name with a digit or a hyphen in it, a number past 9999, and every decision desk.
@pytest.mark.parametrize("question_id", ["Q-shop-2-9101", "Q-2fa-9101", "Q-billing-10000"])
def test_owner_form__when_the_question_id_is_one_the_cli_writes__then_it_reaches_the_cli(owner_project, owner_key_set, question_id):
    runner = ScriptedRunner()
    client = owner_client(owner_app(owner_project, runner=runner))
    login = log_in(client, time.time())

    previewed = post_form(client, PREVIEWS, {**answer_fields(login.csrf), "question_id": question_id}, login.headers())

    assert (previewed.status_code, [call.action.target_id for call in runner.calls]) == (200, [question_id])


@pytest.mark.parametrize("decision_id", ["D-T-9102", "D-P-9102", "D-CTO-9102", "D-CEO-9102", "D-T-10000"])
def test_owner_form__when_the_decision_id_is_one_the_cli_writes__then_it_reaches_the_cli(owner_project, owner_key_set, decision_id):
    runner = ScriptedRunner()
    client = owner_client(owner_app(owner_project, runner=runner))
    login = log_in(client, time.time())

    previewed = post_form(client, PREVIEWS, {**verdict_fields(login.csrf), "decision_id": decision_id}, login.headers())

    assert (previewed.status_code, [call.action.target_id for call in runner.calls]) == (200, [decision_id])


@pytest.mark.parametrize("words", ["Keep\tthem\r\nfor two years.", "w" * 2000], ids=["a tab, a newline and a carriage return", "exactly 2000 characters"])
def test_owner_form__when_the_words_are_what_a_textarea_sends__then_they_reach_the_cli_as_typed(owner_project, owner_key_set, words):
    runner = ScriptedRunner()
    client = owner_client(owner_app(owner_project, runner=runner))
    login = log_in(client, time.time())

    previewed = post_form(client, PREVIEWS, verdict_fields(login.csrf, verdict="no", words=words), login.headers())

    assert (previewed.status_code, [call.action.words for call in runner.calls]) == (200, [words])


CLI_REFUSALS = [
    pytest.param({"previewed": CHANGED}, a_preview, CHANGED.reason, id="changed text on a preview"),
    pytest.param({"previewed": CANNOT_START}, a_preview, NOT_STARTED_REASON, id="a CLI that cannot start"),
    pytest.param({"previewed": WITH_AN_EMAIL}, a_preview, WITH_AN_EMAIL_SHOWN, id="a reason holding an e-mail address"),
    pytest.param({"written": CHANGED}, a_write, CHANGED.reason, id="changed text on a write"),
    pytest.param({"written": HAND_OFF_REFUSED}, a_write, HAND_OFF_REFUSED.reason, id="the hand-off refusing a write"),
]


@pytest.mark.parametrize(("scripted", "attempt", "detail"), CLI_REFUSALS)
def test_owner_call__when_the_cli_refuses__then_it_is_a_conflict_carrying_the_cli_s_reason(owner_project, owner_key_set, scripted, attempt, detail):
    client = owner_client(owner_app(owner_project, runner=ScriptedRunner(**scripted)))
    send = attempt(client, log_in(client, time.time()))

    refused = send()

    assert (refused.status_code, refused.json()) == (409, {"type": "about:blank", "title": "Conflict", "status": 409, "reason": "cli", "detail": detail})


def preview_without_a_cookie(client: TestClient, login: OwnerLogin, clock: MovableClock) -> SendAttempt:
    return lambda: post_form(client, PREVIEWS, verdict_fields(login.csrf))


def preview_with_a_changed_cookie(client: TestClient, login: OwnerLogin, clock: MovableClock) -> SendAttempt:
    return lambda: post_form(client, PREVIEWS, verdict_fields(login.csrf), {"Cookie": f"{COOKIE_NAME}={with_last_character_changed(login.cookie)}"})


def preview_after_a_lock(client: TestClient, login: OwnerLogin, clock: MovableClock) -> SendAttempt:
    assert post_form(client, LOCK, {"csrf": login.csrf}, login.headers()).status_code == 200
    return lambda: post_form(client, PREVIEWS, verdict_fields(login.csrf), login.headers())


def preview_twelve_hours_later(client: TestClient, login: OwnerLogin, clock: MovableClock) -> SendAttempt:
    clock.advance(TWELVE_HOURS)
    return lambda: post_form(client, PREVIEWS, verdict_fields(login.csrf), login.headers())


def test_owner_post__when_the_login_is_a_second_inside_its_life__then_it_still_vouches_for_a_preview(owner_project, owner_key_set):
    clock = MovableClock()
    client = owner_client(owner_app(owner_project, runner=ScriptedRunner(), clock=clock))
    login = log_in(client, clock.now)
    clock.advance(TWELVE_HOURS - 1)

    previewed = post_form(client, PREVIEWS, verdict_fields(login.csrf), login.headers())

    assert previewed.status_code == 200


def preview_with_a_wrong_csrf(client: TestClient, login: OwnerLogin, clock: MovableClock) -> SendAttempt:
    return lambda: post_form(client, PREVIEWS, verdict_fields(with_last_character_changed(login.csrf)), login.headers())


def preview_with_a_wrong_csrf_and_a_broken_form(client: TestClient, login: OwnerLogin, clock: MovableClock) -> SendAttempt:
    broken = {**verdict_fields(with_last_character_changed(login.csrf)), "kind": "delete"}
    return lambda: post_form(client, PREVIEWS, broken, login.headers())


def preview_without_a_csrf(client: TestClient, login: OwnerLogin, clock: MovableClock) -> SendAttempt:
    fields = {name: value for name, value in verdict_fields(login.csrf).items() if name != "csrf"}
    return lambda: post_form(client, PREVIEWS, fields, login.headers())


def write_with_a_wrong_csrf(client: TestClient, login: OwnerLogin, clock: MovableClock) -> SendAttempt:
    return lambda: post_form(client, WRITES, verdict_fields(with_last_character_changed(login.csrf)), login.headers())


def lock_with_a_wrong_csrf(client: TestClient, login: OwnerLogin, clock: MovableClock) -> SendAttempt:
    return lambda: post_form(client, LOCK, {"csrf": with_last_character_changed(login.csrf)}, login.headers())


@pytest.mark.parametrize(("attempt", "reason"), [
    pytest.param(preview_without_a_cookie, "session", id="a preview without a cookie"),
    pytest.param(preview_with_a_changed_cookie, "session", id="a preview with a changed cookie"),
    pytest.param(preview_after_a_lock, "session", id="a preview after a lock"),
    pytest.param(preview_twelve_hours_later, "session", id="a preview twelve hours after the unlock"),
    pytest.param(preview_with_a_wrong_csrf, "csrf", id="a preview with a wrong csrf"),
    pytest.param(preview_with_a_wrong_csrf_and_a_broken_form, "csrf", id="a wrong csrf is refused before the form is judged"),
    pytest.param(preview_without_a_csrf, "csrf", id="a preview without a csrf"),
    pytest.param(write_with_a_wrong_csrf, "csrf", id="a write with a wrong csrf"),
    pytest.param(lock_with_a_wrong_csrf, "csrf", id="a lock with a wrong csrf"),
])
def test_owner_post__when_the_login_does_not_vouch_for_it__then_it_is_refused_with_one_log_line(owner_project, owner_key_set, attempt, reason):
    runner, clock = ScriptedRunner(), MovableClock()
    client = owner_client(owner_app(owner_project, runner=runner, clock=clock))
    send = attempt(client, log_in(client, clock.now), clock)
    lines_before = len(attempt_results(owner_project))

    refused = send()

    assert (refused.status_code, refused.json().get("reason"), runner.calls) == (403, reason, [])
    assert attempt_results(owner_project)[lines_before:] == [f"refused: {reason}"]


def cookie_after_a_lock(project: ProjectLocations, runner: ScriptedRunner, clock: MovableClock) -> SendAttempt:
    client = owner_client(owner_app(project, runner=runner, clock=clock))
    earlier = log_in(client, clock.now)
    assert post_form(client, LOCK, {"csrf": earlier.csrf}, earlier.headers()).status_code == 200
    clock.advance(1)
    log_in(client, clock.now)  # the later login, which the earlier cookie must not open
    return lambda: post_form(client, PREVIEWS, verdict_fields(earlier.csrf), earlier.headers())


def csrf_of_an_earlier_login(project: ProjectLocations, runner: ScriptedRunner, clock: MovableClock) -> SendAttempt:
    client = owner_client(owner_app(project, runner=runner, clock=clock))
    earlier = log_in(client, clock.now)
    assert post_form(client, LOCK, {"csrf": earlier.csrf}, earlier.headers()).status_code == 200
    clock.advance(1)
    later = log_in(client, clock.now)
    return lambda: post_form(client, PREVIEWS, verdict_fields(earlier.csrf), later.headers())


def cookie_from_before_a_restart(project: ProjectLocations, runner: ScriptedRunner, clock: MovableClock) -> SendAttempt:
    earlier = log_in(owner_client(owner_app(project, runner=runner, clock=clock)), clock.now)
    restarted = owner_client(owner_app(project, runner=runner, clock=clock))  # a new launch, with new launch keys
    return lambda: post_form(restarted, PREVIEWS, verdict_fields(earlier.csrf), earlier.headers())


def confirm_of_an_earlier_login(project: ProjectLocations, runner: ScriptedRunner, clock: MovableClock) -> SendAttempt:
    client = owner_client(owner_app(project, runner=runner, clock=clock))
    earlier = log_in(client, clock.now)
    confirm = preview_confirm(client, earlier, verdict_fields(earlier.csrf))
    assert post_form(client, LOCK, {"csrf": earlier.csrf}, earlier.headers()).status_code == 200
    clock.advance(1)
    later = log_in(client, clock.now)
    return lambda: post_form(client, WRITES, verdict_fields(later.csrf, confirm=confirm), later.headers())


REPLAYS = [
    pytest.param(cookie_after_a_lock, "session", id="the cookie after a lock"),
    pytest.param(csrf_of_an_earlier_login, "csrf", id="the CSRF token of an earlier login"),
    pytest.param(cookie_from_before_a_restart, "session", id="a cookie from before a restart"),
    pytest.param(confirm_of_an_earlier_login, "confirm", id="the confirm token of an earlier login"),
]


@pytest.mark.parametrize(("replayed", "reason"), REPLAYS)
def test_owner_token__when_issued_to_an_earlier_login__then_the_later_login_refuses_it(owner_project, owner_key_set, replayed, reason):
    runner, clock = ScriptedRunner(), MovableClock()
    send = replayed(owner_project, runner, clock)
    lines_before = len(attempt_results(owner_project))

    refused = send()

    assert (refused.status_code, refused.json().get("reason"), runner.writes()) == (403, reason, [])
    assert attempt_results(owner_project)[lines_before:] == [f"refused: {reason}"]


LOGGED_ATTEMPTS = [
    pytest.param(ScriptedRunner, a_foreign_origin, "refused: origin", [], id="a gate refusal"),
    pytest.param(ScriptedRunner, a_preview, "preview", [], id="a preview"),
    pytest.param(partial(ScriptedRunner, previewed=CHANGED), a_preview, f"refused: {CHANGED.reason}", [], id="a refusal of the CLI"),
    pytest.param(partial(ScriptedRunner, previewed=CANNOT_START), a_preview, f"refused: {NOT_STARTED_REASON}", [], id="a CLI that cannot start"),
    pytest.param(ScriptedRunner, a_write, "written", WRITTEN.commits, id="a write, with its commit"),
    pytest.param(ScriptedRunner, a_spent_write, "refused: confirm spent", [], id="a write whose confirm was spent"),
]


@pytest.mark.parametrize(("make_runner", "attempt", "result", "commits"), LOGGED_ATTEMPTS)
def test_owner_attempt__when_made__then_exactly_one_log_line_names_its_result_with_its_commits(
    owner_project, owner_key_set, make_runner, attempt, result, commits
):
    client = owner_client(owner_app(owner_project, runner=make_runner()))
    send = attempt(client, log_in(client, time.time()))
    lines_before = len(attempt_lines(owner_project))

    send()

    assert [(line["result"], line["commits"]) for line in attempt_lines(owner_project)[lines_before:]] == [(result, commits)]


CONFIRM_LIFETIME = 600  # ten minutes, written out so a changed constant in the code goes red here
# Past Python's 4300-digit limit on reading an integer: an issue time of any length is refused as not fresh anyway, so only the
# length rule stands between this one and a crash.
OVERLONG_ISSUE_TIME = "1" * 4301
OTHER_WORDS = "Keep the invoices for three years."


@pytest.mark.parametrize("waited", [0, CONFIRM_LIFETIME], ids=["at once", "ten minutes later"])
def test_write__when_confirmed_within_ten_minutes_of_its_preview__then_it_runs_once(owner_project, owner_key_set, waited):
    runner, clock = ScriptedRunner(), MovableClock()
    client = owner_client(owner_app(owner_project, runner=runner, clock=clock))
    login = log_in(client, clock.now)
    confirm = preview_confirm(client, login, verdict_fields(login.csrf))
    clock.advance(waited)

    reply = post_form(client, WRITES, verdict_fields(login.csrf, confirm=confirm), login.headers())

    assert (reply.status_code, reply.json().get("status"), len(runner.writes())) == (200, "written", 1)


@pytest.mark.parametrize("overlapping", [False, True], ids=["after the first write answered", "while the first write's CLI still runs"])
def test_write__when_its_confirm_was_spent__then_nothing_runs(owner_project, owner_key_set, overlapping):
    runner = ScriptedRunner(held=overlapping)
    client = owner_client(owner_app(owner_project, runner=runner))
    login = log_in(client, time.time())
    confirm = preview_confirm(client, login, verdict_fields(login.csrf))
    send = partial(post_form, client, WRITES, verdict_fields(login.csrf, confirm=confirm), login.headers())

    with ThreadPoolExecutor(max_workers=1) as first_sender:
        sending = first_sender.submit(send)
        if overlapping:
            assert runner.write_started.wait(HOLD_SECONDS)
        else:
            sending.result()
        again = send()
        runner.release_writes.set()
        first = sending.result()

    assert first.status_code == 200, first.text
    assert (again.status_code, again.json().get("reason"), len(runner.writes())) == (409, "confirm spent", 1)


def no_confirmation(fields: dict[str, str], confirm: str, clock: MovableClock) -> dict[str, str]:
    return fields


def one_character_off(fields: dict[str, str], confirm: str, clock: MovableClock) -> dict[str, str]:
    return {**fields, "confirm": with_last_character_changed(confirm)}


def a_changed_preview_digest(fields: dict[str, str], confirm: str, clock: MovableClock) -> dict[str, str]:
    issued, digest, mac = confirm.split(".")
    return {**fields, "confirm": ".".join((issued, with_last_character_changed(digest), mac))}


def an_overlong_issue_time(fields: dict[str, str], confirm: str, clock: MovableClock) -> dict[str, str]:
    return {**fields, "confirm": OVERLONG_ISSUE_TIME + confirm[confirm.index("."):]}


def a_second_past_ten_minutes(fields: dict[str, str], confirm: str, clock: MovableClock) -> dict[str, str]:
    clock.advance(CONFIRM_LIFETIME + 1)
    return {**fields, "confirm": confirm}


def other_words(fields: dict[str, str], confirm: str, clock: MovableClock) -> dict[str, str]:
    return {**fields, "confirm": confirm, "words": OTHER_WORDS}


def a_verdict_s_confirm_on_an_answer(fields: dict[str, str], confirm: str, clock: MovableClock) -> dict[str, str]:
    return {**answer_fields(fields["csrf"]), "confirm": confirm}


@pytest.mark.parametrize("changed", [no_confirmation, one_character_off, a_changed_preview_digest, an_overlong_issue_time,
                                     a_second_past_ten_minutes, other_words, a_verdict_s_confirm_on_an_answer],
                         ids=["none", "one character off", "a changed preview digest", "an issue time too long to read", "601 seconds old", "made for other words",
                              "a verdict's confirm on an answer"])
def test_write__when_its_confirm_does_not_match_its_preview__then_nothing_runs(owner_project, owner_key_set, changed):
    runner, clock = ScriptedRunner(), MovableClock()
    client = owner_client(owner_app(owner_project, runner=runner, clock=clock))
    login = log_in(client, clock.now)
    fields = verdict_fields(login.csrf, verdict="no", words=OWNER_WORDS)
    confirm = preview_confirm(client, login, fields)

    reply = post_form(client, WRITES, changed(fields, confirm, clock), login.headers())

    assert (reply.status_code, reply.json().get("reason"), runner.writes()) == (403, "confirm", [])


def test_preview__when_the_cli_refuses_it__then_the_next_read_shows_memory_as_the_cli_read_it(owner_project, owner_key_set):
    decision = owner_project.memory_dir / "decisions" / f"{VERDICT_ON}.md"
    client = owner_client(owner_app(owner_project, runner=ScriptedRunner(previewed=CHANGED), refresh_seconds=NEVER_DUE_SECONDS))
    login = log_in(client, time.time())
    before = client.get(f"/api/decisions/{VERDICT_ON}").json()["status"]
    decision.write_text(decision.read_text().replace("status: pending-review", "status: active"))

    post_form(client, PREVIEWS, verdict_fields(login.csrf), login.headers())

    assert (before, client.get(f"/api/decisions/{VERDICT_ON}").json()["status"]) == ("pending-review", "active")


@pytest.mark.parametrize("cli_answer", [WRITTEN, CHANGED], ids=["written", "refused because the record changed"])
def test_write__when_the_cli_answered__then_the_next_read_shows_memory_as_the_cli_left_it(owner_project, owner_key_set, cli_answer):
    decision = owner_project.memory_dir / "decisions" / f"{VERDICT_ON}.md"

    def the_record_changes_under_the_owner() -> None:
        decision.write_text(decision.read_text().replace("status: pending-review", "status: active"))

    runner = ScriptedRunner(written=cli_answer, on_write=the_record_changes_under_the_owner)
    client = owner_client(owner_app(owner_project, runner=runner, refresh_seconds=NEVER_DUE_SECONDS))
    login = log_in(client, time.time())
    before = client.get(f"/api/decisions/{VERDICT_ON}").json()["status"]
    confirm = preview_confirm(client, login, verdict_fields(login.csrf))

    post_form(client, WRITES, verdict_fields(login.csrf, confirm=confirm), login.headers())

    assert (before, client.get(f"/api/decisions/{VERDICT_ON}").json()["status"]) == ("pending-review", "active")


# Reads a browser makes while unlocked; none may carry a secret of the login.
OWNER_FLOW_READS = [ACCESS, "/api/memory", f"/api/decisions/{VERDICT_ON}", f"{TARGETS}/{VERDICT_ON}"]


class OwnerFlow(BaseModel):
    """Every reply of one owner flow, by where the contract lets a secret appear, and every secret the flow carried."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    granted: Response  # the CSRF token in its body, the cookie in its Set-Cookie
    session: Response  # the CSRF token in its body
    previewed: Response  # the confirm token in its body
    others: list[Response]  # the write, the spent write's problem, the reads, the lock: no secret anywhere
    secrets: dict[str, str]


def carry_out_an_owner_flow(client: TestClient) -> OwnerFlow:
    code = fresh_code(time.time())
    granted = unlock(client, code)
    cookie = granted.cookies[COOKIE_NAME]
    client.cookies.clear()
    csrf = granted.json()["csrf"]
    with_login = {"Cookie": f"{COOKIE_NAME}={cookie}"}
    session = client.get(SESSION, headers=with_login)
    fields = verdict_fields(csrf, verdict="no", words=OWNER_WORDS)
    previewed = post_form(client, PREVIEWS, fields, with_login)
    confirm = previewed.json()["confirm"]
    written = post_form(client, WRITES, {**fields, "confirm": confirm}, with_login)
    spent = post_form(client, WRITES, {**fields, "confirm": confirm}, with_login)
    reads = [client.get(path, headers=with_login) for path in OWNER_FLOW_READS]
    locked = post_form(client, LOCK, {"csrf": csrf}, with_login)
    return OwnerFlow(granted=granted, session=session, previewed=previewed, others=[written, spent, *reads, locked],
                     secrets={"key": TEST_OWNER_KEY, "code": code, "cookie": cookie, "csrf": csrf, "confirm": confirm})


def without_field(reply: Response, name: str) -> str:
    return json.dumps({field: value for field, value in reply.json().items() if field != name})


def header_lines(reply: Response, except_name: str = "") -> list[str]:
    return [f"{name}: {value}" for name, value in reply.headers.items() if name != except_name]


def test_owner_flow__when_carried_out__then_each_secret_appears_only_where_the_contract_puts_it(owner_project, owner_key_set):
    flow = carry_out_an_owner_flow(owner_client(owner_app(owner_project, runner=ScriptedRunner())))

    shown = [without_field(flow.granted, "csrf"), without_field(flow.session, "csrf"), without_field(flow.previewed, "confirm"),
             *(reply.text for reply in flow.others), *header_lines(flow.granted, except_name="set-cookie"),
             *(line for reply in [flow.session, flow.previewed, *flow.others] for line in header_lines(reply))]

    assert [reply.status_code for reply in flow.others] == [200, 409, *[200] * len(OWNER_FLOW_READS), 200]
    assert [name for name, secret in flow.secrets.items() if any(secret in text for text in shown)] == []


def test_owner_log__when_an_owner_flow_is_carried_out__then_it_holds_no_secret_and_none_of_the_owner_s_words(owner_project, owner_key_set):
    flow = carry_out_an_owner_flow(owner_client(owner_app(owner_project, runner=ScriptedRunner())))

    log_text = (owner_project.state_dir / ATTEMPTS_LOG).read_text()

    assert [name for name, secret in {**flow.secrets, "words": OWNER_WORDS}.items() if secret in log_text] == []


# Every record the target test replies to is hidden from this list, which owner_memory.py makes so by naming no ticket.
WAITING_LIST = "/api/waiting"
QUESTION_SECTION = "What the team would do"
DECISION_SECTION = "Decision"


def action_of(target: dict[str, object], csrf: str) -> dict[str, str]:
    """What a reply to the target posts: a verdict on the bound decision, or an answer to the question shown, with the tag as read."""
    if target.get("verdict"):
        return {"kind": "verdict", "decision_id": str(target.get("bound_id")), "verdict": "ok", "rec_tag": str(target.get("rec_tag")), "csrf": csrf}
    return {"kind": "answer", "question_id": str(target.get("id")), "mode": "approve", "rec_tag": str(target.get("rec_tag")), "csrf": csrf}


@pytest.mark.parametrize(("record_id", "target"), [
    pytest.param(VERDICT_ON, {"type": "decision", "id": VERDICT_ON, "bound_id": VERDICT_ON, "bound_kind": "decision", "bound_section": DECISION_SECTION,
                              "bound_text": DECISION_TEXT, "rec_tag": SHOWN_TAG, "digest_day": DIGEST_DAY, "recommends": True, "verdict": True},
                 id="a decision a digest lists"),
    pytest.param(OWNER_QUESTION, {"type": "owner-question", "id": OWNER_QUESTION, "bound_id": OWNER_QUESTION, "bound_kind": "question",
                                  "bound_section": QUESTION_SECTION, "bound_text": QUESTION_TEXT, "rec_tag": QUESTION_TAG, "digest_day": None,
                                  "recommends": True, "verdict": False}, id="an owner question"),
    pytest.param(OUTSIDE_WAITING, {"type": "open-question", "id": OUTSIDE_WAITING, "bound_id": OUTSIDE_WAITING, "bound_kind": "question",
                                   "bound_section": QUESTION_SECTION, "bound_text": OUTSIDE_TEXT, "rec_tag": OUTSIDE_TAG, "digest_day": None,
                                   "recommends": True, "verdict": False}, id="an open question Waiting for you does not list"),
    pytest.param(UNLISTED_DECISION, {"type": "decision", "id": UNLISTED_DECISION, "bound_id": UNLISTED_DECISION, "bound_kind": "decision",
                                     "bound_section": DECISION_SECTION, "bound_text": UNLISTED_TEXT, "rec_tag": UNLISTED_TAG, "digest_day": None,
                                     "recommends": True, "verdict": True}, id="a decision no digest lists yet"),
    pytest.param(DIGIT_TAG_QUESTION, {"type": "owner-question", "id": DIGIT_TAG_QUESTION, "bound_id": DIGIT_TAG_QUESTION, "bound_kind": "question",
                                      "bound_section": QUESTION_SECTION, "bound_text": DIGIT_TAG_TEXT, "rec_tag": DIGIT_TAG, "digest_day": None,
                                      "recommends": True, "verdict": False}, id="a bound text whose tag is all digits"),
    pytest.param(HELD_QUESTION, {"type": "held-default", "id": HELD_QUESTION, "bound_id": HELD_DECISION, "bound_kind": "decision",
                                 "bound_section": DECISION_SECTION, "bound_text": HELD_TEXT, "rec_tag": HELD_TAG, "digest_day": None,
                                 "recommends": True, "verdict": True}, id="a held default, bound to the decision held for the owner"),
    pytest.param(NO_RECOMMENDATION_QUESTION, {"type": "owner-question", "id": NO_RECOMMENDATION_QUESTION, "bound_id": NO_RECOMMENDATION_QUESTION,
                                              "bound_kind": "question", "bound_section": QUESTION_SECTION, "bound_text": "",  # a bare "none" is left out of what a reply carries
                                              "rec_tag": NO_RECOMMENDATION_TAG, "digest_day": None, "recommends": False, "verdict": False},
                 id="an owner question whose recommendation is none"),
    pytest.param(DOTTED_NONE_QUESTION, {"type": "owner-question", "id": DOTTED_NONE_QUESTION, "bound_id": DOTTED_NONE_QUESTION,
                                        "bound_kind": "question", "bound_section": QUESTION_SECTION, "bound_text": DOTTED_NONE_TEXT,
                                        "rec_tag": DOTTED_NONE_TAG, "digest_day": None, "recommends": False, "verdict": False},
                 id="an owner question whose recommendation is none with a full stop"),
])
def test_owner_target__when_a_record_can_be_replied_to__then_it_names_the_bound_text_its_tag_and_type(owner_project, owner_key_set, record_id, target):
    runner = ScriptedRunner()
    client = owner_client(owner_app(owner_project, runner=runner))
    login = log_in(client, time.time())
    assert record_id not in {entry["record"]["id"] for entry in client.get(WAITING_LIST).json()["items"]}

    read = client.get(f"{TARGETS}/{record_id}", headers=login.headers())
    action = action_of(read.json(), login.csrf)
    written = post_form(client, WRITES, {**action, "confirm": preview_confirm(client, login, action)}, login.headers())

    assert (read.status_code, read.json(), written.status_code, [call.action.rec_tag for call in runner.writes()]) == (
        200, target, 200, [target["rec_tag"]])


def no_cookie(client: TestClient, login: OwnerLogin) -> dict[str, str]:
    return {}


def a_cookie_after_a_lock(client: TestClient, login: OwnerLogin) -> dict[str, str]:
    assert post_form(client, LOCK, {"csrf": login.csrf}, login.headers()).status_code == 200
    return login.headers()


# The reads that answer only a live login, the screen's unlocked owner.
LIVE_LOGIN_READS = [
    pytest.param(f"{TARGETS}/{VERDICT_ON}", id="the target read"),
    pytest.param(f"{CHAT_API}/{VERDICT_ON}", id="the chat read"),
    pytest.param(CHAT_API, id="the bare chat read"),
]


@pytest.mark.parametrize("path", LIVE_LOGIN_READS)
@pytest.mark.parametrize("sent", [no_cookie, a_cookie_after_a_lock], ids=["no cookie", "the cookie after a lock"])
def test_owner_target__when_no_live_login_asks__then_it_is_refused_for_the_session(owner_project, owner_key_set, sent, path):
    turn_on(owner_project)  # so a chat read the gate let through would answer the chat, not a missing service
    client = owner_client(chat_app(owner_project, ScriptedAgent()))
    headers = sent(client, log_in(client, time.time()))
    lines_before = len(attempt_results(owner_project))

    refused = client.get(path, headers=headers)

    assert (refused.status_code, refused.json().get("reason")) == (403, "session")
    assert attempt_results(owner_project)[lines_before:] == ["refused: session"]


@pytest.mark.parametrize("record_id", [ANSWERED_QUESTION, "Q-billing-9999"], ids=["an answered question", "an unknown id"])
def test_owner_target__when_nothing_binds_to_the_record__then_it_is_not_found(owner_project, owner_key_set, record_id):
    client = owner_client(owner_app(owner_project))
    login = log_in(client, time.time())
    lines_before = len(attempt_results(owner_project))

    missing = client.get(f"{TARGETS}/{record_id}", headers=login.headers())

    assert (missing.status_code, missing.json(), attempt_results(owner_project)[lines_before:]) == (404, NOT_FOUND, [])
