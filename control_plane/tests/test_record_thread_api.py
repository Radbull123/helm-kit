"""A record's thread as its page reads it: the real app over HTTP and the real harness_core.harness, on a memory whose committed
thread.jsonl is written here in the command line's format."""

from __future__ import annotations

import json
from http import HTTPStatus
from pathlib import Path

from control_plane.tests.control_plane_runs import MEMORY_FOLDER, api_client, memory_locations
from control_plane.tests.loop_runs import in_own_loop
from harness_control_plane.layout import ProjectLocations
from harness_control_plane.memory.threads import HarnessThreads
from kit.tests.helm_kit_runs import git_lines, make_repo, write_files
from kit.tests.roadmap_runs import MODULE, feature, roadmap, roadmap_text

RECORD_ID = "BIL-001"
THREAD_PATH = f"/api/records/{RECORD_ID}/thread"
ENTRY_COUNT = 23
ADDRESS = "mira@example.com"
AGENT = "claude-code · 1b2c3d4e"


def entry_id(number: int) -> str:
    """32 characters with letters in them, so the scrub does not read an id as a long number."""
    return f"{'a' * 30}{number:02d}"


def written(number: int, text: str, label: str = AGENT) -> dict:
    return {"id": entry_id(number), "at": f"2026-12-21T10:{number:02d}:00Z",
            "author": {"kind": "session", "label": label}, "entry_kind": "reply", "text": text}


def thread_project(tmp_path: Path, git_environ: dict[str, str], last_words: str = f"Ask {ADDRESS}", last_label: str = AGENT) -> ProjectLocations:
    lines = [*(written(number, f"Note {number}") for number in range(1, ENTRY_COUNT)), written(ENTRY_COUNT, last_words, last_label)]
    files = {
        "STANDARD.md": "# STANDARD\n",
        f"modules/{MODULE}/roadmap.json": roadmap_text(roadmap([feature(RECORD_ID)])),
        "decisions/D-T-0001.md": "---\nid: D-T-0001\nstatus: active\nrecorded_at: 2026-12-20T09:00:00Z\n---\n# D-T-0001 · By post\n",
        f"conversations/{RECORD_ID}/thread.jsonl": "".join(f"{json.dumps(line, ensure_ascii=False)}\n" for line in lines),
    }
    workspace = tmp_path / "project"
    memory = make_repo(workspace / MEMORY_FOLDER, git_environ, files)
    return memory_locations(workspace, memory)


def test_record_thread__when_memory_does_not_hold_the_record__then_the_reply_is_404(memory_project: ProjectLocations):
    client = api_client(memory_project)

    unknown = client.get("/api/records/BIL-999/thread")
    held = client.get("/api/records/BIL-001/thread")  # the control: a path with no route is a 404 too

    assert [unknown.status_code, held.status_code] == [404, 200]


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

    [last] = [entry for entry in newest.json()["entries"] if entry["id"] == entry_id(ENTRY_COUNT)]
    assert last == {**written(ENTRY_COUNT, "Ask [email]"), "author": {"kind": "session", "label": AGENT, "agent": True}, "picked": None, "decision": None, "verdict": None, "before": None, "after": None}


def test_threads__when_a_history_holds_an_address__then_its_words_and_label_leave_the_memory_layer_scrubbed(tmp_path: Path, git_environ: dict[str, str]):
    project = thread_project(tmp_path, git_environ, last_label=ADDRESS)

    page = in_own_loop(HarnessThreads.load(project.memory_dir).page(RECORD_ID, None))

    assert [(entry.text, entry.author.label) for entry in page.entries if entry.id == entry_id(ENTRY_COUNT)] == [("Ask [email]", "[email]")]


def test_record_thread__when_its_words_name_records__then_the_page_names_those_memory_holds_and_not_the_record_itself(tmp_path: Path, git_environ: dict[str, str]):
    project = thread_project(tmp_path, git_environ, "D-T-0001 answers Q-billing-0001 for BIL-001; D-T-0009 does not exist")

    newest = api_client(project).get(THREAD_PATH).json()

    assert (newest["mentions"], newest["acceptance_mentions"]) == ([{"id": "D-T-0001", "kind": "decision"}], [])


QUESTION_ID, DECISION_ID = "Q-billing-0001", "D-T-0002"
QUESTION_FILE = f"inbox/helm/{QUESTION_ID}.md"


def question_text(status: str) -> str:
    return (f"---\nid: {QUESTION_ID}\nstatus: {status}\nmodule: {MODULE}\nrecorded_at: 2026-12-20T09:00:00Z\n---\n# {QUESTION_ID} · How is it sent?\n\n"
            "## Options the team sees\n- A. By post\n- B. By courier\n")


def test_record_thread__when_a_question_was_answered_before_it_had_a_thread__then_its_answer_gives_the_picked_option_and_the_decision(
    tmp_path: Path, git_environ: dict[str, str]
):
    project = tmp_path / "project"
    memory = make_repo(project / MEMORY_FOLDER, git_environ, {"STANDARD.md": "# STANDARD\n", QUESTION_FILE: question_text("open")})
    write_files(memory, {
        QUESTION_FILE: question_text("answered"),
        f"decisions/{DECISION_ID}.md": f"---\nid: {DECISION_ID}\nstatus: active\nrecorded_at: 2026-12-20T10:00:00Z\n---\n# {DECISION_ID} · By courier\n\n## Decision\nSend it by courier.\n",
        f"outbox/{MODULE}/{QUESTION_ID}.answered.md": f"---\nquestion: {QUESTION_ID}\ndecision: {DECISION_ID}\nanswered_by: mira\n---\nB, from May\n"})
    git_lines(memory, git_environ, "add", "--all")
    git_lines(memory, git_environ, "commit", "--quiet", "-m", "answered")

    entries = api_client(memory_locations(project, memory)).get(f"/api/records/{QUESTION_ID}/thread").json()["entries"]

    assert [(entry["entry_kind"], entry["text"], entry["picked"], entry["decision"], entry["before"], entry["after"]) for entry in entries] == [
        ("status", "open", None, None, None, "open"),
        ("answer", "B, from May", {"letter": "B", "text": "By courier"}, DECISION_ID, None, None),
        ("status", "open → answered", None, None, "open", "answered")]


def test_record_thread__when_it_cannot_be_given__then_the_reply_is_a_problem(tmp_path: Path, git_environ: dict[str, str]):
    project = thread_project(tmp_path, git_environ)
    client = api_client(project)

    unknown_entry = client.get(THREAD_PATH, params={"before": entry_id(99)})
    after_it = client.get("/api/memory")  # harness refuses by SystemExit, which must not take the server with it
    (project.memory_dir / ".git").rename(tmp_path / "moved.git")
    no_history = client.get(THREAD_PATH)

    assert [reply.status_code for reply in (unknown_entry, after_it, no_history)] == [500, 200, 500]
    assert no_history.json() == {"type": "about:blank", "title": "Internal Server Error", "status": 500}
