"""Every /api reply's frame: what the memory read says about itself, and the headers no reply goes without."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from starlette.testclient import TestClient

from control_plane.tests.control_plane_runs import MEMORY_FOLDER, MODULE, PUBLIC_PORT, control_plane_app

BROKEN_QUESTION = "inbox/helm/Q-billing-0002.md"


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


@pytest.mark.parametrize(("path", "status"), [("/api/home", 200), ("/api/record/BIL-999", 404)])
def test_api_reply__when_served__then_it_can_be_neither_stored_sniffed_nor_framed(memory_project, path, status):
    client = TestClient(control_plane_app(memory_project), base_url=f"http://127.0.0.1:{PUBLIC_PORT}")
    reply = client.get(path)
    assert reply.status_code == status
    assert reply.headers["cache-control"] == "no-store"
    assert reply.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in reply.headers["content-security-policy"]
