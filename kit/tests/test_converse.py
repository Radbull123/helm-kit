"""`harness owner converse`: the owner's chat turn written into a record's conversation, one commit per turn.

Each rule is entered by the real command in its own process, over a real git memory, with a proof made the way the
Control Plane makes one and the turn block on stdin.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest

from kit.tests.conversation_runs import (
    DECISION_ID,
    ESCALATION_ID,
    FIRST_STAMP,
    KILLED_FILE,
    KILLED_LINE,
    MAX_CONVERSATION_BYTES,
    NEW,
    NEWEST_STAMP,
    OTHER_TURN_ID,
    QUESTION_ID,
    QUESTION_TEXT,
    RECORD_FILES,
    STAMP_NAME,
    TITLE,
    TURN_ID,
    conversation_paths,
    conversation_project,
    conversation_text,
    conversations_of,
    converse_tokens,
    digest_of,
    git_shim,
    head_sha,
    leave_killed_block,
    leave_killed_file,
    leave_killed_line,
    memory_of,
    memory_tree,
    read_memory_file,
    record_project,
    record_tag,
    run_converse,
    stamp_turn_id,
    turn_block,
)
from kit.tests.helm_kit_runs import git_lines
from kit.tests.roadmap_runs import memory_commit_count

RECORD_CASES = pytest.param(QUESTION_ID, id="a question in processing"), pytest.param(ESCALATION_ID, id="an escalation"), pytest.param(DECISION_ID, id="a decision, its own section last")
RECORD_PLACES = [
    pytest.param(QUESTION_ID, RECORD_FILES[QUESTION_ID], id="a question in processing"),
    pytest.param(ESCALATION_ID, RECORD_FILES[ESCALATION_ID], id="an escalation"),
    pytest.param(DECISION_ID, RECORD_FILES[DECISION_ID], id="a decision, its own section last"),
    pytest.param(QUESTION_ID, f"inbox/helm/{QUESTION_ID}.md", id="a question still in the inbox"),
    pytest.param(QUESTION_ID, f"inbox/helm/archive/{QUESTION_ID}.md", id="an answered question in the archive"),
]


@pytest.fixture
def project(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    return conversation_project(tmp_path, git_environ)


@pytest.mark.parametrize(("record_id", "record_path"), RECORD_PLACES)
def test_converse__when_a_new_conversation_starts__then_one_commit_holds_the_file_and_the_record_line_with_the_pane_trailers(
    tmp_path, git_environ, record_id, record_path
):
    project = record_project(tmp_path, git_environ, record_id, record_path)
    record_before = read_memory_file(project, record_path)
    tag = record_tag(project, git_environ, record_id)
    commits_before = memory_commit_count(project, git_environ)
    block = turn_block()

    written = run_converse(project, git_environ, record_id, block, **NEW)

    assert (written.result.exit_code, written.status) == (0, "written"), written
    assert memory_commit_count(project, git_environ) == commits_before + 1
    [file_path] = conversation_paths(project, record_id)
    stamp = Path(file_path).name
    assert STAMP_NAME.fullmatch(stamp), file_path
    day = f"{stamp[0:4]}-{stamp[4:6]}-{stamp[6:8]}"
    conversation = read_memory_file(project, file_path)
    assert conversation.startswith("---\n")
    for field_line in ("recorded_by: control-pane", "provenance: observed", f"record: {record_id}", f"about_rec_tag: {tag}", f"title: {json.dumps(TITLE)}"):
        assert field_line in conversation.split("\n---\n")[0].splitlines(), conversation
    assert conversation.endswith(f"\n---\n# {record_id} · {TITLE}\n\n{block}"), conversation
    record_line = f"- {day} · {file_path} · {TITLE}\n"
    assert read_memory_file(project, record_path) == f"{record_before.rstrip(chr(10))}\n\n## Conversations\n{record_line}"
    memory = memory_of(project)
    assert sorted(git_lines(memory, git_environ, "show", "--name-only", "--format=", "HEAD")) == sorted([file_path, record_path])
    message = "\n".join(git_lines(memory, git_environ, "log", "-1", "--format=%B"))
    assert message.splitlines()[0] == f"control-pane: {record_id} conversation turn — {TITLE}"
    for trailer in ("Channel: control-pane", f"Rec-Tag: {tag}", f"Record: {record_id}"):
        assert trailer in message.splitlines(), message
    assert written.answer["commits"] == [head_sha(project, git_environ)]


@pytest.mark.parametrize("record_id", RECORD_CASES)
def test_converse__when_a_new_conversation_starts__then_the_records_rec_tag_is_unchanged(project, git_environ, record_id):
    tag_before = record_tag(project, git_environ, record_id)

    written = run_converse(project, git_environ, record_id, turn_block(), **NEW)

    assert written.status == "written", written
    assert "## Conversations" in read_memory_file(project, RECORD_FILES[record_id])
    assert record_tag(project, git_environ, record_id) == tag_before


BLOCK = turn_block()


# Inputs the design does not list and a person will meet: a section the record already has, and the owner's own language.
# Where the question sits, the memory's branch and a call without a usable proof are cases of C1, the refused commit and C3.

def test_converse__when_the_record_already_has_a_conversations_section_before_another__then_the_line_ends_that_section_and_the_tag_stays(
    tmp_path, git_environ
):
    old_line = f"- 2026-10-01 · conversations/{QUESTION_ID}/{FIRST_STAMP}.md · {TITLE}\n"
    files = conversations_of(QUESTION_ID, [FIRST_STAMP])
    record_before = QUESTION_TEXT.replace("## Already checked", f"## Conversations\n{old_line}\n## Already checked")
    project = conversation_project(tmp_path, git_environ, {**files, RECORD_FILES[QUESTION_ID]: record_before})
    tag_before = record_tag(project, git_environ, QUESTION_ID)

    written = run_converse(project, git_environ, QUESTION_ID, BLOCK, **NEW)

    assert written.status == "written", written
    [new_file] = [path for path in conversation_paths(project, QUESTION_ID) if FIRST_STAMP not in path]
    day = f"{new_file[-19:-15]}-{new_file[-15:-13]}-{new_file[-13:-11]}"
    new_line = f"- {day} · {new_file} · {TITLE}\n"
    assert read_memory_file(project, RECORD_FILES[QUESTION_ID]) == record_before.replace(old_line, old_line + new_line)
    assert record_tag(project, git_environ, QUESTION_ID) == tag_before
