"""Each read view, served from a memory with one record of each kind, is the view the builders gave before S2 moved them."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from control_plane.tests.control_plane_runs import PUBLIC_PORT, control_plane_app

CAPTURED_VIEWS = json.loads((Path(__file__).parent / "read_views.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("request_path", list(CAPTURED_VIEWS))
def test_read_view__when_served_from_the_fixture_memory__then_it_is_the_view_captured_before_the_move(read_memory_project, request_path):
    client = TestClient(control_plane_app(read_memory_project), base_url=f"http://127.0.0.1:{PUBLIC_PORT}")
    reply = client.get(request_path)
    assert reply.status_code == 200, reply.text
    assert reply.json()["view"] == CAPTURED_VIEWS[request_path]
