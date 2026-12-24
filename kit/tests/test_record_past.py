"""What stands under a record from before its thread file held it: the answers, notes, verdicts and changes of state that git and the
other records tell, in one order of time with the lines of the thread.

The history is made by the real commands wherever a command of today makes it. The forms that only an older command line or a person
wrote are committed here by hand. Each stream is read by the real `harness thread show` in its own process.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

import pytest

from kit.tests.conversation_runs import (
    ACTION_ID,
    ANSWERED_ID,
    DECISION_ID,
    DECISION_TEXT,
    ESCALATION_ID,
    ESCALATION_TEXT,
    EVIDENCE_ID,
    FEATURE_ID,
    FIRST_STAMP,
    QUESTION_ID,
    QUESTION_TEXT,
    RECORD_FILES,
    TITLE,
    clicked,
    committed_at,
    conversations_of,
    head_sha,
    memory_of,
    quoted_folder_project,
    record_tag,
    run_owner_answer,
    run_owner_status,
    thread_line,
    thread_path,
    thread_project,
)
from kit.tests.helm_kit_runs import git_lines
from kit.tests.roadmap_runs import MODULE, OWNER, decided, decision_file, feature, ran, roadmap, roadmap_text, run_harness

LONG_AGO = "2026-09-01T08:00:00Z"
OPTIONS = {"A": "Count from the first invoice.", "B": "Count from the year the ledger opened."}
ESCALATED_OPTIONS = {"A": "Count from last year.", "B": "Do not count.", "C": "Ask the auditor."}
ANSWERED_AT = "2026-12-12T08:00:00Z"  # after the fixtures' escalation was written
# what the question's escalation holds when the history is read, after an answer that D-T-0002 gave
CLOSED_BY_THE_ANSWER = "status: closed\ndecision: D-T-0002"
CLOSED_EARLIER = "status: closed\ndecision: D-T-0001"
WRITTEN_LATER = "the escalation is written after the answer"
DAMAGED_NOTE = "the note of the escalation is damaged"
ROADMAP_FILE = f"modules/{MODULE}/roadmap.json"
QUESTION_FILE = RECORD_FILES[QUESTION_ID]
ARCHIVED_FILE = f"inbox/helm/archive/{QUESTION_ID}.md"
NOTE_FILE = f"outbox/{MODULE}/{QUESTION_ID}.answered.md"
BY_HAND = "a commit by hand"
POLL_SECONDS = 0.02
MUCH_LATER = "2099-01-01T00:00:00Z"


def stream(project: Path, environ: Mapping[str, str], record_id: str) -> list[dict]:
    shown = run_harness(project, environ, ["thread", "show", record_id, "--json"])
    assert shown.exit_code == 0, shown
    return json.loads(shown.stdout)["entries"]


def told(entries: list[dict]) -> list[tuple[str, str, str]]:
    """What each entry is, says, and by whom."""
    return [(entry["entry_kind"], entry["text"], entry["author"]["label"]) for entry in entries]


def committed(project: Path, environ: Mapping[str, str], message: str, files: Mapping[str, str | bytes | None]) -> str:
    """A commit no command of today makes, and its sha; a file given as None is taken away."""
    memory = memory_of(project)
    for path, text in files.items():
        file = memory / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.unlink(missing_ok=True) if text is None else file.write_bytes(text.encode() if isinstance(text, str) else text)
    git_lines(memory, environ, "add", "--all")
    git_lines(memory, environ, "commit", "--quiet", "-m", message)
    return head_sha(project, environ)


def with_options(text: str, heading: str, before: str, options: Mapping[str, str]) -> str:
    listed = "\n".join(f"- {letter}. {words}" for letter, words in options.items())
    return text.replace(f"## {before}", f"## {heading}\n{listed}\n\n## {before}")


def asked(project: Path, environ: Mapping[str, str]) -> str:
    return ran(project, environ, "ask", MODULE, "--question", "Which year starts the count?", "--priority", "P1", "--category", "product", "--would-do", "B, the ledger's year.",
               "--bottom-line", "The count needs a year.", *(f"--option={letter}. {words}" for letter, words in OPTIONS.items()))


def next_second(moment: str) -> None:
    """Goes on when the clock has left this second, so what is written now cannot stand beside what was written then."""
    while datetime.now(UTC).isoformat() < f"{moment.removesuffix('Z')}~":
        time.sleep(POLL_SECONDS)


def test_thread_show__when_a_question_was_asked_noted_answered_reopened_and_answered__then_each_stands_once_in_order(tmp_path, git_environ):
    project = thread_project(tmp_path, git_environ)
    question_id = asked(project, git_environ)
    ran(project, git_environ, "claim", question_id)
    ran(project, git_environ, "answer", question_id, "--partial", "--answer", "I look at the ledger first.", "--answered-by", OWNER)
    ran(project, git_environ, "claim", question_id)
    ran(project, git_environ, "answer", question_id, "--partial", "--answer", "I look at the ledger first.", "--answered-by", OWNER)  # the same words once more
    answered = run_owner_answer(project, git_environ, "answer", question_id, "--mode=answer", "--words=B", f"--rec-tag={record_tag(project, git_environ, question_id)}")
    assert answered.status == "written", answered
    ran(project, git_environ, "ask", MODULE, question_id, "--question", "Which year starts the count?", "--reopen", "--why", "The ledger is lost.")
    next_second(stream(project, git_environ, question_id)[-1]["at"])
    first_decision, second_words = answered.answer["records"][1]["id"], "A, but only for new customers."
    second_decision = decided(project, git_environ, second_words, flags=["--question", question_id, "--supersedes", first_decision])
    ran(project, git_environ, "claim", question_id)
    ran(project, git_environ, "answer", question_id, "--partial", "--answer", "I look at the ledger first.", "--answered-by", OWNER)  # as before the reopening
    ran(project, git_environ, "claim", question_id)
    ran(project, git_environ, "answer", question_id, "--answer", "yes", "--answered-by", OWNER, "--decision", second_decision)
    next_second(stream(project, git_environ, question_id)[-1]["at"])
    decided(project, git_environ, "Do not count at all.", flags=["--supersedes", second_decision])  # it answers nothing, and changes no word of what was answered

    entries = stream(project, git_environ, question_id)
    printed = ran(project, git_environ, "thread", "show", question_id).splitlines()

    by_session = "Anna · written by claude-code"
    assert told(entries) == [
        ("status", "open", "claude-code"),
        ("note", "I look at the ledger first.", by_session), ("status", "open → partial", "claude-code"), ("note", "I look at the ledger first.", by_session),
        ("answer", "B", "Anna"), ("status", "partial → answered", "Anna"),
        ("status", "answered → open", "claude-code"),
        ("note", "I look at the ledger first.", by_session), ("status", "open → partial", "claude-code"),
        ("answer", second_words, by_session), ("status", "partial → answered", "claude-code"),
    ]
    first, second = (entry for entry in entries if entry["entry_kind"] == "answer")
    assert (first["decision"], first["picked"], first["source"]) == (first_decision, {"letter": "B", "text": OPTIONS["B"]}, f"outbox/{MODULE}/{question_id}.answered.md")
    assert (second["decision"], second["picked"], second["source"]) == (second_decision, {"letter": "A", "text": OPTIONS["A"]}, f"decisions/{second_decision}.md")
    assert [(entry["before"], entry["after"]) for entry in entries if entry["entry_kind"] == "status"] == [
        (None, "open"), ("open", "partial"), ("partial", "answered"), ("answered", "open"), ("open", "partial"), ("partial", "answered"),
    ]
    assert f"{first['at']} · owner Anna · answer · picked B · {first_decision}" in printed


@pytest.mark.parametrize("is_answered", [pytest.param(True, id="and its question was answered"), pytest.param(False, id="and the answer has not landed yet")])
def test_thread_show__when_a_decision_closed_an_escalation__then_it_shows_the_owner_s_words(tmp_path, git_environ, is_answered):
    escalation = with_options(ESCALATION_TEXT, "Options", "Recommendation", ESCALATED_OPTIONS)
    project = thread_project(tmp_path, git_environ, {RECORD_FILES[ESCALATION_ID]: escalation, f"modules/{MODULE}/dossier.md": f"# {MODULE}\n"})
    decision_id = decided(project, git_environ, "C, and tell me what they say.", flags=["--question", QUESTION_ID])
    if is_answered:
        ran(project, git_environ, "answer", QUESTION_ID, "--answer", "C, ask them", "--answered-by", OWNER, "--decision", decision_id)

    entries = stream(project, git_environ, ESCALATION_ID)

    words = "C, ask them" if is_answered else "C, and tell me what they say."
    assert told(entries) == [("status", "open", BY_HAND), ("answer", words, "Anna · written by claude-code"), ("status", "open → closed", "claude-code")]
    assert (entries[1]["decision"], entries[1]["picked"]) == (decision_id, {"letter": "C", "text": ESCALATED_OPTIONS["C"]})


def statement(bound: str, after_tag: str) -> str:
    return f"{after_tag or 'My words'} → answers {bound} (rec:1a2b3c4d){after_tag and ': '}{after_tag}"


@pytest.mark.parametrize(("decision", "answer", "escalated", "picked"), [
    pytest.param(statement(QUESTION_ID, "A. The first invoice is the record."), "ok", None, ("A", OPTIONS["A"]), id="the approved text opens with it"),
    pytest.param(statement(QUESTION_ID, "A. The first invoice is the record."), "B", None, ("A", OPTIONS["A"]), id="the approved text stands before the answer"),
    pytest.param(statement(f"{ESCALATION_ID} / {QUESTION_ID}", "A. It is simpler."), "ok", None, ("A", ESCALATED_OPTIONS["A"]), id="the escalation the answer was bound to has other options"),
    pytest.param(f"ok → approves {ESCALATION_ID} recommendation (rec:1a2b3c4d): A. It is simpler.", "ok", CLOSED_BY_THE_ANSWER, ("A", ESCALATED_OPTIONS["A"]), id="an approved recommendation"),
    pytest.param("The owner agrees.", f"{ESCALATION_ID} B", CLOSED_BY_THE_ANSWER, ("B", ESCALATED_OPTIONS["B"]), id="a chat answer names the escalation of the question"),
    pytest.param("The owner agrees.", f"{QUESTION_ID} A", CLOSED_BY_THE_ANSWER, None, id="a chat answer names the question, whose escalation words the letter otherwise"),
    pytest.param("The owner agrees.", f"{QUESTION_ID} A", None, ("A", OPTIONS["A"]), id="a chat answer names a question that was not escalated"),
    pytest.param("The owner agrees.", "0001 B", CLOSED_BY_THE_ANSWER, ("B", ESCALATED_OPTIONS["B"]), id="a chat answer gives the number of an escalated question"),
    pytest.param("The owner agrees.", "0001 B", WRITTEN_LATER, ("B", OPTIONS["B"]), id="the question was escalated after this answer"),
    pytest.param("The owner agrees.", "0001 B", CLOSED_EARLIER, None, id="the escalation was closed by an earlier answer"),
    pytest.param("The owner agrees.", "0001 B", DAMAGED_NOTE, None, id="the note of the escalation cannot be read"),
    pytest.param("The owner agrees.", "0001 B", None, ("B", OPTIONS["B"]), id="a chat answer gives the question's number"),
    pytest.param("The owner agrees.", "A, but shorter", None, ("A", OPTIONS["A"]), id="the words change the option"),
    pytest.param("The owner agrees.", "C", None, None, id="a letter the question does not offer"),
    pytest.param("The owner agrees.", "0002 A, 0001 B", None, None, id="one message for two questions, the other one first"),
    pytest.param(statement(ANSWERED_ID, "A. The other question's choice."), "B", CLOSED_BY_THE_ANSWER, ("B", ESCALATED_OPTIONS["B"]), id="the decision was given for another question"),
    pytest.param("The owner agrees.", "A, B and C are all wrong", None, None, id="two letters"),
    pytest.param("The owner agrees.", "A year is enough.", None, None, id="a word that is one letter long"),
])
def test_thread_show__when_an_answer_chose_an_option__then_it_shows_the_letter_with_the_option_s_words(tmp_path, git_environ, decision, answer, escalated, picked):
    question = with_options(QUESTION_TEXT, "Options the team sees", "What the team would do", OPTIONS)
    note = f"---\nquestion: {QUESTION_ID}\ndecision: D-T-0002\nanswered_by: {OWNER}\nrecorded_by: claude-code\n---\n{answer}\n"
    escalation = with_options(ESCALATION_TEXT, "Options", "Recommendation", ESCALATED_OPTIONS)
    if escalated == WRITTEN_LATER:
        escalation = escalation.replace("recorded_at: 2026-12-10T09:30:00Z", f"recorded_at: {MUCH_LATER}")
    elif escalated not in (None, DAMAGED_NOTE):
        escalation = escalation.replace("status: open", escalated)
    escalation_note = NO_HEADER if escalated == DAMAGED_NOTE else f"---\nquestion: {QUESTION_ID}\nescalation: {ESCALATION_ID}\n---\n"
    project = thread_project(tmp_path, git_environ, {
        QUESTION_FILE: question, RECORD_FILES[ESCALATION_ID]: escalation, **({f"outbox/{MODULE}/{QUESTION_ID}.escalated.md": escalation_note} if escalated else {}),
        f"inbox/helm/archive/{ANSWERED_ID}.md": with_options(QUESTION_TEXT.replace(QUESTION_ID, ANSWERED_ID), "Options the team sees", "What the team would do", ESCALATED_OPTIONS),
        "decisions/D-T-0002.md": decision_file("D-T-0002", MODULE, "", "The count starts", decision),
    })
    committed(project, committed_at(git_environ, ANSWERED_AT), "answered", {QUESTION_FILE: None, ARCHIVED_FILE: question.replace("status: open", "status: answered"), NOTE_FILE: note})

    [entry] = [entry for entry in stream(project, git_environ, QUESTION_ID) if entry["entry_kind"] == "answer"]

    assert (entry["text"], entry["picked"]) == (answer, picked and {"letter": picked[0], "text": picked[1]})


def test_thread_show__when_the_options_changed_after_an_answer__then_its_pick_shows_them_as_they_stood(tmp_path, git_environ):
    question = with_options(QUESTION_TEXT, "Options the team sees", "What the team would do", OPTIONS)
    project = thread_project(tmp_path, git_environ, {QUESTION_FILE: question, "decisions/D-T-0002.md": decision_file("D-T-0002", MODULE, "", "The count starts", statement(QUESTION_ID, "A. It is simpler."))})
    committed(project, git_environ, "answered", {QUESTION_FILE: question.replace("status: open", "status: answered"), NOTE_FILE: NOTE.replace(DECISION_ID, "D-T-0002")})
    committed(project, git_environ, "open again", {QUESTION_FILE: question.replace(OPTIONS["A"], "Count from the last invoice.")})

    [answer] = [entry for entry in stream(project, git_environ, QUESTION_ID) if entry["entry_kind"] == "answer"]

    assert answer["picked"] == {"letter": "A", "text": OPTIONS["A"]}


@pytest.mark.parametrize("other", [pytest.param("helm", id="Helm"), pytest.param("Billing (lead)", id="a name with a space")])
def test_thread_show__when_one_commit_adds_the_notes_of_two_people__then_each_note_has_its_speaker_and_none_is_the_owner_s(tmp_path, git_environ, other):
    project = thread_project(tmp_path, git_environ)
    notes = f"\n## Partial answer\n- 2026-12-02 · {other} · Sales agrees.\n- 2026-12-02 · {OWNER} · Ask the auditor.\n"
    committed(project, git_environ, "two notes", {QUESTION_FILE: QUESTION_TEXT + notes})

    [note] = [entry for entry in stream(project, git_environ, QUESTION_ID) if entry["entry_kind"] == "note"]

    assert (note["author"]["kind"], note["author"]["label"], note["text"]) == ("session", other, f"{other}: Sales agrees.\nAnna: Ask the auditor.")


@pytest.mark.parametrize(("word", "verdict", "words", "after", "in_pane"), [
    pytest.param("ok", "confirm", "ok", "active", False, id="confirm"),
    pytest.param("ok", "confirm", "ok", "active", True, id="confirm, in the control plane"),
    pytest.param("no", "reject", "Count from 2019.", "revoked", False, id="reject"),
    pytest.param("clarify", "clarify", "Only for new customers.", "superseded", False, id="clarify"),
])
def test_thread_show__when_the_owner_gave_a_verdict__then_it_shows_the_word_and_the_successor(tmp_path, git_environ, word, verdict, words, after, in_pane):
    project = thread_project(tmp_path, git_environ)
    decision_id = decided(project, git_environ, "Count from last year.", author="helm")
    ran(project, git_environ, "digest", "build")
    if in_pane:
        given = run_owner_answer(project, git_environ, "verdict", decision_id, f"--verdict={word}", f"--rec-tag={record_tag(project, git_environ, decision_id)}")
        assert given.status == "written", given
    else:
        said = ["ok"] if word == "ok" else [f"{word}: {words}", "--bottom-line", "The owner said otherwise."]
        slow = committed_at(git_environ, MUCH_LATER)  # the commit lands long after its line was written
        ran(project, slow, "verdict", decision_id, *said, "--source", "Helm chat 2026-12-01")

    entries = stream(project, git_environ, decision_id)

    owner, writer = ("Anna", "Anna") if in_pane else ("Anna · written by claude-code", "claude-code")
    assert told(entries) == [("status", "pending-review", "claude-code"), ("verdict", words, owner), ("status", f"pending-review → {after}", writer)]
    assert (entries[1]["author"]["kind"], entries[1]["verdict"], entries[1]["decision"]) == ("owner", verdict, None if word == "ok" else "D-T-0002")
    printed = ran(project, git_environ, "thread", "show", decision_id).splitlines()
    assert " · ".join([entries[1]["at"], f"owner {owner}", "verdict", verdict, *([] if word == "ok" else ["D-T-0002"])]) in printed
    if word != "ok":  # the same commit made the successor, and its verdict is not on it
        assert [entry["entry_kind"] for entry in stream(project, git_environ, "D-T-0002")] == ["status"]


REPLACED = "status: superseded\nsuperseded_by: [{}]"
NO_HEADER = "The header is gone.\n"
ANSWERED_TEXT = QUESTION_TEXT.replace("status: open", "status: answered")


def repaired(damaged: str | bytes) -> list[dict[str, str | bytes | None]]:
    """The question's file damaged by one commit, and put right by the next, which also moves its state."""
    return [{QUESTION_FILE: damaged}, {QUESTION_FILE: QUESTION_TEXT.replace("status: open", "status: partial")}]


def answered_by_hand(note: str | bytes | None) -> list[dict[str, str | bytes | None]]:
    return [{QUESTION_FILE: None, ARCHIVED_FILE: ANSWERED_TEXT, NOTE_FILE: note}]


NOTE = f"---\nquestion: {QUESTION_ID}\ndecision: {DECISION_ID}\nanswered_by: {OWNER}\nrecorded_by: claude-code\n---\nThe first year.\n"
VERDICT_WITH_NO_SUCCESSOR = f"clean up\n\nBy: claude-code\nVerdict: {DECISION_ID} no (digest/2026-12-01.md)"


@pytest.mark.parametrize(("record_id", "steps", "message", "named", "kinds"), [
    pytest.param(QUESTION_ID, repaired(NO_HEADER), "tidy", [(f"{QUESTION_FILE} as commit <sha> left it", "no frontmatter")], ["status", "error", "status"], id="a version with no header"),
    pytest.param(QUESTION_ID, repaired(QUESTION_TEXT.replace("status: open\n", "")), "tidy", [(f"{QUESTION_FILE} as commit <sha> left it", "no status")], ["status", "error", "status"], id="a version with no state"),
    pytest.param(QUESTION_ID, repaired(QUESTION_TEXT.encode() + b"\xff"), "tidy", [(f"{QUESTION_FILE} as commit <sha> left it", "0xff")], ["status", "error", "status"], id="a version that is not UTF-8"),
    pytest.param(QUESTION_ID, repaired(QUESTION_TEXT.replace("\n", "\r\n")), "tidy", [], ["status", "status"], id="a version with Windows line ends is no damage"),
    pytest.param(QUESTION_ID, answered_by_hand(None), "tidy", [("the answer of commit <sha>", f"{QUESTION_ID}.answered.md is not in the memory")], ["status", "error", "status"], id="a missing answer note"),
    pytest.param(QUESTION_ID, answered_by_hand(NOTE.encode() + b"\xff"), "tidy", [("the answer of commit <sha>", f"{QUESTION_ID}.answered.md cannot be read")], ["status", "error", "status"], id="an answer note that is not UTF-8"),
    pytest.param(
        QUESTION_ID, [{**answered_by_hand(NOTE)[0], ARCHIVED_FILE: ANSWERED_TEXT.replace(f"id: {QUESTION_ID}", "id: 5")}, {ARCHIVED_FILE: ANSWERED_TEXT}], "tidy",
        [(f"{ARCHIVED_FILE} as commit <sha> left it", "its id is not text")], ["status", "error", "answer", "status"], id="an answered version whose id is a number",
    ),
    pytest.param(
        QUESTION_ID, answered_by_hand(NOTE.replace(DECISION_ID, "D-T-0099")), "tidy", [("the answer of commit <sha>", "unknown decision D-T-0099")], ["status", "answer", "error", "status"],
        id="an answer whose decision is gone keeps its words",
    ),
    pytest.param(
        DECISION_ID, [{RECORD_FILES[DECISION_ID]: NO_HEADER}, {RECORD_FILES[DECISION_ID]: "---\nid: D-T-0001\n" + REPLACED.format("D-T-0099") + "\n---\n"}], VERDICT_WITH_NO_SUCCESSOR,
        [(f"decisions/{DECISION_ID}.md as commit <sha> left it", "no frontmatter"), ("the verdict of commit <sha>", "unknown decision D-T-0099")],
        ["status", "error", "verdict", "error", "verdict", "error", "status"], id="two damaged sources in one commit",
    ),
])
def test_thread_show__when_an_old_source_cannot_be_read__then_one_error_line_names_it_and_the_rest_stands(tmp_path, git_environ, record_id, steps, message, named, kinds):
    project = thread_project(tmp_path, git_environ)
    damaging, *_ = [committed(project, git_environ, message, step) for step in steps]

    entries = stream(project, git_environ, record_id)

    assert [entry["entry_kind"] for entry in entries] == kinds
    errors = [entry for entry in entries if entry["entry_kind"] == "error" and entry["id"].endswith(damaging)]
    assert len({entry["id"] for entry in entries}) == len(entries)
    assert [entry["text"].partition(" cannot be shown in full: ")[0] for entry in errors] == [what.replace("<sha>", damaging[:9]) for what, _ in named]
    assert all(reason in entry["text"] for entry, (_, reason) in zip(errors, named, strict=True)), errors
    assert not [entry for entry in entries if str(memory_of(project)) in entry["text"]]


def test_thread_show__when_git_lost_an_old_version__then_one_error_line_names_it_and_the_rest_stands(tmp_path, git_environ):
    project = thread_project(tmp_path, git_environ)
    partial, answered = ({QUESTION_FILE: QUESTION_TEXT.replace("status: open", f"status: {status}")} for status in ("partial", "answered"))
    damaging = committed(project, git_environ, "tidy", partial)
    lost = git_lines(memory_of(project), git_environ, "rev-parse", f"HEAD:{QUESTION_FILE}")[0]
    committed(project, git_environ, "tidy", {**answered, NOTE_FILE: NOTE})
    (memory_of(project) / ".git" / "objects" / lost[:2] / lost[2:]).unlink()

    entries = stream(project, git_environ, QUESTION_ID)

    assert [entry["entry_kind"] for entry in entries] == ["status", "error", "answer", "status"]
    assert (entries[1]["id"], entries[-1]["text"]) == (f"error:version:{damaging}", "open → answered")
    assert entries[1]["text"] == f"{QUESTION_FILE} as commit {damaging[:9]} left it cannot be shown in full: git does not have it any more"


REVISED = "---\nid: {}\nstatus: {}\nrecorded_at: 2026-09-02T08:00:00Z\nrecorded_by: claude-code\ndecided_by: human:anna\nsuperseded_by: [{}]\n---\n## Decision\n{}\n"


def test_thread_show__when_two_decisions_name_each_other_as_the_later_one__then_a_second_answer_is_still_shown(tmp_path, git_environ):
    project = thread_project(tmp_path, git_environ, {
        QUESTION_FILE: QUESTION_TEXT, NOTE_FILE: NOTE,
        RECORD_FILES[DECISION_ID]: REVISED.format(DECISION_ID, "superseded", "D-T-0002", "The first year."), "decisions/D-T-0002.md": REVISED.format("D-T-0002", "superseded", DECISION_ID, "The second."),
    })
    for status in ("answered", "open", "answered"):
        committed(project, git_environ, "by hand", {QUESTION_FILE: QUESTION_TEXT.replace("status: open", f"status: {status}")})

    entries = stream(project, git_environ, QUESTION_ID)

    assert [entry["entry_kind"] for entry in entries] == ["status", "answer", "status", "status", "answer", "status"]


@pytest.mark.parametrize(("message", "author"), [
    pytest.param("tidy", {"kind": "session", "label": BY_HAND, "agent": False}, id="a commit by hand"),
    pytest.param(f"{MODULE}: tidy\n\nWhy.\n\nBy: codex (provenance observed)", {"kind": "session", "label": "codex", "agent": True}, id="a commit that names its writer"),
    pytest.param(f"{MODULE}: tidy\n\nWhy.\n\nBy: codex\nChannel: control-pane", {"kind": "session", "label": "codex", "agent": True}, id="a commit that only names the control plane's channel"),
])
def test_thread_show__when_a_commit_changed_a_state__then_its_author_is_a_session_unless_the_control_plane_wrote_it(tmp_path, git_environ, message, author):
    project = thread_project(tmp_path, git_environ)
    committed(project, git_environ, message, {QUESTION_FILE: QUESTION_TEXT.replace("status: open", "status: partial")})

    assert stream(project, git_environ, QUESTION_ID)[-1]["author"] == author


def test_thread_show__when_the_memory_lies_under_a_folder_whose_name_git_quotes__then_its_history_is_shown(tmp_path, git_environ):
    project, there = quoted_folder_project(tmp_path, git_environ)

    assert told(stream(project, {**git_environ, **there}, QUESTION_ID)) == [("status", "open", BY_HAND)]


def test_thread_show__when_another_person_answered__then_their_words_are_not_the_owner_s(tmp_path, git_environ):
    project = thread_project(tmp_path, git_environ)
    [answered] = answered_by_hand(NOTE.replace(OWNER, "human:mia"))
    committed(project, git_environ, "answered", answered)

    [answer] = [entry for entry in stream(project, git_environ, QUESTION_ID) if entry["entry_kind"] == "answer"]

    assert answer["author"] == {"kind": "session", "label": "Mia · written by claude-code", "agent": False}


def test_thread_show__when_the_commit_that_moved_a_state_also_added_a_comment__then_the_move_is_still_shown(tmp_path, git_environ):
    project = thread_project(tmp_path, git_environ)
    committed(project, git_environ, "tidy", {QUESTION_FILE: QUESTION_TEXT.replace("status: open", "status: partial"), thread_path(QUESTION_ID): thread_line(1)})

    assert [entry["text"] for entry in stream(project, git_environ, QUESTION_ID)] == ["Comment 1.", "open", "open → partial"]


def moved_roadmap(status: str) -> str:
    return roadmap_text(roadmap([feature(FEATURE_ID, status=status)]))


def added_feature(project: Path, environ: Mapping[str, str]) -> dict:
    """The roadmap after the real command added BIL-002, for a test to move it by hand."""
    ran(project, environ, "feature", MODULE, "BIL-002", "--add", "--iteration", "I1", "--title", "Invoices are sent", "--why", "They wait.", "--bottom-line", "Invoices go out.")
    return json.loads((memory_of(project) / ROADMAP_FILE).read_text())


def with_status(held: dict, status: str) -> dict[str, str]:
    held["features"][1]["status"] = status
    return {ROADMAP_FILE: roadmap_text(held)}


def test_thread_show__when_a_feature_moved_before_and_after_threads__then_each_move_stands_once(tmp_path, git_environ):
    project = thread_project(tmp_path, git_environ)
    held = added_feature(project, git_environ)
    committed(project, git_environ, f"{MODULE}: BIL-002 feature — status pending → in_progress, priority 2 → 1\n\nIt is urgent.\n\nBy: codex", with_status(held, "in_progress"))
    cut_subject = f"{MODULE}: BIL-002 feature — title \"A long title that took the room of the state it was…"
    committed(project, git_environ, f"{cut_subject}\n\nIt waits.\n\nBy: codex\nStatus: in_progress → blocked", with_status(held, "blocked"))
    # a title and a cut bottom line that quote a change of state move nothing
    committed(project, git_environ, f'{MODULE}: BIL-002 feature — title x → "The 5\\" screen: status open → closed, in one click"\n\nBy: codex', {"tidy.md": "1"})
    committed(project, git_environ, f'{MODULE}: BIL-002 feature — bottom_line none → "Its status open → closed, as the…\n\nBy: codex', {"tidy.md": "2"})
    ran(project, git_environ, "feature", MODULE, "BIL-002", "--status", "pending", "--why", "It waits no more.")
    assert run_owner_status(project, git_environ, "BIL-002", "in_progress", "pending").status == "written"

    entries = stream(project, git_environ, "BIL-002")

    assert told(entries) == [
        ("status", "pending", "claude-code"), ("status", "pending → in_progress", "codex"), ("status", "in_progress → blocked", "codex"),
        ("status", "blocked → pending", "claude-code"), ("status", "pending → in_progress", "Anna"),
    ]
    assert [(entry["before"], entry["after"]) for entry in entries][-2:] == [("blocked", "pending"), ("pending", "in_progress")]


NAMES_ANOTHER = f"{MODULE}: {FEATURE_ID} feature — status pending → blocked\n\nNot: BIL-002 this time."


@pytest.mark.parametrize(("message", "next_mover"), [
    pytest.param(NAMES_ANOTHER, "claude-code", id="the commit names another feature, before a move of today"),
    pytest.param(NAMES_ANOTHER, "codex", id="the commit names another feature, before a move from before threads"),
    pytest.param(NAMES_ANOTHER, "", id="the commit names another feature, as the last change"),
    pytest.param(f"{MODULE}: BIL-002 feature — status pending → bloc…", "", id="the subject was cut inside the state"),
])
def test_thread_show__when_no_commit_says_that_a_feature_moved__then_one_error_line_stands_there(tmp_path, git_environ, message, next_mover):
    project = thread_project(tmp_path, git_environ)
    held = added_feature(project, git_environ)
    committed(project, git_environ, message, with_status(held, "blocked"))
    if next_mover == "codex":
        committed(project, git_environ, f"{MODULE}: BIL-002 feature — status blocked → in_progress\n\nBy: codex", with_status(held, "in_progress"))
    elif next_mover:
        ran(project, git_environ, "feature", MODULE, "BIL-002", "--status", "in_progress", "--why", "It goes on.")
    committed(project, committed_at(git_environ, MUCH_LATER), "tidy", {"tidy.md": "One file more.\n"})  # a commit that concerns nobody

    entries = stream(project, git_environ, "BIL-002")

    gap = ("error", "BIL-002 went from pending to blocked, and no commit says so", "harness")
    assert told(entries) == [("status", "pending", "claude-code"), gap, *([("status", "blocked → in_progress", next_mover)] if next_mover else [])]
    assert (entries[1]["at"] == MUCH_LATER) is not bool(next_mover)  # a gap before no move speaks of now


def test_thread_show__when_no_command_added_a_feature__then_nothing_is_claimed_of_its_first_state(tmp_path, git_environ):
    project = thread_project(tmp_path, git_environ, {ROADMAP_FILE: moved_roadmap("blocked")})
    assert stream(project, git_environ, FEATURE_ID) == []

    ran(project, git_environ, "feature", MODULE, FEATURE_ID, "--status", "in_progress", "--why", "It goes on.")

    assert told(stream(project, git_environ, FEATURE_ID)) == [("status", "blocked → in_progress", "claude-code")]


def test_thread_show__when_the_owner_clicked_an_item__then_the_feature_shows_it_with_its_decision(tmp_path, git_environ):
    project = thread_project(tmp_path, git_environ)
    decision_id = clicked(project, git_environ, "add", "Invoices are sent.")

    [entry] = stream(project, git_environ, FEATURE_ID)

    assert (entry["entry_kind"], entry["author"], entry["decision"]) == ("answer", {"kind": "owner", "label": "Anna", "agent": False}, decision_id)
    assert entry["text"].startswith("added → ") and entry["text"].endswith("Invoices are sent.")


def act(project: Path, environ: Mapping[str, str], *words: str) -> str:
    return ran(project, environ, "act", MODULE, "--bottom-line", "The page goes out.", "--why", "It is due.", *words)


def test_thread_show__when_an_action_has_outcomes__then_it_shows_each_move_to_the_last(tmp_path, git_environ):
    project = thread_project(tmp_path, git_environ)
    requested = act(project, git_environ, "--kind", "wiki-page", "--target", "Release notes", "--status", "requested")
    uncertain = act(project, git_environ, "--id", requested, "--status", "uncertain")
    failed = act(project, git_environ, "--id", uncertain, "--status", "failed", "--receipt", "no page 12")

    entries = stream(project, git_environ, requested)

    assert told(entries) == [("status", "requested", "claude-code"), ("status", "requested → uncertain", "claude-code"), ("status", "uncertain → failed", "claude-code")]
    assert [(entry["id"], entry["source"]) for entry in entries] == [(f"status:{action}", f"modules/{MODULE}/actions/{action}.md") for action in (requested, uncertain, failed)]


def test_thread_show__when_an_action_that_may_be_the_outcome_cannot_be_read__then_an_error_line_names_it(tmp_path, git_environ):
    damaged = f"modules/{MODULE}/actions/A-{MODULE}-0002.md"
    project = thread_project(tmp_path, git_environ, {damaged: f"---\noutcome_of: {ACTION_ID}\n"})

    own, error = stream(project, git_environ, ACTION_ID)

    assert (own["after"], error["entry_kind"], error["author"]) == ("requested", "error", {"kind": "session", "label": "harness", "agent": False})
    assert f"A-{MODULE}-0002.md" in error["text"] and str(memory_of(project)) not in error["text"]


def action_file(action_id: str, status: str, outcome_of: str) -> dict[str, str]:
    return {f"modules/{MODULE}/actions/{action_id}.md": f"---\nid: {action_id}\nrecorded_at: {LONG_AGO}\nrecorded_by: claude-code\nstatus: {status}\noutcome_of: {outcome_of}\n---\n"}


def test_thread_show__when_an_action_ended_by_its_own_state__then_no_other_file_is_asked(tmp_path, git_environ):
    damaged = {f"modules/{MODULE}/actions/A-{MODULE}-0002.md": f"---\noutcome_of: {ACTION_ID}\n"}
    project = thread_project(tmp_path, git_environ, {**action_file(ACTION_ID, "succeeded", "null"), **damaged})

    assert told(stream(project, git_environ, ACTION_ID)) == [("status", "succeeded", "claude-code")]


def test_thread_show__when_two_actions_name_each_other_as_the_outcome__then_each_stands_once(tmp_path, git_environ):
    other = f"A-{MODULE}-0002"
    project = thread_project(tmp_path, git_environ, {**action_file(ACTION_ID, "requested", other), **action_file(other, "uncertain", ACTION_ID)})

    assert [entry["text"] for entry in stream(project, git_environ, ACTION_ID)] == ["requested", "requested → uncertain"]


def test_thread_show__when_two_actions_name_one_action_as_theirs__then_the_first_of_them_is_its_outcome(tmp_path, git_environ):
    first, second = f"A-{MODULE}-0002", f"A-{MODULE}-0003"
    outcomes = {**action_file(first, "uncertain", ACTION_ID), **action_file(second, "failed", ACTION_ID)}
    project = thread_project(tmp_path, git_environ, {**action_file(ACTION_ID, "requested", "null"), **outcomes})

    assert [entry["text"] for entry in stream(project, git_environ, ACTION_ID)] == ["requested", "requested → uncertain"]


def test_thread_show__when_the_action_itself_cannot_be_read__then_refused_naming_it(tmp_path, git_environ):
    project = thread_project(tmp_path, git_environ, {f"modules/{MODULE}/actions/{ACTION_ID}.md": NO_HEADER})

    refused = run_harness(project, git_environ, ["thread", "show", ACTION_ID])

    assert (refused.exit_code, refused.stdout) == (1, ""), refused
    assert ACTION_ID in refused.stderr and "no frontmatter" in refused.stderr and str(memory_of(project)) not in refused.stderr, refused.stderr


@pytest.mark.parametrize("held", [pytest.param('["BIL-001"]', id="features that are no objects"), pytest.param("7", id="features that are no list")])
def test_thread_show__when_a_roadmap_is_valid_json_of_another_shape__then_a_feature_s_page_is_refused_naming_the_file(tmp_path, git_environ, held):
    project = thread_project(tmp_path, git_environ, {ROADMAP_FILE: f'{{"features": {held}}}'})

    refused = run_harness(project, git_environ, ["thread", "show", FEATURE_ID])

    assert (refused.exit_code, refused.stdout) == (1, ""), refused
    assert refused.stderr == f"refused: {ROADMAP_FILE} cannot be read (its features are not a list of objects); fix it by hand first\n"


def test_thread_show__when_a_commit_that_names_a_feature_also_moved_other_files__then_its_move_is_shown(tmp_path, git_environ):
    project = thread_project(tmp_path, git_environ)
    memory = memory_of(project)
    (memory / ROADMAP_FILE).write_text(moved_roadmap("blocked"))
    git_lines(memory, git_environ, "mv", f"modules/{MODULE}/evidence/{EVIDENCE_ID}.md", f"modules/{MODULE}/evidence/EV-{MODULE}-0002.md")
    git_lines(memory, git_environ, "add", "--all")
    blob = git_lines(memory, git_environ, "rev-parse", f":{ROADMAP_FILE}")[0]
    git_lines(memory, git_environ, "update-index", "--add", "--cacheinfo", f"100644,{blob},notes/\udcff.md")  # into git's index alone, since a disk may refuse the name
    git_lines(memory, git_environ, "commit", "--quiet", "-m", f"{MODULE}: {FEATURE_ID} feature — status pending → blocked")

    assert told(stream(project, git_environ, FEATURE_ID)) == [("status", "pending → blocked", BY_HAND)]


def test_thread_show__when_commits_a_chat_and_lines_stand_together__then_only_the_lines_have_plain_ids(tmp_path, git_environ):
    lines = "".join(thread_line(number) for number in (1, 2))
    project = thread_project(tmp_path, committed_at(git_environ, LONG_AGO), {**conversations_of(QUESTION_ID, [FIRST_STAMP]), thread_path(QUESTION_ID): lines, thread_path(FEATURE_ID): thread_line(3)})
    committed(project, git_environ, "tidy", {ROADMAP_FILE: moved_roadmap("done"), QUESTION_FILE: NO_HEADER})
    committed(project, git_environ, "tidy", {QUESTION_FILE: QUESTION_TEXT})
    entries = [entry for record_id in (QUESTION_ID, FEATURE_ID, ACTION_ID) for entry in stream(project, git_environ, record_id)]

    plain = [entry["text"] for entry in entries if re.fullmatch(r"[0-9a-f]{32}", entry["id"])]

    assert plain == ["Comment 1.", "Comment 2.", "Comment 3."]
    assert {entry["id"].partition(":")[0] for entry in entries if ":" in entry["id"]} == {"status", "chat", "error"}
    assert len(entries) == 7


class Voice(NamedTuple):
    """An entry, found by its record, its author's label and how its words begin, and whether an agent wrote it."""

    record_id: str
    label: str
    words: str
    agent: bool


UNNAMED_ID = f"Q-{MODULE}-0003"  # its answer note says nobody's name
INFERRED_ID = f"Q-{MODULE}-0004"
DEFAULTED_ID = f"Q-{MODULE}-0005"
VOICES = {
    "a session's line from before there were kinds": Voice(QUESTION_ID, "claude-code", "Comment 1.", True),
    "a session's line whose label is the harness's own": Voice(QUESTION_ID, "harness", "Comment 2.", True),
    "a session's line that says of itself that no agent wrote it": Voice(QUESTION_ID, "claude-code", "Comment 3.", True),
    "the owner's comment, though the line says that an agent wrote it": Voice(QUESTION_ID, "Anna", "Comment 4.", False),
    "a chat of the owner's": Voice(QUESTION_ID, "Anna", TITLE, False),
    "a change of state by a commit by hand": Voice(QUESTION_ID, BY_HAND, "open", False),
    "a change of state by a commit that names an agent": Voice(QUESTION_ID, "codex", "open → partial", True),
    "a change of state by a commit whose writer's name is `a commit by hand`": Voice(QUESTION_ID, BY_HAND, "partial → open", True),
    "a change of state by a commit that names a person": Voice(QUESTION_ID, "human:mia", "open → partial", False),
    "a change of state by the control plane": Voice(QUESTION_ID, "Anna", "partial → answered", False),
    "the owner's note that a session wrote down": Voice(QUESTION_ID, "Anna · written by claude-code", "Ask sales.", False),
    "Helm's note": Voice(QUESTION_ID, "helm", "Sales agrees.", True),
    "another person's answer": Voice(QUESTION_ID, "Mia · written by claude-code", "The first year.", False),
    "Helm's answer": Voice(ANSWERED_ID, "helm", "The first year.", True),
    "an answer that names nobody": Voice(UNNAMED_ID, BY_HAND, "The first year.", False),
    "an answer Helm inferred from a precedent": Voice(INFERRED_ID, "helm", "The first year.", True),
    "a default of Helm's that the control plane released": Voice(DEFAULTED_ID, "helm", "The first year.", True),
    "the harness's own error line": Voice(ANSWERED_ID, "harness", "inbox/helm/archive/", False),
    "the owner's answer to an escalation": Voice(ESCALATION_ID, "Anna · written by claude-code", "The count starts", False),
    "the owner's verdict that a session wrote down": Voice(DECISION_ID, "Anna · written by claude-code", "ok", False),
    "the owner's click on a checklist": Voice(FEATURE_ID, "Anna · written by claude-code", "The count starts", False),
    "a feature's move by an agent": Voice(FEATURE_ID, "codex", "pending → in_progress", True),
    "an action's state, by the agent that recorded it": Voice(ACTION_ID, "claude-code", "requested", True),
}


def test_thread_show__when_an_entry_is_shown__then_its_author_says_whether_an_agent_wrote_it(tmp_path, git_environ):
    lines = [thread_line(1), thread_line(2).replace("claude-code", "harness"), thread_line(3).replace('"session"', '"session", "agent": false'), thread_line(4).replace('"session", "label": "claude-code"', '"owner", "label": "Anna", "agent": true')]
    archived = {f"inbox/helm/archive/{question_id}.md": QUESTION_TEXT.replace(QUESTION_ID, question_id).replace("status: open", "status: answered") for question_id in (ANSWERED_ID, UNNAMED_ID, INFERRED_ID, DEFAULTED_ID)}
    project = thread_project(tmp_path, git_environ, {
        **conversations_of(QUESTION_ID, [FIRST_STAMP]), thread_path(QUESTION_ID): "".join(lines), **archived,
        f"outbox/{MODULE}/{ANSWERED_ID}.answered.md": NOTE.replace(QUESTION_ID, ANSWERED_ID).replace(OWNER, "helm"),
        f"outbox/{MODULE}/{UNNAMED_ID}.answered.md": NOTE.replace(QUESTION_ID, UNNAMED_ID).replace(f"answered_by: {OWNER}\n", ""),
        f"outbox/{MODULE}/{INFERRED_ID}.answered.md": NOTE.replace(QUESTION_ID, INFERRED_ID).replace(OWNER, '"inferred: owner-precedent (D-T-0001)"'),
        f"outbox/{MODULE}/{DEFAULTED_ID}.answered.md": NOTE.replace(QUESTION_ID, DEFAULTED_ID).replace(OWNER, '" Default:recommended (P2/P3 rule; not shown first)"').replace("recorded_by: claude-code", "recorded_by: control-pane"),
        f"modules/{MODULE}/actions/{ACTION_ID}.md": f"---\nid: {ACTION_ID}\nrecorded_at: {LONG_AGO}\nrecorded_by: claude-code\nstatus: requested\n---\n",
    })
    partial, note = QUESTION_TEXT.replace("status: open", "status: partial"), "\n## Partial answer\n- 2026-12-02 · {} · {}\n"
    archived_file = f"inbox/helm/archive/{ANSWERED_ID}.md"
    pane = "Channel: control-pane\nRec-Tag: rec:1a2b3c4d"
    for message, files in (
        ("note\n\nBy: codex", {QUESTION_FILE: partial + note.format(OWNER, "Ask sales."), archived_file: NO_HEADER}),
        (f"open\n\nBy: {BY_HAND}", {QUESTION_FILE: QUESTION_TEXT, archived_file: archived[archived_file]}),
        ("note\n\nBy: human:mia", {QUESTION_FILE: partial + note.format("helm", "Sales agrees.")}),
        (f"{MODULE}: {QUESTION_ID} answer — The first year.\n\n{pane}", {QUESTION_FILE: None, ARCHIVED_FILE: QUESTION_TEXT.replace("status: open", "status: answered"), NOTE_FILE: NOTE.replace(OWNER, "human:mia").replace(DECISION_ID, "D-T-0002")}),
        ("close", {"decisions/D-T-0002.md": DECISION_TEXT.replace(DECISION_ID, "D-T-0002"), RECORD_FILES[ESCALATION_ID]: ESCALATION_TEXT.replace("status: open", f"status: closed\ndecision: {DECISION_ID}")}),
        (f"ok\n\nBy: claude-code\nVerdict: {DECISION_ID} ok (digest/2026-12-01.md)", {RECORD_FILES[DECISION_ID]: f"{DECISION_TEXT}\nConfirmed.\n"}),
        (f"{MODULE}: {FEATURE_ID} feature — status pending → in_progress\n\nBy: codex", {ROADMAP_FILE: moved_roadmap("in_progress")}),
        (f"{MODULE}: {FEATURE_ID} checklist — AC-BIL-1 added, D-T-0002\n\nRecord: decisions/D-T-0002.md", {"tidy.md": "One file more.\n"}),
    ):
        committed(project, git_environ, message, files)
    entries = {record_id: stream(project, git_environ, record_id) for record_id in {voice.record_id for voice in VOICES.values()}}

    said = {}
    for source, voice in VOICES.items():
        found = [entry["author"]["agent"] for entry in entries[voice.record_id] if entry["author"]["label"] == voice.label and entry["text"].startswith(voice.words)]
        said[source] = voice._replace(agent=found[0] if len(found) == 1 else found)

    assert said == VOICES
