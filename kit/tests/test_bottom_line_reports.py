"""Where a person or a sub-agent reads a record's bottom line, and where a missing one is reported: harness brief shows
it, harness status does not, and harness doctor warns about an open record without one.

Each rule is entered by the CLI in a project laid out as install leaves one, over a real git memory.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kit.tests.roadmap_runs import MODULE, harness_project, memory_files, run_harness

GIVEN = 'Invoices go out monthly: "net 30" applies.\n  #2 of 3 \\ checked.'
FOLDED = 'Invoices go out monthly: "net 30" applies. #2 of 3 \\ checked.'  # GIVEN on one line, written by hand
ASK_CALL = ["ask", MODULE, "--question", "Which currency do invoices use?", "--priority", "P2", "--category", "domain", "--bottom-line", GIVEN]
ASKED = f"Q-{MODULE}-0002"  # memory_files() holds Q-billing-0001, an older question with no bottom line


@pytest.fixture
def asked_project(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    project = harness_project(tmp_path, git_environ, memory_files())
    asked = run_harness(project, git_environ, ASK_CALL)
    assert asked.exit_code == 0, asked
    return project


def test_brief__when_one_open_question_has_a_bottom_line_and_an_older_one_has_none__then_it_shows_it_under_that_question_only(
    asked_project, git_environ
):
    briefed = run_harness(asked_project, git_environ, ["brief", MODULE])

    lines = briefed.stdout.splitlines()
    with_one = next(index for index, line in enumerate(lines) if line.startswith(f"- {ASKED} "))
    without_one = next(index for index, line in enumerate(lines) if line.startswith(f"- Q-{MODULE}-0001 "))
    assert lines[with_one + 1] == f"  Bottom line: {FOLDED}", briefed.stdout
    assert not lines[without_one + 1].startswith("  Bottom line:"), briefed.stdout


def test_status__when_an_open_question_has_a_bottom_line__then_it_does_not_show_it(asked_project, git_environ):
    shown = run_harness(asked_project, git_environ, ["status", MODULE])

    assert shown.exit_code == 0, shown
    assert ASKED in shown.stdout and "Bottom line" not in shown.stdout and "net 30" not in shown.stdout, shown.stdout
