"""A record's thread as its page reads it: the real app over HTTP."""

from __future__ import annotations

from http import HTTPStatus

from control_plane.tests.control_plane_runs import api_client
from harness_control_plane.layout import ProjectLocations


def test_record_thread__when_memory_does_not_hold_the_record__then_the_reply_is_404(memory_project: ProjectLocations):
    client = api_client(memory_project)

    unknown = client.get("/api/records/BIL-999/thread")
    held = client.get("/api/records/BIL-001/thread")  # the control: a path with no route is a 404 too

    assert [unknown.status_code, held.status_code == HTTPStatus.NOT_FOUND] == [404, False]
