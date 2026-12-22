"""A record's thread as its page reads it: the real app over HTTP and the real harness_core.harness, on a memory whose committed
thread.jsonl is written here in the command line's format."""

from __future__ import annotations

import json
from http import HTTPStatus
from pathlib import Path

from control_plane.tests.control_plane_runs import MEMORY_FOLDER, api_client, memory_locations
from harness_control_plane.layout import ProjectLocations
from kit.tests.helm_kit_runs import make_repo
from kit.tests.roadmap_runs import MODULE, feature, roadmap, roadmap_text

RECORD_ID = "BIL-001"
THREAD_PATH = f"/api/records/{RECORD_ID}/thread"
ENTRY_COUNT = 23
ADDRESS = "mira@example.com"


def entry_id(number: int) -> str:
    """32 characters with letters in them, so the scrub does not read an id as a long number."""
    return f"{'a' * 30}{number:02d}"


def written(number: int, text: str) -> dict:
    return {"id": entry_id(number), "at": f"2026-12-21T10:{number:02d}:00Z",
            "author": {"kind": "session", "label": "claude-code · 1b2c3d4e"}, "entry_kind": "comment", "text": text}


def thread_project(tmp_path: Path, git_environ: dict[str, str]) -> ProjectLocations:
    lines = [*(written(number, f"Note {number}") for number in range(1, ENTRY_COUNT)), written(ENTRY_COUNT, f"Ask {ADDRESS}")]
    files = {
        "STANDARD.md": "# STANDARD\n",
        f"modules/{MODULE}/roadmap.json": roadmap_text(roadmap([feature(RECORD_ID)])),
        f"conversations/{RECORD_ID}/thread.jsonl": "".join(f"{json.dumps(line, ensure_ascii=False)}\n" for line in lines),
    }
    workspace = tmp_path / "project"
    memory = make_repo(workspace / MEMORY_FOLDER, git_environ, files)
    return memory_locations(workspace, memory)


def test_record_thread__when_memory_does_not_hold_the_record__then_the_reply_is_404(memory_project: ProjectLocations):
    client = api_client(memory_project)

    unknown = client.get("/api/records/BIL-999/thread")
    held = client.get("/api/records/BIL-001/thread")  # the control: a path with no route is a 404 too

    assert [unknown.status_code, held.status_code == HTTPStatus.NOT_FOUND] == [404, False]


def test_record_thread__when_it_holds_23_entries__then_older_leads_from_the_newest_20_to_the_rest(
    tmp_path: Path, git_environ: dict[str, str]
):
    client = api_client(thread_project(tmp_path, git_environ))

    newest = client.get(THREAD_PATH)
    assert newest.status_code == HTTPStatus.OK, newest.text
    rest = client.get(THREAD_PATH, params={"before": newest.json()["older"]})

    pages = [(page["total"], [entry["id"] for entry in page["entries"]], page["older"]) for page in (newest.json(), rest.json())]
    assert pages == [(23, [entry_id(number) for number in range(4, 24)], entry_id(4)),
                     (23, [entry_id(number) for number in range(1, 4)], None)]


def test_record_thread__when_an_entry_holds_an_address__then_the_reply_scrubs_it(tmp_path: Path, git_environ: dict[str, str]):
    client = api_client(thread_project(tmp_path, git_environ))

    newest = client.get(THREAD_PATH)

    assert newest.json()["entries"][-1] == written(23, "Ask [email]")


def test_record_thread__when_it_cannot_be_given__then_the_reply_is_a_problem(tmp_path: Path, git_environ: dict[str, str]):
    project = thread_project(tmp_path, git_environ)
    client = api_client(project)

    unknown_entry = client.get(THREAD_PATH, params={"before": entry_id(99)})
    (project.memory_dir / ".git").rename(tmp_path / "moved.git")
    no_history = client.get(THREAD_PATH)

    assert [reply.status_code for reply in (unknown_entry, no_history)] == [500, 500]
    assert no_history.json() == {"type": "about:blank", "title": "Internal Server Error", "status": 500}


def test_record_thread__when_harness_refuses__then_the_server_goes_on_answering(tmp_path: Path, git_environ: dict[str, str]):
    client = api_client(thread_project(tmp_path, git_environ))

    client.get(THREAD_PATH, params={"before": entry_id(99)})

    assert client.get("/api/memory").status_code == HTTPStatus.OK
