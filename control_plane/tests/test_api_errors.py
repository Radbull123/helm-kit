"""Every refusal and failure the API answers, on any path, and the headers on every /api reply, entered over HTTP through the real app."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from control_plane.tests.control_plane_runs import PUBLIC_PORT, control_plane_app, opened
from harness_control_plane.layout import ProjectLocations

CRASH_PATH = "/api/test-only-crash"
OWN_HOST, FOREIGN_HOST = f"127.0.0.1:{PUBLIC_PORT}", f"evil.example:{PUBLIC_PORT}"
API_HEADERS = {"cache-control": "no-store", "x-content-type-options": "nosniff",
               "content-security-policy": "default-src 'none'; frame-ancestors 'none'"}


def crash() -> None:
    raise RuntimeError("a route failed")


def client_with_test_only_routes(locations: ProjectLocations) -> TestClient:
    app = control_plane_app(locations)
    app.add_api_route(CRASH_PATH, crash)
    return opened(TestClient(app, base_url=f"http://{OWN_HOST}", raise_server_exceptions=False))


@pytest.mark.parametrize(("method", "path", "host", "status", "title"), [
    ("GET", "/api/decisions/D-T-9999", OWN_HOST, 404, "Not Found"),
    ("GET", "/api/nothing", OWN_HOST, 404, "Not Found"),
    ("POST", "/api/memory", OWN_HOST, 405, "Method Not Allowed"),
    ("GET", "/api/memory", FOREIGN_HOST, 403, "Forbidden"),
    ("GET", CRASH_PATH, OWN_HOST, 500, "Internal Server Error"),
    ("GET", "/api/questions?priority=P7", OWN_HOST, 422, "Unprocessable Entity"),  # Python 3.12's phrase
    ("GET", "/r/D-T-9001", OWN_HOST, 404, "Not Found"),
], ids=["unknown record", "unknown path", "wrong method", "foreign host", "a route that raises", "a parameter outside its query", "a former page address"])
def test_api_error__when_a_request_fails__then_the_reply_is_its_status_with_the_one_problem_body(
    record_project, method, path, host, status, title
):
    reply = client_with_test_only_routes(record_project).request(method, path, headers={"Host": host})
    assert (reply.status_code, reply.headers["content-type"], reply.json()) == (
        status, "application/problem+json", {"type": "about:blank", "title": title, "status": status})


def test_api_error__when_a_method_is_not_served__then_allow_names_the_one_that_is(record_project):
    reply = client_with_test_only_routes(record_project).post("/api/memory", headers={"Host": OWN_HOST})
    assert (reply.status_code, reply.headers.get("allow")) == (405, "GET")


@pytest.mark.parametrize(("method", "path", "host", "status"), [
    ("GET", "/api/decisions/D-T-9001", OWN_HOST, 200), ("GET", "/api/decisions", OWN_HOST, 200),
    ("GET", "/api/memory", OWN_HOST, 200), ("GET", "/api/settings", OWN_HOST, 200),
    ("GET", "/api/tasks/D-T-9001", OWN_HOST, 308),
    ("GET", "/api/decisions/D-T-9999", OWN_HOST, 404), ("POST", "/api/memory", OWN_HOST, 405),
    ("GET", "/api/memory", FOREIGN_HOST, 403),
    # A whole URL: a path that starts `//` would be read as a host by the client.
    ("GET", "/api/tasks/", OWN_HOST, 200), ("GET", f"http://{OWN_HOST}//api//tasks", OWN_HOST, 200),
], ids=["record", "collection", "memory", "settings", "redirect", "not found", "wrong method", "foreign host", "a trailing slash",
        "doubled slashes"])
def test_api_reply__when_served__then_it_can_be_neither_stored_sniffed_nor_framed(record_project, method, path, host, status):
    reply = client_with_test_only_routes(record_project).request(method, path, headers={"Host": host}, follow_redirects=False)
    assert reply.status_code == status
    assert {name: reply.headers.get(name) for name in API_HEADERS} == API_HEADERS
