"""Each read view, served from a memory with one record of each kind, is the view the builders gave before S2 moved them;
serving them writes nothing to memory and shows no secret memory holds."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from control_plane.tests.control_plane_runs import PUBLIC_PORT, control_plane_app
from control_plane.tests.read_memory import READ_MEMORY_FILES, READ_MEMORY_FOLDER
from harness_control_plane.layout import ProjectLocations
from kit.tests.helm_kit_runs import make_repo

CAPTURED_VIEWS = json.loads((Path(__file__).parent / "read_views.json").read_text(encoding="utf-8"))
# Each secret matches one scrub rule, and sits where memory text reaches a view by its own path.
SECRET_IN_A_LIST = "ghp_abcdefghijklmnopqrstuvwx"
SECRET_IN_A_SECTION_NAME = "anna.secret@example.org"
SECRET_IN_A_TASK_FIELD = "AKIAABCDEFGHIJKLMNOP"
SECRET_IN_ANSWERED_BY = "ops-lead@example.net"
SECRET_PLACES = {
    "inbox/helm/Q-billing-0001.md": ("tags: [owner]", f"tags: [owner, {SECRET_IN_A_LIST}]"),
    "decisions/D-T-0001.md": ("## Decision", f"## Ask {SECRET_IN_A_SECTION_NAME}\nBefore any change.\n\n## Decision"),
    "modules/billing/roadmap.json": ('"id": "BIL-001",', f'"id": "BIL-001", "depends_on": "{SECRET_IN_A_TASK_FIELD}",'),
    "outbox/helm/Q-shipping-0004.answered.md": ("answered_by: human:owner", f"answered_by: human:{SECRET_IN_ANSWERED_BY}"),
}
SECRET_HOLDERS = ["Q-billing-0001", "D-T-0001", "BIL-001", "Q-shipping-0004"]


def api_client(locations: ProjectLocations) -> TestClient:
    return TestClient(control_plane_app(locations), base_url=f"http://127.0.0.1:{PUBLIC_PORT}")


def served_texts(locations: ProjectLocations, request_paths: list[str]) -> list[str]:
    client = api_client(locations)
    replies = [client.get(request_path) for request_path in request_paths]
    assert [reply.status_code for reply in replies] == [200] * len(request_paths)
    return [reply.text for reply in replies]


@pytest.mark.parametrize("request_path", list(CAPTURED_VIEWS))
def test_read_view__when_served_from_the_fixture_memory__then_it_is_the_view_captured_before_the_move(read_memory_project, request_path):
    reply = api_client(read_memory_project).get(request_path)
    assert reply.status_code == 200, reply.text
    assert reply.json()["view"] == CAPTURED_VIEWS[request_path]


def memory_tree(memory: Path) -> dict[str, bytes]:
    """Every file under the memory, .git included, by its path inside it."""
    return {str(path.relative_to(memory)): path.read_bytes() for path in sorted(memory.rglob("*")) if path.is_file()}


def test_read_views__when_every_view_is_served__then_the_memory_tree_is_left_as_it_was(read_memory_project):
    before = memory_tree(read_memory_project.memory_dir)
    served_texts(read_memory_project, list(CAPTURED_VIEWS))
    assert memory_tree(read_memory_project.memory_dir) == before


def with_secret(text: str, anchor: str, replacement: str) -> str:
    assert anchor in text, f"the fixture no longer holds {anchor!r}"
    return text.replace(anchor, replacement, 1)


def test_read_views__when_memory_holds_secrets_in_a_list_a_section_name_a_task_field_and_an_answer__then_no_view_shows_one(tmp_path, git_environ):
    files = {**READ_MEMORY_FILES, **{path: with_secret(READ_MEMORY_FILES[path], *change) for path, change in SECRET_PLACES.items()}}
    workspace = tmp_path / "project"
    memory = make_repo(workspace / READ_MEMORY_FOLDER, git_environ, files)
    locations = ProjectLocations(workspace_root=workspace, memory_dir=memory, state_dir=workspace / ".harness" / "state")
    texts = served_texts(locations, [*CAPTURED_VIEWS, *(f"/api/record/{record_id}" for record_id in SECRET_HOLDERS)])
    shown = [secret for secret in (SECRET_IN_A_LIST, SECRET_IN_A_SECTION_NAME, SECRET_IN_A_TASK_FIELD, SECRET_IN_ANSWERED_BY)
             if any(secret in text for text in texts)]
    assert shown == []
