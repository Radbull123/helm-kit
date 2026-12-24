"""Whose turn a record is, the owner's or an agent's, worked out from what the records say of themselves and the last words of
their threads; and the lines that the CLI adds so that this can be told.

`whose_turns` is entered in process, as the control plane enters it, over a real git memory written out here by hand. The lines
are added by the real commands.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from functools import partial
from pathlib import Path
from typing import NamedTuple

import pytest

from harness_control_plane.memory.graph import load_index
from harness_control_plane.services.waiting import waiting_records
from harness_control_plane.settings import IdVocabulary
from harness_core.harness import Memory, waiting_turns, whose_turns
from kit.tests.conversation_runs import (
    DECISION_TEXT,
    ESCALATION_ID,
    QUESTION_ID,
    QUESTION_TEXT,
    TITLE,
    conversation_project,
    git_shim,
    head_sha,
    memory_of,
    run_owner_comment,
    thread_entries,
    thread_path,
    thread_project,
)
from kit.tests.helm_kit_runs import EXECUTABLE_MODE, git_lines, make_repo
from kit.tests.roadmap_runs import MODULE, OWNER, feature, memory_commit_count, ran, roadmap, roadmap_text

ASKED_AT = "2026-12-10T09:00:00Z"
BEFORE = "2026-12-14T11:59:59Z"  # one second before MOMENT
MOMENT = "2026-12-14T12:00:00Z"
EARLIER_MOMENT = "2026-12-12T12:00:00Z"
LATER = "2026-12-15T12:00:00Z"
NO_IDS = re.compile(r"(?!)")  # the pane's patterns of ids in prose, which the rule under test never uses
CLOSED = 0o000
OWNERS = ("owner", "Anna")
SESSIONS = ("session", "helm")


def record(record_id: str, status: str = "", recorded_at: str = ASKED_AT, **fields: object) -> str:
    """A record's file with only what the turn and the pane read of it."""
    kept = {"id": record_id, "recorded_at": recorded_at, **({"status": status} if status else {}), "modules": [MODULE], **fields}
    lines = [f"{name}: {json.dumps(value) if isinstance(value, list) else value}" for name, value in kept.items()]
    return "\n".join(["---", *lines, "---", f"# {record_id} · {TITLE}", ""])


def question(number: int, status: str = "open", team: str = MODULE, claimed: bool = False, **fields: object) -> dict[str, str]:
    question_id = f"Q-{team}-{number:04d}"
    folder = "inbox/helm/archive" if status == "answered" else "inbox/helm/processing" if claimed else "inbox/helm"
    return {f"{folder}/{question_id}.md": record(question_id, status, **{"from": team, "module": team, **fields})}


def escalation(number: int, question_id: str, status: str = "open", **fields: object) -> dict[str, str]:
    return {f"escalations/E-{number:04d}.md": record(f"E-{number:04d}", status, question=question_id, **fields)}


def decision(decision_id: str, status: str, **fields: object) -> dict[str, str]:
    return {f"decisions/{decision_id}.md": record(decision_id, status, **fields)}


def features(*held: dict) -> dict[str, str]:
    return {f"modules/{MODULE}/roadmap.json": roadmap_text(roadmap(list(held)))}


def answer_note(question_id: str, answered_at: str) -> dict[str, str]:
    return {f"outbox/{MODULE}/{question_id}.answered.md": f"---\nquestion: {question_id}\nanswered_at: {answered_at}\n---\nYes.\n"}


def said(number: int, author: tuple[str, str], entry_kind: str, at: str = LATER, text: str = "Words.") -> str:
    """One line of a thread, its id the number."""
    kind, label = author
    return json.dumps({"id": f"{number:032x}", "at": at, "author": {"kind": kind, "label": label}, "entry_kind": entry_kind, "text": text}) + "\n"


def moved(number: int, move: str, at: str) -> str:
    return said(number, SESSIONS, "status", at, move)


def thread(record_id: str, *lines: str) -> dict[str, str]:
    return {thread_path(record_id): "".join(lines)}


def memory_with(tmp_path: Path, environ: Mapping[str, str], *files: Mapping[str, str]) -> Memory:
    held = {f"modules/{MODULE}/roadmap.json": roadmap_text(roadmap([])), **{path: text for part in files for path, text in part.items()}}
    return Memory(make_repo(tmp_path / "memory", environ, held))


class Row(NamedTuple):
    """A record, whose turn it is, and the record and state that say so."""

    record_id: str
    whose: str
    because: str


STATE_ROWS = {
    "an open question put to the owner by an escalation": Row("Q-billing-0001", "owner", "E-0001 open"),
    "the open escalation itself": Row("E-0001", "owner", "E-0001 open"),
    "an open escalation whose question is already answered": Row("E-0002", "owner", "E-0002 open"),
    "the answered question of that escalation": Row("Q-billing-0002", "nobody", "Q-billing-0002 answered"),
    "a question holding a default until the owner's ok": Row("Q-billing-0003", "owner", "D-CTO-0001 pending-review"),
    "the decision that default rests on": Row("D-CTO-0001", "owner", "D-CTO-0001 pending-review"),
    "a question holding a lead's answer": Row("Q-billing-0004", "owner", "D-CTO-0002 active"),
    "a question tagged owner": Row("Q-billing-0005", "owner", "Q-billing-0005 open"),
    "a question tagged owner that Helm has claimed": Row("Q-billing-0012", "owner", "Q-billing-0012 open"),
    "a question tagged owner-only": Row("Q-billing-0006", "owner", "Q-billing-0006 open"),
    "a question tagged taste": Row("Q-billing-0007", "owner", "Q-billing-0007 partial"),
    "a question that asks for an authorization": Row("Q-billing-0008", "owner", "Q-billing-0008 open"),
    "Helm's own question": Row("Q-helm-0001", "owner", "Q-helm-0001 open"),
    "a decision that waits for review": Row("D-CTO-0003", "owner", "D-CTO-0003 pending-review"),
    "a feature with a proposed item": Row("BIL-006", "owner", "Q-billing-0009 open"),
    "a team's question to Helm": Row("Q-billing-0009", "agent", "Q-billing-0009 open"),
    "a team's question whose escalation is closed": Row("Q-billing-0013", "agent", "Q-billing-0013 open"),
    "a feature pending": Row("BIL-001", "agent", "BIL-001 pending"),
    "a feature in progress": Row("BIL-002", "agent", "BIL-002 in_progress"),
    "a feature blocked": Row("BIL-003", "agent", "BIL-003 blocked"),
    "an answered question": Row("Q-billing-0010", "nobody", "Q-billing-0010 answered"),
    "a closed escalation": Row("E-0003", "nobody", "E-0003 closed"),
    "a decision in force": Row("D-T-0001", "nobody", "D-T-0001 active"),
    "a decision replaced": Row("D-T-0002", "nobody", "D-T-0002 superseded"),
    "a decision revoked": Row("D-T-0003", "nobody", "D-T-0003 revoked"),
    "a feature done": Row("BIL-004", "nobody", "BIL-004 done"),
    "a feature retired": Row("BIL-005", "nobody", "BIL-005 retired"),
    "an evidence record": Row("EV-billing-0001", "nobody", "EV-billing-0001 None"),
    "an action": Row("A-billing-0001", "nobody", "A-billing-0001 None"),
}
STATE_FILES = [
    question(1), escalation(1, "Q-billing-0001"),
    question(2, "answered"), escalation(2, "Q-billing-0002"),
    question(3, lead_answer="D-CTO-0001", held_until="owner-ok"), decision("D-CTO-0001", "pending-review", question="Q-billing-0003"),
    question(4, lead_answer="D-CTO-0002"), decision("D-CTO-0002", "active", question="Q-billing-0004"),
    question(5, tags=["owner"]), question(6, tags=["owner-only"]), question(7, "partial", tags=["taste"]), question(8, kind="authorization"),
    question(1, team="helm"), question(9), decision("D-CTO-0003", "pending-review"),
    question(12, claimed=True, tags=["owner"]), question(13), escalation(4, "Q-billing-0013", "closed", decision="D-T-0001"),
    question(10, "answered"), escalation(3, "Q-billing-0010", "closed", decision="D-T-0001"),
    decision("D-T-0001", "active"), decision("D-T-0002", "superseded", superseded_by=["D-T-0001"]), decision("D-T-0003", "revoked", superseded_by=["D-T-0001"]),
    features(
        feature("BIL-001"), feature("BIL-002", status="in_progress"), feature("BIL-003", status="blocked"), feature("BIL-004", status="done"),
        feature("BIL-005", status="retired"), feature("BIL-006", proposed_acceptance=[{"item": "AC-BIL-1: It is sent.", "question": "Q-billing-0009"}]),
    ),
    {f"modules/{MODULE}/evidence/EV-billing-0001.md": record("EV-billing-0001"), f"modules/{MODULE}/actions/A-billing-0001.md": record("A-billing-0001", "requested")},
]


def test_whose_turns__when_nobody_has_spoken__then_the_state_decides(tmp_path, git_environ):
    memory = memory_with(tmp_path, git_environ, *STATE_FILES)

    turns = whose_turns(memory, [row.record_id for row in STATE_ROWS.values()])

    assert {case: Row(row.record_id, turns[row.record_id].whose, f"{turns[row.record_id].record} {turns[row.record_id].state}") for case, row in STATE_ROWS.items()} == STATE_ROWS
    # The pane's walk says which text an owner's reply binds to, so the two must name the same records. A proposed item is not in its walk.
    owners_here = {row.record_id for row in STATE_ROWS.values() if row.whose == "owner"} - {"BIL-006"}
    walked = waiting_records(load_index(memory.root, IdVocabulary(record_id=NO_IDS, pr_reference=NO_IDS)))
    owners_there = {waiting.bound.id for waiting in walked} | {waiting.record.id for waiting in walked if waiting.record.status in ("open", "partial")}
    assert owners_here == owners_there


def test_waiting_turns__when_no_id_is_given__then_it_names_what_asking_for_every_id_names(tmp_path, git_environ):
    asking = [thread(record_id, said(1, SESSIONS, "question")) for record_id in ("EV-billing-0001", "A-billing-0001")]  # it may stand on any record
    unopened = {f"modules/{MODULE}/actions/A-billing-0002.md": BROKEN_FILE, f"modules/{MODULE}/evidence/EV-billing-0002.md": BROKEN_FILE}  # they have no thread
    memory = memory_with(tmp_path, git_environ, *STATE_FILES, *asking, unopened, {"modules/ops/roadmap.json": "{"})
    every_id = [*(row.record_id for row in STATE_ROWS.values()), "modules/ops/roadmap.json"]
    for record_id in ("EV-billing-0001", "A-billing-0001"):
        (memory.root / thread_path(record_id)).unlink()  # `HEAD` alone says which of them have a thread, as it alone gives the lines

    waiting = waiting_turns(memory)

    assert waiting == {record_id: turn for record_id, turn in whose_turns(memory, every_id).items() if turn.whose == "owner" or turn.problem}
    assert waiting.keys() == {row.record_id for row in STATE_ROWS.values() if row.whose == "owner"} | {"EV-billing-0001", "A-billing-0001", "modules/ops/roadmap.json"}


PASSING_LINES = {
    "the owner comments on a question that waits for them": ("Q-billing-0005", [said(1, OWNERS, "comment")], "agent", 1),
    "the owner comments on a decision in force": ("D-T-0001", [said(1, OWNERS, "comment")], "agent", 1),
    "an agent asks on a feature": ("BIL-001", [said(1, SESSIONS, "question")], "owner", 1),
    "an agent replies on a question that was the owner's by its state": ("Q-billing-0006", [said(1, OWNERS, "comment"), said(2, SESSIONS, "reply")], "owner", 2),
    "an agent replies on a question that an agent's question put to the owner":
        ("Q-billing-0009", [said(1, SESSIONS, "question"), said(2, OWNERS, "comment"), said(3, SESSIONS, "reply")], "owner", 3),
    "a session's comment from before there were kinds replies too": ("Q-billing-0007", [said(1, OWNERS, "comment"), said(2, SESSIONS, "comment")], "owner", 2),
    "an agent replies on a team's question": ("Q-billing-0011", [said(1, OWNERS, "comment"), said(2, SESSIONS, "reply")], "agent", None),
    "an agent replies on a decision in force": ("D-T-0004", [said(1, OWNERS, "comment"), said(2, SESSIONS, "reply")], "nobody", None),
    "an agent replies on a feature it asked about": ("BIL-002", [said(1, SESSIONS, "question"), said(2, OWNERS, "comment"), said(3, SESSIONS, "reply")], "agent", None),
    "a step, a result, an error and an unknown kind follow a question":
        ("BIL-003", [said(1, SESSIONS, "question"), *(said(number, SESSIONS, kind) for number, kind in enumerate(("step", "result", "error", "poll"), start=2))], "owner", 1),
}


def test_whose_turns__when_words_follow__then_the_last_that_passes_the_turn_decides(tmp_path, git_environ):
    threads = [thread(record_id, *lines) for record_id, lines, _, _ in PASSING_LINES.values()]
    memory = memory_with(tmp_path, git_environ, *STATE_FILES, question(11), decision("D-T-0004", "active"), *threads)

    turns = whose_turns(memory, [record_id for record_id, _, _, _ in PASSING_LINES.values()])

    assert {case: (turns[record_id].whose, turns[record_id].entry) for case, (record_id, _, _, _) in PASSING_LINES.items()} == {
        case: (whose, entry and f"{entry:032x}") for case, (_, _, whose, entry) in PASSING_LINES.items()
    }


class Wait(NamedTuple):
    """A record whose wait or close began at MOMENT, whose turn that makes it, and the lines its thread already held."""

    record_id: str
    whose: str
    files: list[dict[str, str]]
    lines: tuple[str, ...] = ()


REOPENED_TWICE = (moved(1, "answered → open", EARLIER_MOMENT), moved(2, "answered → open", MOMENT))


@pytest.mark.parametrize("wait", [
    pytest.param(Wait("Q-billing-0001", "owner", [question(1), escalation(1, "Q-billing-0001", recorded_at=MOMENT)]), id="an escalation, from its own record"),
    pytest.param(Wait("Q-billing-0001", "owner", [question(1, lead_answer="D-CTO-0001"), decision("D-CTO-0001", "pending-review", recorded_at=MOMENT)]), id="a held answer, from its decision"),
    pytest.param(Wait("Q-billing-0001", "owner", [question(1, tags=["owner"]), answer_note("Q-billing-0001", ASKED_AT)], REOPENED_TWICE), id="a question reopened a second time, from its status line"),
    pytest.param(Wait("Q-billing-0001", "owner", [question(1, tags=["owner"]), answer_note("Q-billing-0001", MOMENT)]), id="a question reopened before this release, from its answer note"),
    pytest.param(Wait("Q-billing-0001", "nobody", [question(1, "answered", recorded_at=MOMENT)]), id="an answered question, from its record"),
    pytest.param(Wait("E-0001", "nobody", [question(1, "answered"), escalation(1, "Q-billing-0001", "closed", decision="D-T-0001"), decision("D-T-0001", "active", recorded_at=MOMENT)]), id="a closed escalation, from its decision"),
    pytest.param(Wait("D-CTO-0001", "owner", [decision("D-CTO-0001", "pending-review", recorded_at=MOMENT)]), id="a decision that waits, from its record"),
    pytest.param(Wait("D-T-0001", "nobody", [decision("D-T-0001", "superseded", superseded_by=["D-T-0002"]), decision("D-T-0002", "active", recorded_at=MOMENT)]), id="a replaced decision, from the one that replaced it"),
    pytest.param(Wait("D-CTO-0001", "nobody", [decision("D-CTO-0001", "active")], (moved(1, "pending-review → active", MOMENT),)), id="a confirmed decision, from its status line"),
    pytest.param(Wait("BIL-001", "owner", [question(1), question(2, recorded_at=MOMENT), features(feature("BIL-001", proposed_acceptance=[
        {"item": "AC-BIL-1: It is sent.", "question": "Q-billing-0002"}, {"item": "AC-BIL-2: It is paid.", "question": "Q-billing-0001"}]))]), id="a feature with proposed items, from the newest question"),
    pytest.param(Wait("BIL-001", "nobody", [features(feature("BIL-001", status="done"))], (moved(1, "in_progress → done", MOMENT),)), id="a finished feature, from its status line"),
])
def test_whose_turns__when_a_comment_is_older_than_the_wait_or_the_close__then_it_passes_nothing(tmp_path, git_environ, wait):
    whose_at = {}
    for name, at in (("the second before", BEFORE), ("the same second", MOMENT)):
        lines = sorted([*wait.lines, said(9, OWNERS, "comment", at)], key=lambda line: json.loads(line)["at"])
        memory = memory_with(tmp_path / name, git_environ, *wait.files, thread(wait.record_id, *lines))
        whose_at[name] = whose_turns(memory, [wait.record_id])[wait.record_id].whose

    assert whose_at == {"the second before": wait.whose, "the same second": "agent"}


BROKEN_FILE = "---\nid: broken\nno closing line\n"
OWNER_COMMENTED = said(1, OWNERS, "comment")


def test_whose_turns__when_one_record_cannot_be_read__then_it_names_the_problem_and_the_others_stand(tmp_path, git_environ):
    memory = memory_with(
        tmp_path, git_environ,
        question(1, tags=["owner"]), thread("Q-billing-0001", OWNER_COMMENTED, "<<<<<<< HEAD\n"),
        question(2, tags=["owner"]), question(3, lead_answer="D-CTO-0001"), thread("Q-billing-0003", OWNER_COMMENTED), {"decisions/D-CTO-0001.md": BROKEN_FILE},
        question(4, lead_answer="D-CTO-0099"), {"inbox/helm/Q-billing-0005.md": BROKEN_FILE}, decision("D-T-0001", "paused"),
        question(6, tags=["owner"]), thread("Q-billing-0006", OWNER_COMMENTED), {"modules/ops/roadmap.json": "{"},
        {"inbox/helm/Q-billing-0007.md": record("Q-billing-0070", "open", tags=["owner"])}, {f"modules/{MODULE}/evidence/EV-billing-0001.md": record("EV-billing-0001")}, thread("EV-billing-0001", OWNER_COMMENTED),
        {f"modules/{MODULE}/actions/A-billing-0001.md": BROKEN_FILE}, thread("A-billing-0001", OWNER_COMMENTED),
        {"modules/notes/roadmap.json": '{"features": ["NOT-001"]}', "modules/sales/roadmap.json": '{"features": [{"id": "SAL-001", "proposed_acceptance": "AC-SAL-1"}]}'},
        question(8, tags=["owner"]), {f"outbox/{MODULE}/Q-billing-0008.answered.md": BROKEN_FILE},
        question(9), thread("Q-billing-0009", said(1, SESSIONS, "question", text="Its object is taken away below.")),
        escalation(2, "Q-billing-0099", "closed", decision="D-T-0098"), thread("E-0002", said(1, SESSIONS, "question"), said(2, SESSIONS, "reply")),  # a reply beside a problem passes nothing
    )
    not_text = memory.root / thread_path("Q-billing-0002")
    not_text.parent.mkdir(parents=True)
    not_text.write_bytes(OWNER_COMMENTED.encode() + b"\xff\r\n")
    git_lines(memory.root, git_environ, "add", "--all")
    lost = git_lines(memory.root, git_environ, "rev-parse", f"HEAD:{thread_path('Q-billing-0009')}")[0]
    # A file name of any bytes, written into git's index alone, since a disk may refuse it.
    git_lines(memory.root, git_environ, "update-index", "--add", "--cacheinfo", f"100644,{lost},conversations/Q-billing-0006/\udcff.md")
    git_lines(memory.root, git_environ, "commit", "--quiet", "-m", "bad bytes")
    (memory.root / ".git" / "objects" / lost[:2] / lost[2:]).unlink()
    (memory.root / f"modules/{MODULE}/evidence/EV-billing-0001.md").chmod(CLOSED)
    expected = {
        "Q-billing-0001": ("owner", thread_path("Q-billing-0001")),
        "Q-billing-0002": ("owner", thread_path("Q-billing-0002")),
        "Q-billing-0003": ("owner", "D-CTO-0001"),
        "Q-billing-0004": ("owner", "D-CTO-0099"),
        "Q-billing-0005": ("nobody", "Q-billing-0005.md"),
        "D-CTO-0001": ("nobody", "D-CTO-0001.md"),
        "D-T-0001": ("nobody", "paused"),
        "Q-billing-0007": ("nobody", "Q-billing-0070"),
        "EV-billing-0001": ("nobody", "EV-billing-0001.md"),
        "A-billing-0001": ("nobody", "A-billing-0001.md"),
        "modules/ops/roadmap.json": ("nobody", "modules/ops/roadmap.json is not valid JSON"),
        "modules/notes/roadmap.json": ("nobody", "modules/notes/roadmap.json cannot be read"),
        "modules/sales/roadmap.json": ("nobody", "modules/sales/roadmap.json cannot be read"),
        "Q-billing-0008": ("owner", "Q-billing-0008.answered.md"),
        "Q-billing-0009": ("agent", thread_path("Q-billing-0009")),
        "E-0002": ("owner", "D-T-0098"),
        "OPS-001":("nobody", "modules/ops/roadmap.json"),
        "Q-billing-0099": ("nobody", "Q-billing-0099"),
        "../../STANDARD": ("nobody", "../../STANDARD"),
        "Q-billing-0006": ("agent", ""),
    }

    turns, not_held = whose_turns(memory, expected), {"OPS-001", "Q-billing-0099", "../../STANDARD"}

    assert waiting_turns(memory) == {record_id: turn for record_id, turn in turns.items() if turn.problem and record_id not in not_held}
    assert {record_id: turn.whose for record_id, turn in turns.items()} == {record_id: whose for record_id, (whose, _) in expected.items()}
    assert turns.pop("Q-billing-0006").problem is None
    assert [turn.problem for record_id, turn in turns.items() if expected[record_id][1] not in (turn.problem or "")] == []
    assert [turn.problem for turn in turns.values() if str(memory.root) in turn.problem] == []  # the pane shows them, so no path outside the memory


def test_whose_turns__when_an_escalation_cannot_be_read__then_every_open_question_says_so_and_none_leaves_the_owner(tmp_path, git_environ):
    memory = memory_with(
        tmp_path, git_environ, {"escalations/E-0001.md": BROKEN_FILE}, question(1, tags=["owner"]), thread("Q-billing-0001", OWNER_COMMENTED), question(2),
        thread("Q-billing-0002", OWNER_COMMENTED), question(3), thread("Q-billing-0003", said(1, SESSIONS, "question"), said(2, OWNERS, "comment")), question(4, "answered"),
    )

    turns = whose_turns(memory, ["Q-billing-0001", "Q-billing-0002", "Q-billing-0003", "E-0001", "Q-billing-0004"])

    assert {record_id: (turn.whose, "E-0001" in (turn.problem or "")) for record_id, turn in turns.items()} == {
        "Q-billing-0001": ("owner", True), "Q-billing-0002": ("agent", True), "Q-billing-0003": ("owner", True), "E-0001": ("nobody", True), "Q-billing-0004": ("nobody", False),
    }
    assert turns["Q-billing-0002"].entry is None  # the owner's comment passed nothing: it is the agent's by its state


@pytest.mark.parametrize("commented", [
    pytest.param((QUESTION_ID, "Q-billing-0003"), id="on the questions"),
    pytest.param((ESCALATION_ID, "D-CTO-0001"), id="on what puts them to the owner"),
])
def test_whose_turns__when_the_owner_comments_on_a_question_or_on_what_puts_it_to_them__then_both_pass_to_the_agent(tmp_path, git_environ, commented):
    held = {**question(3, lead_answer="D-CTO-0001", held_until="owner-ok"), **decision("D-CTO-0001", "pending-review", question="Q-billing-0003")}
    asked_earlier = thread(ESCALATION_ID, said(1, SESSIONS, "question", "2026-12-10T10:00:00Z"))  # under the escalation, before the comment
    project = thread_project(tmp_path, git_environ, {**held, **asked_earlier})
    memory, asked = Memory(memory_of(project)), [QUESTION_ID, ESCALATION_ID, "Q-billing-0003", "D-CTO-0001"]
    before = [turn.whose for turn in whose_turns(memory, asked).values()]

    for record_id in commented:
        assert run_owner_comment(project, git_environ, record_id, "Which year do the reports use?").status == "written"

    assert (before, [turn.whose for turn in whose_turns(memory, asked).values()]) == (["owner"] * 4, ["agent"] * 4)


def put_git_first(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, environ: Mapping[str, str], fails: str) -> None:
    """The git this process finds refuses one of its commands and passes every other on."""
    shim = git_shim(tmp_path / "shim", environ, f'[ "$3" = "{fails}" ] && echo "fatal: the stand-in git refuses {fails}" >&2 && exit 128')
    monkeypatch.setenv("PATH", f"{shim}:{environ['PATH']}")


def test_whose_turns__when_git_log_fails__then_the_list_still_answers(tmp_path, git_environ, monkeypatch):
    memory = memory_with(tmp_path, git_environ, *STATE_FILES, thread("BIL-001", said(1, SESSIONS, "question")))
    put_git_first(monkeypatch, tmp_path, git_environ, "log")

    assert whose_turns(memory, ["BIL-001"])["BIL-001"].whose == "owner"


# What the owner reads in the control plane, whole: no path outside the memory, and nothing of git's own words.
UNREADABLE_FOLDER = "the folder {} cannot be read (Permission denied), so nobody can say what waits in it; make it readable by the user the harness runs as"


@pytest.mark.parametrize(("closed", "named"), [
    pytest.param(None, "git could not read the records' histories; try again in a minute, and run harness doctor if it stays", id="git"),
    pytest.param("escalations", UNREADABLE_FOLDER.format("escalations"), id="the escalations' folder"),
    pytest.param(f"modules/{MODULE}", UNREADABLE_FOLDER.format(f"modules/{MODULE}"), id="a module's folder"),
])
def test_whose_turns__when_what_every_turn_rests_on_cannot_be_read__then_the_list_is_refused_naming_it(tmp_path, git_environ, monkeypatch, closed, named):
    memory = memory_with(tmp_path, git_environ, *STATE_FILES)
    folder = memory.root / (closed or "")
    if closed:
        folder.chmod(CLOSED)
    else:
        put_git_first(monkeypatch, tmp_path, git_environ, "ls-tree")

    try:
        for answer in (partial(whose_turns, memory, ["Q-billing-0009", "BIL-001"]), partial(waiting_turns, memory)):
            with pytest.raises(SystemExit) as refused:
                answer()
            assert str(refused.value) == f"refused: {named}"
    finally:
        folder.chmod(EXECUTABLE_MODE)


ANSWERED_QUESTION = f"Q-{MODULE}-0002"
HELMS_DECISION = "D-CTO-0001"
CHANGING_MEMORY = {
    f"inbox/helm/archive/{ANSWERED_QUESTION}.md": QUESTION_TEXT.replace(QUESTION_ID, ANSWERED_QUESTION).replace("status: open", "tags: []\nstatus: answered"),
    f"outbox/{MODULE}/{ANSWERED_QUESTION}.answered.md": (
        f"---\nrecorded_at: {ASKED_AT}\nrecorded_by: claude-code\nprovenance: observed\nlegacy_ids: []\nquestion: {ANSWERED_QUESTION}\ndecision: {HELMS_DECISION}\n"
        f'status: answered\nanswered_by: "inferred: owner-precedent (D-T-0001)"\nanswered_at: {ASKED_AT}\n---\nCount from the first invoice.\n'
    ),
    f"decisions/{HELMS_DECISION}.md": DECISION_TEXT.replace("D-T-0001", HELMS_DECISION).replace(f"decided_by: {OWNER}", "decided_by: helm").replace("status: active", "status: pending-review"),
    **features(feature("BIL-001")),
}


@pytest.mark.parametrize(("setup", "write", "record_id", "move"), [
    pytest.param([["digest", "build"]], ["verdict", HELMS_DECISION, "ok", "--source", "Helm chat"], HELMS_DECISION, "pending-review → active", id="the owner confirms a decision"),
    pytest.param([], ["ask", MODULE, ANSWERED_QUESTION, "--question", TITLE, "--reopen", "--why", "The first year changed."], ANSWERED_QUESTION, "answered → open", id="a lead reopens a question"),
    pytest.param([], ["decide", MODULE, "--supersedes", HELMS_DECISION, "--statement", "Count from the ledger's year.", "--decided-by", OWNER, "--category", "product",
                      "--bottom-line", "The ledger's year counts."], ANSWERED_QUESTION, "answered → open", id="the owner's veto reopens a question"),
])
def test_status_line__when_a_write_changes_a_state_its_record_does_not_date__then_the_same_commit_adds_it(tmp_path, git_environ, setup, write, record_id, move):
    project = conversation_project(tmp_path, git_environ, CHANGING_MEMORY)
    for command in setup:
        ran(project, git_environ, *command)
    commits_before, head_before = memory_commit_count(project, git_environ), head_sha(project, git_environ)

    ran(project, git_environ, *write)

    assert memory_commit_count(project, git_environ) == commits_before + 1
    assert thread_path(record_id) in git_lines(memory_of(project), git_environ, "diff", "--name-only", head_before, "HEAD")
    assert [(line["entry_kind"], line["text"], line["author"]["kind"]) for line in thread_entries(project, record_id)] == [("status", move, "session")]
