"""Where a person or a sub-agent reads a record's bottom line, and where a missing one is reported: harness brief shows
it, harness status does not, and harness doctor warns about an open record without one.

Each rule is entered by the CLI in a project laid out as install leaves one, over a real git memory.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kit.tests.roadmap_runs import (
    MODULE,
    feature,
    harness_project,
    memory_files,
    question_file,
    roadmap,
    roadmap_text,
    run_harness,
)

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


def question(question_id: str, status: str = "open", extra: str = "") -> str:
    """A billing question in `status`, with `extra` front-matter lines."""
    return question_file(question_id, MODULE, "").replace("status: open\n", f"status: {status}\n{extra}")


def escalation(escalation_id: str, status: str) -> str:
    return (
        f"---\nid: {escalation_id}\nquestion: Q-{MODULE}-0002\ndesk: architecture\nmodules: [{MODULE}]\nblocking: [{MODULE}]\n"
        f"reason: adviser-conflict\nstatus: {status}\ndecision: null\n---\n# {escalation_id} · The advisers disagree\n"
    )


# Added to the shared memory, whose Q-billing-0001 (open) and OPS-001 (pending) have no bottom line either.
REPORT_FILES = {
    f"inbox/helm/Q-{MODULE}-0002.md": question(f"Q-{MODULE}-0002", "partial"),
    f"inbox/helm/processing/Q-{MODULE}-0003.md": question(f"Q-{MODULE}-0003", "partial", "lead_answer: D-CTO-0001\n"),
    f"archive/Q-{MODULE}-0004.md": question(f"Q-{MODULE}-0004", "answered"),
    f"inbox/helm/Q-{MODULE}-0005.md": question(f"Q-{MODULE}-0005", extra='bottom_line: "The count starts at the first invoice."\n'),
    f"inbox/helm/Q-{MODULE}-0006.md": question(f"Q-{MODULE}-0006", extra='bottom_line: ""\n'),
    f"inbox/helm/Q-{MODULE}-0007.md": question(f"Q-{MODULE}-0007", extra="bottom_line: 42\n"),
    "escalations/E-0001.md": escalation("E-0001", "open"),
    "escalations/E-0002.md": escalation("E-0002", "closed"),
    f"modules/{MODULE}/roadmap.json": roadmap_text(roadmap([
        feature("BIL-001", status="in_progress"), feature("BIL-002", priority=2, status="done"),
        feature("BIL-003", priority=3, status="retired"), feature("BIL-004", priority=4, bottom_line="Exports ship first."),
        feature("BIL-005", priority=5, status="blocked", bottom_line=""),
    ])),
}
# What each warning must carry: its start, exactly the ids it names, and the fix it names.
EXPECTED_WARNINGS = [
    (
        f"WARNING module {MODULE}: open questions", f"Q-{MODULE}-0001, Q-{MODULE}-0002, Q-{MODULE}-0006, Q-{MODULE}-0007",
        f'harness ask {MODULE} <Q-id> --question "<its text>" --bottom-line "…"',
    ),
    (f"WARNING module {MODULE}: held questions", f"Q-{MODULE}-0003", "Anna's verdict"),
    (f"WARNING module {MODULE}: features neither done nor retired", "BIL-001, BIL-005", f'harness feature {MODULE} <id> --bottom-line "…"'),
    ("WARNING module ops: features neither done nor retired", "OPS-001", 'harness feature ops <id> --bottom-line "…"'),
    ("WARNING open escalations", "E-0001", "Anna's decision"),
]
# memory_files() with every open record given a bottom line: the same memory as far as doctor's other checks go.
GIVEN_FILES = {
    f"inbox/helm/Q-{MODULE}-0001.md": question_file(f"Q-{MODULE}-0001", MODULE, "zone:security, owner-only").replace(
        "status: open\n", 'status: open\nbottom_line: "The count starts at the first invoice."\n'
    ),
    f"modules/{MODULE}/roadmap.json": roadmap_text(roadmap([
        feature("BIL-001", bottom_line="Invoices go out monthly."), feature("BIL-002", priority=2, bottom_line="Credit notes follow."),
    ])),
    "modules/ops/roadmap.json": roadmap_text(roadmap([
        feature("OPS-001", labels=["control-plane", "release"], bottom_line="The pane ships with the release."),
    ], "ops", "OPS")),
}


def bottom_line_warnings(stdout: str) -> list[str]:
    return [line for line in stdout.splitlines() if "no bottom line" in line]


def test_doctor__when_open_and_closed_records_lack_a_bottom_line__then_it_warns_about_exactly_the_open_ones(tmp_path, git_environ):
    project = harness_project(tmp_path, git_environ, memory_files(REPORT_FILES))

    checked = run_harness(project, git_environ, ["doctor"])

    warned = bottom_line_warnings(checked.stdout)
    assert len(warned) == len(EXPECTED_WARNINGS), checked.stdout
    for start, ids, fix in EXPECTED_WARNINGS:
        line = next((line for line in warned if line.startswith(start)), "")
        assert f": {ids};" in line and fix in line, warned
    held = next(line for line in warned if "held questions" in line)
    assert "harness ask" not in held, held


def test_doctor__when_open_records_lack_a_bottom_line__then_its_problem_count_and_exit_code_are_those_of_the_memory_with_them(
    tmp_path, git_environ
):
    lacking = harness_project(tmp_path / "lacking", git_environ, memory_files())
    given = harness_project(tmp_path / "given", git_environ, memory_files(GIVEN_FILES))

    without, with_them = (run_harness(project, git_environ, ["doctor"]) for project in (lacking, given))

    assert (without.exit_code, without.stdout.splitlines()[-1]) == (with_them.exit_code, with_them.stdout.splitlines()[-1]), (without, with_them)
    assert bottom_line_warnings(without.stdout) and not bottom_line_warnings(with_them.stdout), (without.stdout, with_them.stdout)
