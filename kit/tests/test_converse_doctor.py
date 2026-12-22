"""`harness doctor` and the conversations: a folder without its record, a killed write's leftovers with the command that
clears them, and a line of the record that names a file the memory does not hold.

Each memory is laid out as the CLI leaves one and read by the real command; only the lines about conversations are compared.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from kit.tests.conversation_runs import (
    ACTION_ID,
    ESCALATION_ID,
    EVIDENCE_ID,
    FEATURE_ID,
    GIT_TIMEOUT_ONE_SECOND,
    KILLED_FILE,
    KILLED_LINE,
    KILLED_STAMP,
    NEWEST_STAMP,
    QUESTION_ID,
    QUESTION_TEXT,
    RECORD_FILES,
    SLOWER_THAN_THE_TIMEOUT_SECONDS,
    conversation_project,
    conversation_text,
    conversations_of,
    git_shim,
    leave_killed_file,
    leave_killed_line,
    memory_of,
    quoted_folder_project,
    thread_line,
    thread_path,
    thread_project,
)
from kit.tests.roadmap_runs import MODULE, run_harness

ORPHAN_ID = "Q-billing-0099"
ORPHAN_FILE = f"conversations/{ORPHAN_ID}/{NEWEST_STAMP}.md"
RECORD_FILE = RECORD_FILES[QUESTION_ID]


def conversation_findings(project: Path, environ: dict[str, str]) -> list[str]:
    """What doctor prints about conversations. Its other findings, and the memory's uncommitted paths it lists, are not these."""
    return doctor_lines(project, environ, lambda line: "onversation" in line and "uncommitted changes" not in line)


def doctor_lines(project: Path, environ: dict[str, str], wanted: Callable[[str], bool]) -> list[str]:
    """The lines doctor prints that `wanted` accepts; a doctor that crashes fails here, so no test passes on a traceback."""
    done = run_harness(project, environ, ["doctor"])
    assert "Traceback" not in done.stderr, done.stderr
    return [line for line in done.stdout.splitlines() if wanted(line)]


BROKEN_ROADMAP = {f"modules/{MODULE}/roadmap.json": "{"}


@pytest.mark.parametrize("roadmap_files", [pytest.param({}, id="no roadmap"), pytest.param(BROKEN_ROADMAP, id="a roadmap nobody can read")])
def test_doctor__when_a_conversation_folder_has_no_record__then_that_folder_is_reported(tmp_path, git_environ, roadmap_files):
    project = conversation_project(tmp_path, git_environ, {ORPHAN_FILE: conversation_text(ORPHAN_ID), **roadmap_files})

    findings = conversation_findings(project, git_environ)

    assert len(findings) == 1, findings
    assert findings[0].startswith("PROBLEM ")
    assert all(named in findings[0] for named in (f"conversations/{ORPHAN_ID}/", ORPHAN_ID, "not in the memory", "restore the record", "move the folder out")), findings


def test_doctor__when_a_record_has_a_sound_conversation__then_nothing_is_reported_about_conversations(tmp_path, git_environ):
    project = conversation_project(tmp_path, git_environ, conversations_of(QUESTION_ID, [NEWEST_STAMP]))

    assert conversation_findings(project, git_environ) == []


@pytest.mark.parametrize(("record_id", "files"), [
    pytest.param(FEATURE_ID, {}, id="a feature"),
    pytest.param(EVIDENCE_ID, {}, id="an evidence record"),
    pytest.param(ACTION_ID, {}, id="an action"),
    pytest.param(FEATURE_ID, BROKEN_ROADMAP, id="a feature whose roadmap nobody can read"),
])
def test_doctor__when_a_record_of_a_module_has_a_thread__then_its_folder_is_not_reported(tmp_path, git_environ, record_id, files):
    project = thread_project(tmp_path, git_environ, {thread_path(record_id): thread_line(1), **files})

    assert conversation_findings(project, git_environ) == []


def test_doctor__when_a_record_with_a_conversation_folder_is_malformed__then_it_is_reported_as_unreadable_not_missing(tmp_path, git_environ):
    malformed = {**conversations_of(QUESTION_ID, [NEWEST_STAMP]), RECORD_FILE: "---\nid: Q-billing-0001\nno closing line\n"}
    project = conversation_project(tmp_path, git_environ, malformed)

    printed = doctor_lines(project, git_environ, lambda line: True)

    assert any(line.startswith("PROBLEM ") and line.split(RECORD_FILE, 1)[1].startswith(":") for line in printed if RECORD_FILE in line), printed  # the load's own sentence
    assert not any("not in the memory" in line for line in printed), printed  # the record is in the memory, unreadable


@pytest.mark.parametrize(
    ("shim_body", "git_environment", "reason"),
    [
        pytest.param('echo "fatal: simulated failure" >&2 && exit 128', {}, "simulated failure", id="git fails"),
        pytest.param(f"sleep {SLOWER_THAN_THE_TIMEOUT_SECONDS}", GIT_TIMEOUT_ONE_SECOND, "timed out", id="git times out"),
    ],
)
def test_doctor__when_git_cannot_read_one_records_conversations__then_a_later_record_is_still_checked(tmp_path, git_environ, shim_body, git_environment, reason):
    project = conversation_project(tmp_path, git_environ)
    leave_killed_file(project)  # the question is checked first; git fails for it
    later_leftover = memory_of(project) / f"conversations/{ESCALATION_ID}/{KILLED_STAMP}.md"
    later_leftover.parent.mkdir(parents=True)
    later_leftover.write_text(conversation_text(ESCALATION_ID))
    shim = git_shim(tmp_path / "shim", git_environ, f'[ "$3" = "ls-tree" ] && [ "$7" = "conversations/{QUESTION_ID}/" ] && {{ {shim_body}; }}')

    findings = conversation_findings(project, {**git_environ, **git_environment, "PATH": f"{shim}:{git_environ['PATH']}"})

    assert len(findings) == 2, findings
    for_the_question, for_the_escalation = sorted(findings, key=lambda line: QUESTION_ID not in line)
    assert for_the_question.startswith("PROBLEM ") and QUESTION_ID in for_the_question and reason in for_the_question
    assert for_the_escalation.startswith("PROBLEM ") and for_the_escalation.endswith(f"harness converse-clear {ESCALATION_ID}")


def test_doctor__when_the_memory_lies_in_a_folder_whose_name_git_quotes_and_splits__then_a_sound_conversation_is_not_reported(tmp_path, git_environ):
    project, folder_environ = quoted_folder_project(tmp_path, git_environ, conversations_of(QUESTION_ID, [NEWEST_STAMP]))

    assert conversation_findings(project, {**git_environ, **folder_environ}) == []


def test_doctor__when_a_killed_write_left_its_file_and_line__then_each_is_reported_with_the_command_that_clears_it(tmp_path, git_environ):
    project = conversation_project(tmp_path, git_environ)
    leave_killed_file(project)
    leave_killed_line(project)

    findings = conversation_findings(project, git_environ)

    assert len(findings) == 2, findings
    assert all(line.startswith("PROBLEM ") and line.endswith(f"harness converse-clear {QUESTION_ID}") for line in findings), findings
    for_the_line, for_the_file = sorted(findings, key=lambda line: RECORD_FILE not in line)
    assert RECORD_FILE in for_the_line and KILLED_FILE in for_the_line  # the record's own line, which names the file
    assert RECORD_FILE not in for_the_file and KILLED_FILE in for_the_file


def test_doctor__when_head_names_a_file_it_does_not_hold__then_it_is_a_warning_that_names_the_reopen_trigger(tmp_path, git_environ):
    record_text = f"{QUESTION_TEXT.rstrip(chr(10))}\n\n## Conversations\n{KILLED_LINE}"
    project = conversation_project(tmp_path, git_environ, {RECORD_FILE: record_text})

    findings = conversation_findings(project, git_environ)

    assert len(findings) == 1, findings
    assert findings[0].startswith("WARNING ")
    assert all(named in findings[0] for named in (QUESTION_ID, KILLED_FILE, "not repaired in slice 1", "D-T-0190", "found lost")), findings
