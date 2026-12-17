"""`harness doctor` and the conversations: a folder without its record, a killed write's leftovers with the command that
clears them, and a line of the record that names a file the memory does not hold.

Each memory is laid out as the CLI leaves one and read by the real command; only the lines about conversations are compared.
"""

from __future__ import annotations

from pathlib import Path

from kit.tests.conversation_runs import (
    KILLED_FILE,
    KILLED_LINE,
    NEWEST_STAMP,
    QUESTION_ID,
    QUESTION_TEXT,
    RECORD_FILES,
    conversation_project,
    conversation_text,
    conversations_of,
    leave_killed_file,
    leave_killed_line,
)
from kit.tests.roadmap_runs import run_harness

ORPHAN_ID = "Q-billing-0099"
ORPHAN_FILE = f"conversations/{ORPHAN_ID}/{NEWEST_STAMP}.md"
RECORD_FILE = RECORD_FILES[QUESTION_ID]


def conversation_findings(project: Path, environ: dict[str, str]) -> list[str]:
    """What doctor prints about conversations. Its other findings, and the memory's uncommitted paths it lists, are not these."""
    done = run_harness(project, environ, ["doctor"])
    assert "Traceback" not in done.stderr, done.stderr
    return [line for line in done.stdout.splitlines() if "onversation" in line and "uncommitted changes" not in line]


def test_doctor__when_a_conversation_folder_has_no_record__then_that_folder_is_reported_and_a_sound_conversation_is_not(tmp_path, git_environ):
    orphan = {ORPHAN_FILE: conversation_text(ORPHAN_ID)}
    project = conversation_project(tmp_path, git_environ, {**conversations_of(QUESTION_ID, [NEWEST_STAMP]), **orphan})

    findings = conversation_findings(project, git_environ)

    assert len(findings) == 1, findings
    assert findings[0].startswith("PROBLEM ")
    assert all(named in findings[0] for named in (f"conversations/{ORPHAN_ID}/", ORPHAN_ID, "not in the memory", "restore the record", "move the folder out")), findings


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


def test_doctor__when_head_names_a_file_it_does_not_hold__then_it_is_a_warning_that_names_the_reopen_trigger_and_no_problem(tmp_path, git_environ):
    record_text = f"{QUESTION_TEXT.rstrip(chr(10))}\n\n## Conversations\n{KILLED_LINE}"
    project = conversation_project(tmp_path, git_environ, {RECORD_FILE: record_text})

    findings = conversation_findings(project, git_environ)

    assert len(findings) == 1, findings
    assert findings[0].startswith("WARNING ")
    assert all(named in findings[0] for named in (QUESTION_ID, KILLED_FILE, "not repaired in slice 1", "D-T-0190", "found lost")), findings
