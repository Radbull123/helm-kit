"""Every /api reply's frame: what the memory read says about itself, and the headers no reply goes without."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from starlette.testclient import TestClient

from fastapi import FastAPI

from control_plane.tests.control_plane_runs import MEMORY_FOLDER, MODULE, PUBLIC_PORT, control_plane_app
from harness_control_plane.layout import ProjectLocations

BROKEN_QUESTION = "inbox/helm/Q-billing-0002.md"
CRASH_PATH = "/api/test-only-crash"
API_ERRORS = [("GET", "/api/record/BIL-999", 404, "not found"), ("POST", "/api/home", 405, "Method Not Allowed"),
              ("GET", CRASH_PATH, 500, "server error")]
API_ERROR_IDS = ["unknown record", "wrong method", "a route that crashes"]
FASTAPI_VALIDATION_STATUS = "422"  # FastAPI documents it on every route with parameters; no /api parameter can fail validation


def crash() -> None:
    raise RuntimeError("a route failed")


def app_with_a_crashing_route(locations: ProjectLocations) -> FastAPI:
    """The real app plus one /api route that raises: a crash reached without patching the app's own code."""
    app = control_plane_app(locations)
    app.add_api_route(CRASH_PATH, crash)
    return app


def api_client(locations: ProjectLocations) -> TestClient:
    return TestClient(app_with_a_crashing_route(locations), base_url=f"http://127.0.0.1:{PUBLIC_PORT}", raise_server_exceptions=False)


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


@pytest.mark.parametrize(("method", "path", "status"), [("GET", "/api/home", 200), *[error[:3] for error in API_ERRORS]],
                         ids=["a view", *API_ERROR_IDS])
def test_api_reply__when_served__then_it_can_be_neither_stored_sniffed_nor_framed(memory_project, method, path, status):
    reply = api_client(memory_project).request(method, path)
    assert reply.status_code == status
    assert reply.headers["cache-control"] == "no-store"
    assert reply.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in reply.headers["content-security-policy"]


@pytest.mark.parametrize(("method", "path", "status", "message"), API_ERRORS, ids=API_ERROR_IDS)
def test_api_error__when_a_request_fails__then_the_reply_is_an_error_envelope(memory_project, method, path, status, message):
    reply = api_client(memory_project).request(method, path)
    assert (reply.status_code, reply.json()) == (status, {"schema": 1, "error": message})


def test_openapi__when_generated__then_every_api_reply_requires_its_schema_version(memory_project):
    """The front end's types are generated from this document: an optional `schema` would let a reply without one type-check."""
    document = control_plane_app(memory_project).openapi()
    components = document["components"]["schemas"]
    reply_schemas = {response["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[1]
                     for path, operations in document["paths"].items() if path.startswith("/api/")
                     for operation in operations.values() for status, response in operation["responses"].items()
                     if "content" in response and status != FASTAPI_VALIDATION_STATUS}
    assert {"ErrorEnvelope", "Envelope_HomeView_"} <= reply_schemas
    assert [name for name in sorted(reply_schemas) if "schema" not in components[name].get("required", [])] == []
