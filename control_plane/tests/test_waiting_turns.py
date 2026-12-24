"""GET /api/waiting's turn rule, entered over HTTP through the real app and the real harness on a real memory: a record is listed while harness
says it is the owner's turn, or cannot tell. Every expected value is written by hand from the memory below and the table of C1's turn."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from control_plane.tests.control_plane_runs import MEMORY_FOLDER, NEVER_DUE_SECONDS, api_client, memory_locations
from control_plane.tests.list_memory import task
from control_plane.tests.waiting_memory import WAITING_ROADMAPS, question_file, record_file
from harness_control_plane.layout import ProjectLocations
from kit.tests.helm_kit_runs import make_repo

AGENT, OWNER = {"kind": "session", "label": "claude-code · 1b2c3d4e"}, {"kind": "owner", "label": "Mira"}
QUESTION, TEAM_QUESTION, HELD, PENDING_TASK = "Q-billing-9001", "Q-billing-9002", "Q-billing-9003", "BIL-902"
PROPOSED_TASK = "BIL-904"
MISTYPED, ESCALATED, ESCALATION, BROKEN = "D-T-9001", "Q-billing-9004", "E-9001", "Q-billing-9005"
SHIPPING_ROADMAP = "modules/shipping/roadmap.json"
NO_ACCESS_MODE, FOLDER_MODE = 0o000, 0o755


def said(record_id: str, *lines: tuple[dict, str]) -> tuple[str, str]:
    """The record's thread: each line an author and a kind, a minute apart, all after the records were written."""
    entries = [{"id": f"{'a' * 30}{number:02d}", "at": f"2026-12-21T10:{number:02d}:00Z", "author": author, "entry_kind": kind, "text": "x"}
               for number, (author, kind) in enumerate(lines)]
    return f"conversations/{record_id}/thread.jsonl", "".join(f"{json.dumps(entry)}\n" for entry in entries)


def question(record_id: str, **front: str) -> tuple[str, str]:
    return question_file(record_id, "Which day?", {"status": "open", "module": "billing", "recorded_at": "2026-12-20T09:00:00Z", **front},
                         {"What the team would do": "Monday."})


FILES = dict([
    question(QUESTION, tags="[owner]"), question(TEAM_QUESTION), question(HELD, held_until="owner-ok", lead_answer="D-T-9999"), question(ESCALATED),
    record_file("escalations", ESCALATION, "Which day?", {"status": "open", "question": ESCALATED, "recorded_at": "2026-12-20T10:00:00Z"}),
    record_file("decisions", MISTYPED, "By post", {"status": "actve", "priority": "P0", "recorded_at": "2026-12-20T09:00:00Z"}),  # names no ticket
]) | WAITING_ROADMAPS | {"STANDARD.md": "# STANDARD\n"}
BY_STATE = {(QUESTION, "owner-question", QUESTION), (HELD, "owner-question", None), (ESCALATED, "escalation", ESCALATION), (MISTYPED, "unreadable", None)}


def memory_with(tmp_path: Path, git_environ: dict[str, str], *files: tuple[str, str]) -> ProjectLocations:
    workspace = tmp_path / "project"
    return memory_locations(workspace, make_repo(workspace / MEMORY_FOLDER, git_environ, FILES | dict(files)))


def waiting_in(client: TestClient) -> dict:
    reply = client.get("/api/waiting")
    assert reply.status_code == 200, reply.text
    return reply.json()


def rows_of(reply: dict) -> set[tuple[str, str, str | None]]:
    """Each record, why it is listed and what a reply to it binds to."""
    return {(item["record"]["id"], item["reason"], item["bound"] and item["bound"]["id"]) for item in reply["items"]}


def test_waiting__when_the_owner_answered_in_the_history__then_the_record_leaves_the_list_until_an_agent_asks(tmp_path, git_environ):
    project = memory_with(tmp_path, git_environ, said(QUESTION, (OWNER, "comment")), said(ESCALATED, (OWNER, "comment"), (AGENT, "step"), (AGENT, "question")))

    assert rows_of(waiting_in(api_client(project))) == BY_STATE - {(QUESTION, "owner-question", QUESTION)}


def test_waiting__when_an_agent_asks_on_a_record_no_reason_holds__then_it_is_listed_whatever_its_ticket_with_what_a_reply_would_bind_to(tmp_path, git_environ):
    project = memory_with(tmp_path, git_environ, *(said(record_id, (AGENT, "question")) for record_id in (TEAM_QUESTION, PENDING_TASK)))

    reply = waiting_in(api_client(project))

    assert rows_of(reply) == BY_STATE | {(TEAM_QUESTION, "agent-question", TEAM_QUESTION), (PENDING_TASK, "agent-question", None)}
    assert {item["waits_since"] for item in reply["items"] if item["reason"] == "agent-question"} == {None}


def test_waiting__when_items_wait_on_a_task_s_checklist__then_the_task_is_listed_unless_the_question_that_proposes_them_is(tmp_path, git_environ):
    features = [{**task(task_id, "Invoices", "in_progress"), "proposed_acceptance": [{"item": "AC-BIL-1: a number", "question": proposed_by}]}
                for task_id, proposed_by in (("BIL-901", QUESTION), (PROPOSED_TASK, TEAM_QUESTION))]
    project = memory_with(tmp_path, git_environ, ("modules/billing/roadmap.json", json.dumps({"module": "billing", "features": features})))

    assert rows_of(waiting_in(api_client(project))) == BY_STATE | {(PROPOSED_TASK, "proposed-item", None)}


DAMAGED = "E-9700"
UNKNOWN_STATE = {"status": "opne", "recorded_at": "2026-12-20T10:00:00Z"}
PROPOSING = ("modules/billing/roadmap.json", json.dumps({"module": "billing", "features": [
    {**task(PROPOSED_TASK, "Invoices", "in_progress"), "proposed_acceptance": [{"item": "AC-BIL-1: a number", "question": TEAM_QUESTION}]},
    task("BIL-901", "In progress", "in_progress")]}))
NO_REPLY_BINDS = {(record_id, reason, None) for record_id, reason, _ in BY_STATE}  # a damaged escalation may be any open question's


@pytest.mark.parametrize(("files", "expected"), [
    pytest.param([(f"escalations/{DAMAGED}.md", f"---\nid: {DAMAGED}\nstatus: open\n# Which day?\n"), PROPOSING],
                 NO_REPLY_BINDS | {(DAMAGED, "unreadable", None), (TEAM_QUESTION, "unreadable", None), (PROPOSED_TASK, "proposed-item", None)},
                 id="a task's item, and the question that proposes it"),
    pytest.param([record_file("escalations", DAMAGED, "Which day?", {**UNKNOWN_STATE, "question": TEAM_QUESTION})],
                 BY_STATE | {(DAMAGED, "unreadable", None), (TEAM_QUESTION, "owner-question", TEAM_QUESTION)}, id="a question, and its escalation"),
    pytest.param([record_file("escalations", DAMAGED, "Which day?", {**UNKNOWN_STATE, "question": QUESTION})],
                 BY_STATE | {(DAMAGED, "unreadable", None)}, id="an escalation, though its question waits by itself"),
])
def test_waiting__when_what_a_record_follows_from_cannot_be_read__then_each_of_the_two_is_listed(tmp_path, git_environ, files, expected):
    assert rows_of(waiting_in(api_client(memory_with(tmp_path, git_environ, *files)))) == expected


def test_waiting__when_something_cannot_be_read__then_it_is_told_with_its_reason_after_what_waits_and_offers_no_reply(tmp_path, git_environ):
    project = memory_with(tmp_path, git_environ, (f"inbox/helm/{BROKEN}.md", f"---\nid: {BROKEN}\nstatus: open\n# Which day?\n"),  # its header never ends
                          (SHIPPING_ROADMAP, "{ half written"), (f"conversations/{PENDING_TASK}/thread.jsonl", "half a line\n"))

    reply = waiting_in(api_client(project))

    problems = {item["record"]["id"]: item["turn"]["problem"] for item in reply["items"] if item["turn"]["problem"]}
    assert rows_of(reply) == BY_STATE | {(BROKEN, "unreadable", None), (PENDING_TASK, "unreadable", None)}
    assert {item["record"]["id"] for item in reply["items"][-3:]} == {MISTYPED, BROKEN, PENDING_TASK}
    assert (set(problems), "D-T-9999" in problems[HELD]) == ({HELD, MISTYPED, BROKEN, PENDING_TASK}, True)
    assert [(file["name"], SHIPPING_ROADMAP in file["problem"]) for file in reply["unread"]] == [(SHIPPING_ROADMAP, True)]


def test_waiting__when_a_record_is_newer_than_the_snapshot__then_the_list_stands_without_it(tmp_path, git_environ):
    project = memory_with(tmp_path, git_environ)
    client = api_client(project, refresh_seconds=NEVER_DUE_SECONDS)  # the snapshot is read now, and not again
    path, text = question("Q-billing-9777", tags="[owner]")
    (project.memory_dir / path).write_text(text)

    reply = waiting_in(client)

    assert (rows_of(reply), reply["unread"]) == (BY_STATE, [])


def test_waiting__when_harness_refuses_the_list__then_the_reply_gives_harness_s_reason_with_no_path_outside_the_memory(tmp_path, git_environ):
    project = memory_with(tmp_path, git_environ)
    client = api_client(project, refresh_seconds=NEVER_DUE_SECONDS)
    escalations = project.memory_dir / "escalations"
    escalations.chmod(NO_ACCESS_MODE)
    try:
        reply = client.get("/api/waiting")
    finally:
        escalations.chmod(FOLDER_MODE)

    assert (reply.status_code, reply.json().get("detail", "").partition(" (")[0]) == (503, "the folder escalations cannot be read")
    assert str(tmp_path) not in reply.text
