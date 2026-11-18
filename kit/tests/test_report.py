"""What each command prints as it goes: a line per step with the fact the step established, and when colour is used.

The expected lines are written out by hand. The fixture's harness is a stand-in, so the facts that come from the
release's own files (the packages, the doctor's count) are what the stand-in answers; the others come from the project.
Every fact a cheap case can vary has a case whose value differs from every other case's, so a fact that is a constant
shows. Six are not varied here: the tools line, the python3 version, the codex link count, the control plane's port,
install's doctor count (it can only be 0) and the undo-notes count, which `test_install.py`'s undo case holds.
"""

from __future__ import annotations

import io
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from helm_kit.report import Report, report_for
from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import (
    INSTALL_OPTIONS,
    NEXT_RELEASE,
    STAND_IN_NODE_VERSION,
    THIRD_RELEASE,
    SyncRefused,
    TerminalStream,
    install,
    release_files,
    run_helm_kit,
    stand_on_release,
    tag_release,
)

PY = f"{sys.version_info.major}.{sys.version_info.minor}"
PANE_LINE_START = "✓ control plane ready; start it in the project with: harness web --port "
PANE_PORTS = range(18766, 18866)
THE_PORT = "<a port of the pane's range>"
# Three groups across two events, so a count of events, of groups and of one cannot agree.
THREE_HOOK_GROUPS = {
    "SessionStart": [
        {"hooks": [{"type": "command", "command": "echo one"}]},
        {"hooks": [{"type": "command", "command": "echo two"}]},
    ],
    "Stop": [{"hooks": [{"type": "command", "command": "echo three"}]}],
}
OTHER_INPUTS = (
    "--profile", "~/.claude-a", "--profile", "~/.claude-b", "--owner", "human:bob", "--scope", "project",
    "--memory-dir", "team-mem", "--module", "billing=BIL", "--codex",
)  # fmt: skip


def with_the_port_checked(lines: list[str]) -> list[str]:
    """The pane's port is whichever is free on the machine running the test: its line is checked, then made fixed."""
    checked = []
    for line in lines:
        if line.startswith(PANE_LINE_START):
            assert int(line.removeprefix(PANE_LINE_START)) in PANE_PORTS
            line = PANE_LINE_START + THE_PORT
        checked.append(line)
    return checked


def an_install_with_codex(host_project: Path, kit: Path, environ: dict[str, str], report: Report) -> list[str]:
    options = ["install", "--project", str(host_project), *INSTALL_OPTIONS, "--codex"]
    assert run_helm_kit(options, environ, kit, report=report).exit_code == 0
    return [
        f"✓ tools         git, python3 {PY}, uv, jq, node {STAND_IN_NODE_VERSION}, npm, gitleaks",
        "✓ release       v2026.01.01.1 cloned into harness/",
        "✓ project file  .harness/project.json: owner human:anna, profile ~/.claude-test",
        "✓ memory        helm-memory/ created",
        "✓ hooks         1 hook group(s) and the Helm plugin in .claude/settings.local.json",
        "✓ skills        use them as helm:<name>; registered in ~/.claude-test",
        "✓ packages      pane",
        "✓ front end     none: this release has no front end",
        "✓ codex         AGENTS.md and 0 skill link(s)",
        PANE_LINE_START + THE_PORT,
        "✓ doctor        0 problem(s)",
        "✓ record        .harness/install.json records v2026.01.01.1",
    ]


def an_install_with_other_inputs(host_project: Path, kit: Path, environ: dict[str, str], report: Report) -> list[str]:
    """Every input other than the first case's, and a release with another tag, so no fact can be a constant."""
    tag_release(kit, environ, release_files(hooks=THREE_HOOK_GROUPS), NEXT_RELEASE)
    options = ["install", "--project", str(host_project), *OTHER_INPUTS]
    assert run_helm_kit(options, environ, kit, report=report).exit_code == 0
    return [
        f"✓ tools         git, python3 {PY}, uv, jq, node {STAND_IN_NODE_VERSION}, npm, gitleaks",
        "✓ release       v2026.01.01.2 cloned into harness/",
        "✓ project file  .harness/project.json: owner human:bob, profile ~/.claude-a, ~/.claude-b",
        "✓ memory        team-mem/ created with modules billing",
        "✓ hooks         3 hook group(s) and the Helm plugin in .claude/settings.json",
        "✓ skills        use them as helm:<name>; registered in ~/.claude-a, ~/.claude-b",
        "✓ packages      pane",
        "✓ front end     none: this release has no front end",
        "✓ codex         AGENTS.md and 0 skill link(s)",
        PANE_LINE_START + THE_PORT,
        "✓ doctor        0 problem(s)",
        "✓ record        .harness/install.json records v2026.01.01.2",
    ]


def an_upgrade(host_project: Path, kit: Path, environ: dict[str, str], report: Report) -> list[str]:
    assert install(host_project, environ, kit, *INSTALL_OPTIONS).exit_code == 0
    tag_release(kit, environ, release_files(standard="# STANDARD 2\n"), NEXT_RELEASE)
    upgraded = run_helm_kit(["upgrade", "--project", str(host_project)], environ, kit, report=report)
    assert upgraded.exit_code == 0, upgraded.text
    return [
        f"✓ tools         git, python3 {PY}, uv, jq, node {STAND_IN_NODE_VERSION}, npm, gitleaks",
        "✓ release       v2026.01.01.2 checked out in harness/",
        "✓ hooks         1 hook group(s) and the Helm plugin in .claude/settings.local.json",
        "✓ skills        use them as helm:<name>; registered in ~/.claude-test",
        "✓ memory        STANDARD files as in v2026.01.01.2",
        "✓ packages      pane",
        "✓ front end     none: this release has no front end",
        PANE_LINE_START + THE_PORT,
        "✓ doctor        0 problem(s), 0 before",
    ]


def an_upgrade_from_a_release_with_problems(
    host_project: Path, kit: Path, environ: dict[str, str], report: Report
) -> list[str]:
    """The project stands on a release whose doctor reports 2, and moves to one whose doctor reports 1."""
    assert install(host_project, environ, kit, *INSTALL_OPTIONS).exit_code == 0
    stand_on_release(host_project, kit, environ, release_files(doctor_problems=2), NEXT_RELEASE)
    tag_release(kit, environ, release_files(doctor_problems=1, standard="# STANDARD 3\n"), THIRD_RELEASE)
    upgraded = run_helm_kit(["upgrade", "--project", str(host_project)], environ, kit, report=report)
    assert upgraded.exit_code == 0, upgraded.text
    return [
        f"✓ tools         git, python3 {PY}, uv, jq, node {STAND_IN_NODE_VERSION}, npm, gitleaks",
        "✓ release       v2026.01.01.3 checked out in harness/",
        "✓ hooks         1 hook group(s) and the Helm plugin in .claude/settings.local.json",
        "✓ skills        use them as helm:<name>; registered in ~/.claude-test",
        "✓ memory        STANDARD files as in v2026.01.01.3",
        "✓ packages      pane",
        "✓ front end     none: this release has no front end",
        PANE_LINE_START + THE_PORT,
        "✓ doctor        1 problem(s), 2 before",
    ]


@pytest.mark.parametrize(
    "case",
    [an_install_with_codex, an_install_with_other_inputs, an_upgrade, an_upgrade_from_a_release_with_problems],
    ids=["install with --codex", "install with other inputs", "upgrade", "upgrade from a release with problems"],
)
def test_command__when_its_steps_run__then_each_prints_the_fact_it_established(
    host_project, released_kit, install_environ, case: Callable[..., list[str]]
):
    shown = io.StringIO()
    expected = case(host_project, released_kit, install_environ, Report(shown))
    assert with_the_port_checked(shown.getvalue().splitlines()) == expected


@pytest.mark.parametrize(
    ("stream", "extra", "expected"),
    [
        (TerminalStream, {}, "  release …\r\x1b[K\x1b[32m✓\x1b[0m release       x\n"),
        (TerminalStream, {"NO_COLOR": "1"}, "  release …\r\x1b[K✓ release       x\n"),
        (TerminalStream, {"NO_COLOR": ""}, "  release …\r\x1b[K\x1b[32m✓\x1b[0m release       x\n"),
        (io.StringIO, {}, "✓ release       x\n"),
    ],
    ids=["a terminal", "a terminal with NO_COLOR", "a terminal with NO_COLOR empty", "a pipe"],
)
def test_report__when_a_person_may_be_reading__then_the_running_label_is_for_a_terminal_and_colour_only_without_no_color(
    stream, extra, expected
):
    written = stream()
    report = report_for(written, extra)
    report.started("release")
    report.established("release", "x")
    assert written.getvalue() == expected


def test_report__when_a_fact_is_not_good_news__then_its_mark_is_a_yellow_bang_and_no_green_tick():
    written = TerminalStream()
    report_for(written, {}).cautioned("control plane", "cannot serve, as before the upgrade: x")
    assert written.getvalue() == "\r\x1b[K\x1b[33m!\x1b[0m control plane cannot serve, as before the upgrade: x\n"


def test_report__when_there_is_no_stdout__then_it_says_nothing_and_does_not_fail():
    """A closed standard output is `None`, and `terminal_question()` already counts it as no terminal."""
    report = report_for(None, {})
    report.started("release")
    report.established("release", "x")
    report.failed("release", "y")
    report.cautioned("release", "z")
    report.undone("w")


class SyncRaisesWithNoMessage(ToolRunner):
    """Every tool runs for real but `uv sync`, which raises an exception that has no message."""

    def run(self, command: Sequence[str], *arguments: object, **options: object) -> CommandResult:
        if tuple(str(word) for word in command[:2]) == ("uv", "sync"):
            raise RuntimeError
        return super().run(command, *arguments, **options)


def a_doctor_that_reports_a_problem(environ: dict[str, str]):
    return (
        None,
        ["✗ doctor        harness doctor reports 1 problem(s)", "↩ undo          everything install wrote is removed"],
        "install failed: step 'doctor' failed: harness doctor reports 1 problem(s)\n",
    )


def a_step_that_raises_with_no_message(environ: dict[str, str]):
    return (
        SyncRaisesWithNoMessage(dict(environ)),
        ["✗ packages      RuntimeError", "↩ undo          everything install wrote is removed"],
        "install failed: step 'packages' failed: RuntimeError\n",
    )


@pytest.mark.parametrize(
    "case",
    [a_doctor_that_reports_a_problem, a_step_that_raises_with_no_message],
    ids=["doctor reports a problem", "an exception with no message"],
)
def test_install__when_a_step_fails__then_its_line_and_the_undo_s_line_come_before_the_closing_lines(
    host_project, released_kit, install_environ, case
):
    tag_release(released_kit, install_environ, release_files(doctor_problems=1), NEXT_RELEASE)
    runner, expected_lines, expected_start = case(install_environ)
    shown = io.StringIO()
    options = ["install", "--project", str(host_project), *INSTALL_OPTIONS]
    outcome = run_helm_kit(options, install_environ, released_kit, runner=runner, report=Report(shown))
    assert outcome.exit_code == 1, outcome.text
    assert shown.getvalue().splitlines()[-2:] == expected_lines
    assert outcome.text.startswith(f"{expected_start}{host_project} is as it was before the install")


def test_install__when_a_failure_runs_to_several_lines__then_its_step_line_carries_the_first_and_the_closing_lines_all(
    host_project, released_kit, install_environ
):
    options = ["install", "--project", str(host_project), *INSTALL_OPTIONS]
    shown = io.StringIO()
    runner = SyncRefused(install_environ)
    outcome = run_helm_kit(options, install_environ, released_kit, runner=runner, report=Report(shown))
    assert outcome.exit_code == 1, outcome.text
    step_lines = [line for line in shown.getvalue().splitlines() if line.startswith("✗ packages")]
    assert len(step_lines) == 1
    assert step_lines[0].startswith("✗ packages      uv sync --locked failed in ")
    assert step_lines[0].endswith("Update `uv` by running `uv self update`")
    assert [line for line in shown.getvalue().splitlines() if line.startswith("- ")] == []
    assert "\n- this uv is outside the versions the release accepts" in outcome.text
