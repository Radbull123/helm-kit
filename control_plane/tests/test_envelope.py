"""Every /api reply's frame: what the memory read says about itself, and the headers no reply goes without."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from httpx2 import Response
from starlette.testclient import TestClient

from fastapi import FastAPI

from control_plane.tests.control_plane_runs import (
    MEMORY_FOLDER,
    MODULE,
    PUBLIC_PORT,
    ROADMAP,
    TEST_OWNER_KEY,
    checked_by_hand,
    control_plane_app,
    run_the_refreshers_check,
)
from control_plane.tests.owner_runs import OWNER_HOST, fresh_code, log_in, unlock
from control_plane.tests.read_memory import record_text
from harness_control_plane.layout import ProjectLocations
from harness_control_plane.owner.keys import KEY_NAME

BROKEN_QUESTION = "inbox/helm/Q-billing-0002.md"
ROADMAP_FILE = f"modules/{MODULE}/roadmap.json"
OPEN_QUESTION = record_text({"id": "Q-billing-0002", "status": "open", "module": MODULE, "recorded_at": "2026-11-04T10:00:00Z"},
                            "Q-billing-0002 · How often do we retry a payment?", {"Question": "Three times or five?"})
CRASH_PATH = "/api/test-only-crash"
VALIDATED_PATH = "/api/test-only-count"
API_ERRORS = [
    pytest.param("GET", "/api/tasks/BIL-999", 404, "not found", id="unknown record"),
    pytest.param("POST", "/api/home", 405, "Method Not Allowed", id="wrong method"),
    pytest.param("GET", CRASH_PATH, 500, "server error", id="a route that crashes"),
    pytest.param("GET", f"{VALIDATED_PATH}?count=many", 422, "invalid request", id="a parameter that fails validation"),
]
OWN_HOST = f"127.0.0.1:{PUBLIC_PORT}"
FOREIGN_HOST = f"evil.test:{PUBLIC_PORT}"
# FastAPI serves these unless an app turns them off; the API's shape is no business of a page on another origin.
DOCUMENTATION_PATHS = ["/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"]
DOCUMENTATION_MARKS = ("swagger", "redoc", '"openapi"')  # what each of those pages holds


def crash() -> None:
    raise RuntimeError("a route failed")


def count_things(count: int) -> None:
    """Takes a number, so a request can fail FastAPI's validation, which no /api route of the app's own can today."""


def app_with_test_only_routes(locations: ProjectLocations) -> FastAPI:
    """The real app plus /api routes that raise and validate: errors reached without patching the app's own code."""
    app = control_plane_app(locations)
    app.add_api_route(CRASH_PATH, crash)
    app.add_api_route(VALIDATED_PATH, count_things)
    return app


def api_client(locations: ProjectLocations) -> TestClient:
    return TestClient(app_with_test_only_routes(locations), base_url=f"http://{OWN_HOST}", raise_server_exceptions=False)


@pytest.mark.parametrize("reload_fails", [False, True], ids=["a fresh read", "a reload that fails"])
def test_envelope__when_memory_is_read__then_meta_carries_the_read_time_and_a_note_only_after_a_failed_reload(
    memory_project, reload_fails
):
    before = datetime.now(UTC)
    client = TestClient(control_plane_app(memory_project), base_url=f"http://127.0.0.1:{PUBLIC_PORT}")
    first = client.get("/api/home").json()
    if reload_fails:
        (memory_project.memory_dir / BROKEN_QUESTION).mkdir(parents=True)

    reply = client.get("/api/home").json()

    after = datetime.now(UTC)
    meta = reply["meta"]
    assert before <= datetime.fromisoformat(meta["loaded_at"]) <= after
    assert (meta["memory_name"], meta["modules"], reply["view"]) == (MEMORY_FOLDER, [MODULE], first["view"])
    if reload_fails:
        assert "IsADirectoryError" in meta["failure_note"]
        assert "Showing the copy read at" in meta["failure_note"]
    else:
        assert meta["failure_note"] == ""


def home_reply(memory_project) -> dict:
    return TestClient(control_plane_app(memory_project), base_url=f"http://127.0.0.1:{PUBLIC_PORT}").get("/api/home").json()


def test_envelope__when_a_view_is_read__then_its_schema_version_is_2(memory_project):
    assert home_reply(memory_project)["schema"] == 2


def test_envelope__when_a_view_is_read__then_the_modules_are_not_at_the_top_level(memory_project):
    assert "modules" not in home_reply(memory_project)


def test_envelope__when_a_check_finds_nothing_changed__then_meta_loaded_at_moves_to_the_check(memory_project):
    app = checked_by_hand(memory_project)
    client = TestClient(app, base_url=f"http://127.0.0.1:{PUBLIC_PORT}")
    first = client.get("/api/home").json()

    before = datetime.now(UTC)
    run_the_refreshers_check(app)
    after = datetime.now(UTC)

    reply = client.get("/api/home").json()
    assert before <= datetime.fromisoformat(reply["meta"]["loaded_at"]) <= after
    assert reply["view"] == first["view"]


def question_path_made_a_folder(memory: Path) -> None:
    (memory / BROKEN_QUESTION).mkdir(parents=True)


def roadmap_whose_features_are_a_number(memory: Path) -> None:
    (memory / ROADMAP_FILE).write_text(json.dumps({"module": MODULE, "features": 1}))


def memory_read_again_with_an_open_question(memory: Path) -> None:
    question = memory / BROKEN_QUESTION
    if question.is_dir():
        question.rmdir()
    question.parent.mkdir(parents=True, exist_ok=True)
    question.write_text(OPEN_QUESTION)
    (memory / ROADMAP_FILE).write_text(json.dumps(ROADMAP) + "\n")


@pytest.mark.parametrize(("break_memory", "error_name"), [
    pytest.param(question_path_made_a_folder, "IsADirectoryError", id="an OSError"),
    pytest.param(roadmap_whose_features_are_a_number, "TypeError", id="an error that is not an OSError"),
])
def test_envelope__when_memory_reads_again_after_a_failed_check__then_the_failure_note_goes_and_the_new_memory_shows(
    memory_project, break_memory, error_name
):
    app = checked_by_hand(memory_project)
    client = TestClient(app, base_url=f"http://127.0.0.1:{PUBLIC_PORT}")
    break_memory(memory_project.memory_dir)
    run_the_refreshers_check(app)
    assert error_name in client.get("/api/home").json()["meta"]["failure_note"]

    memory_read_again_with_an_open_question(memory_project.memory_dir)
    run_the_refreshers_check(app)

    reply = client.get("/api/home").json()
    assert (reply["meta"]["failure_note"], [module["open_questions"] for module in reply["view"]["modules"]]) == ("", [1])


def asked(method: str, path: str, host: str = OWN_HOST) -> Callable[[TestClient], Response]:
    return lambda client: client.request(method, path, headers={"Host": host}, follow_redirects=False)


def an_unlocked_session(client: TestClient) -> Response:
    login = log_in(client, time.time())
    return client.get("/api/owner/session", headers={"Host": OWNER_HOST, **login.headers()})


def a_granted_unlock(client: TestClient) -> Response:
    return unlock(client, fresh_code(time.time()))


@pytest.mark.parametrize(("ask", "status"), [
    pytest.param(asked("GET", "/api/home"), 200, id="a view"),
    pytest.param(asked("GET", "/api/questions/BIL-001"), 308, id="a record asked under another kind"),
    *[pytest.param(asked(*error.values[:2]), error.values[2], id=error.id) for error in API_ERRORS],
    pytest.param(asked("GET", "/api/home", FOREIGN_HOST), 403, id="a host that is not its own"),
    pytest.param(an_unlocked_session, 200, id="an unlocked owner session, which carries the CSRF token"),
    pytest.param(a_granted_unlock, 200, id="a granted unlock, which sets the login cookie"),
])
def test_api_reply__when_served__then_it_can_be_neither_stored_sniffed_nor_framed(memory_project, monkeypatch, ask, status):
    monkeypatch.setenv(KEY_NAME, TEST_OWNER_KEY)  # the owner rows need a key; every other row answers the same with one
    reply = ask(api_client(memory_project))
    assert reply.status_code == status
    assert reply.headers["cache-control"] == "no-store"
    assert reply.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in reply.headers["content-security-policy"]


@pytest.mark.parametrize(("method", "path", "status", "message"), API_ERRORS)
def test_api_error__when_a_request_fails__then_the_reply_is_an_error_envelope(memory_project, method, path, status, message):
    reply = api_client(memory_project).request(method, path)
    assert (reply.status_code, reply.json()) == (status, {"schema": 2, "error": message})


@pytest.mark.parametrize("path", ["/api/home/", f"http://{OWN_HOST}//api//home", "/api//home"])
def test_api_path__when_written_with_extra_slashes__then_it_is_the_same_view(memory_project, path):
    client = api_client(memory_project)
    assert client.get(path).json()["view"] == client.get("/api/home").json()["view"]


@pytest.mark.parametrize("path", DOCUMENTATION_PATHS)
def test_api__when_asked_for_its_own_documentation__then_it_serves_none(memory_project, path):
    reply = api_client(memory_project).get(path)
    assert reply.status_code == 404
    assert [mark for mark in DOCUMENTATION_MARKS if mark in reply.text.lower()] == []


def test_openapi__when_generated__then_every_api_reply_requires_its_schema_version(memory_project):
    """The front end's types are generated from this document: an optional `schema` would let a reply without one type-check."""
    document = control_plane_app(memory_project).openapi()
    components = document["components"]["schemas"]
    reply_schemas = {response["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[1]
                     for path, operations in document["paths"].items() if path.startswith("/api/")
                     for operation in operations.values() for status, response in operation["responses"].items()
                     if "content" in response}
    assert {"ErrorEnvelope", "Envelope_HomeView_"} <= reply_schemas
    assert [name for name in sorted(reply_schemas) if "schema" not in components[name].get("required", [])] == []
