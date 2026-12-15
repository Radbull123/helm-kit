"""A record file or a roadmap.json the harness cannot read stops the command, naming the file, instead of a traceback.

Each rule is entered by its own command in a project laid out as install leaves one, over a real git memory.
"""

from __future__ import annotations

import sys
from collections.abc import Mapping
from pathlib import Path

import pytest

from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.roadmap_runs import (
    MEMORY_FOLDER, MODULE, OWNER, HarnessRun, harness_project, memory_files, run_harness, run_writing_nothing,
)

UNREADABLE_DECISION = "decisions/D-T-0009.md"
UNREADABLE_QUESTION = f"inbox/helm/Q-{MODULE}-0009.md"
NOT_UTF_8_RECORD = b"---\nstatus: open\n---\n# Invoices \xff\xfe\n"
UNCLOSED_FRONT_MATTER = b"---\nid: Q-billing-0009\nstatus: open\n# Q-billing-0009 \xc2\xb7 Which year starts the count?\n"
UNCLOSED_QUOTED_VALUE = b'---\nid: D-T-0009\nstatus: "active\n---\n# D-T-0009 \xc2\xb7 Invoices are monthly\n'
DECIDE_CALL = [
    "decide", MODULE, "--decided-by", OWNER, "--category", "product", "--statement", "Invoices are sent monthly.",
    "--source", "Helm chat", "--why", "the owner decided it",
]
TRACEBACK = "Traceback"


def run_progress(project: Path, environ: Mapping[str, str], arguments: list[str]) -> CommandResult:
    return ToolRunner(environ).run([sys.executable, "-S", str(project / "harness/bin/harness_progress.py"), *arguments], cwd=project)


@pytest.mark.parametrize(
    ("record_file", "content", "arguments", "run"),
    [
        pytest.param(UNREADABLE_DECISION, NOT_UTF_8_RECORD, ["status", MODULE], run_harness, id="status, a record not in UTF-8"),
        pytest.param(UNREADABLE_QUESTION, UNCLOSED_FRONT_MATTER, ["brief", MODULE], run_harness, id="brief, front matter never closed"),
        pytest.param(UNREADABLE_DECISION, UNCLOSED_QUOTED_VALUE, DECIDE_CALL, run_harness, id="decide, a quoted value never closed"),
        pytest.param(UNREADABLE_QUESTION, NOT_UTF_8_RECORD, [MODULE, "BIL-001"], run_progress, id="progress, a record not in UTF-8"),
    ],
)
def test_listing_command__when_a_record_file_cannot_be_read__then_it_is_refused_naming_the_file_and_nothing_is_written(
    tmp_path, git_environ, record_file, content, arguments, run: HarnessRun
):
    project = harness_project(tmp_path, git_environ, memory_files())
    (project / MEMORY_FOLDER / record_file).write_bytes(content)

    refused = run_writing_nothing(project, git_environ, arguments, run=run)

    assert (refused.exit_code, refused.stdout) == (1, ""), refused
    assert all(named in refused.stderr for named in (record_file, "fix it by hand")), refused.stderr
    assert TRACEBACK not in refused.stderr, refused.stderr
