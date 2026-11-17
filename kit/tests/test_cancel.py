"""A cancelled command says what is true of what it left, and Ctrl-D at a question is a cancel too.

Each command writes differently, so what is true after a cancel differs: an install is undone whole, a release leaves
no tag or all of it, an uninstall has no undo. The sentences are written out by hand, one per case. A cancel that
lands after a command's last step must not be possible, because the command has finished and nothing can be undone.
"""

from __future__ import annotations

import io
import os
import signal
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from helm_kit.report import Report
from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import (
    FIRST_RELEASE,
    INSTALL_OPTIONS,
    NEXT_RELEASE,
    CommandOutcome,
    InterruptedAt,
    TerminalStream,
    commit_of,
    git_lines,
    make_repo,
    project_files,
    release_files,
    run_helm_kit,
    tag_release,
)

INSTALL_CANCELLED = "the install was cancelled; the project is as it was before it"
UNINSTALL_CANCELLED = (
    "the uninstall was cancelled part-way, and uninstall has no undo: what it removed stays removed; run it again, "
    "and if it refuses, delete what is left of harness/ and .harness/ by hand"
)
RELEASE_CANCELLED = (
    "the release was cancelled; it writes only the tag, so either no tag was written or all of it was: "
    "git tag --points-at HEAD shows which"
)
UPGRADE_CANCELLED = (
    "the upgrade was cancelled; harness/, the settings file and the memory's files are back as they were, but the "
    "memory's history may keep the commits the upgrade and its undo made"
)
ROLLBACK_CANCELLED = (
    "the rollback was cancelled; harness/, the settings file and the memory's files are back as they were, but the "
    "memory's history may keep the commits the rollback and its undo made"
)
CANCELLED_STEP_LINE = "✗ packages      cancelled"
UNDO_LINE = "↩ undo          everything install wrote is removed"
CHECKOUT_REFUSED = CommandResult(128, "", "fatal: unable to write new index file\n")
Case = tuple[CommandOutcome, str, object, object]


def install_cancelled_at_its_sync(request) -> Case:
    project = request.getfixturevalue("host_project")
    environ = request.getfixturevalue("install_environ")
    before = project_files(project)
    shown = io.StringIO()
    runner = InterruptedAt(environ, ("uv", "sync"))
    outcome = run_helm_kit(
        ["install", "--project", str(project), *INSTALL_OPTIONS],
        environ,
        request.getfixturevalue("released_kit"),
        runner=runner,
        report=Report(shown),
    )
    assert runner.interrupted
    assert shown.getvalue().splitlines()[-2:] == [CANCELLED_STEP_LINE, UNDO_LINE]
    return outcome, INSTALL_CANCELLED, before, project_files(project)


class SigintDuringUndo(InterruptedAt):
    """The cancel, then a second Ctrl-C at the undo's first tool call, which then runs for real."""

    second_sent = False

    def run(self, command, *arguments, **options):
        if self.interrupted and not self.second_sent:
            self.second_sent = True
            os.kill(os.getpid(), signal.SIGINT)
        return super().run(command, *arguments, **options)


def install_cancelled_twice(request) -> Case:
    project = request.getfixturevalue("host_project")
    environ = request.getfixturevalue("install_environ")
    before = project_files(project)
    handler_before = signal.getsignal(signal.SIGINT)
    runner = SigintDuringUndo(environ, ("uv", "sync"))
    outcome = run_helm_kit(
        ["install", "--project", str(project), *INSTALL_OPTIONS],
        environ,
        request.getfixturevalue("released_kit"),
        runner=runner,
    )
    assert runner.second_sent
    assert signal.getsignal(signal.SIGINT) is handler_before
    return outcome, INSTALL_CANCELLED, before, project_files(project)


def install_at_a_question_that_gets_ctrl_d(request) -> Case:
    folder = request.getfixturevalue("tmp_path") / "empty"
    folder.mkdir()
    monkeypatch = request.getfixturevalue("monkeypatch")
    monkeypatch.setattr(sys, "stdin", TerminalStream(""))
    monkeypatch.setattr(sys, "stdout", TerminalStream())
    outcome = run_helm_kit(
        ["install", "--project", str(folder)],
        request.getfixturevalue("git_environ"),
        request.getfixturevalue("committed_repo"),
    )
    monkeypatch.undo()
    return outcome, INSTALL_CANCELLED, {}, project_files(folder)


def uninstall_cancelled_part_way(request) -> Case:
    project = request.getfixturevalue("installed_host_project")
    environ = request.getfixturevalue("install_environ")
    # The settings file is the first thing uninstall removes, so its absence makes "part-way" a checked fact.
    assert (project / ".claude" / "settings.local.json").is_file()
    # The first two ask whether harness/ is a repository of its own and where the host's exclude file is; the third
    # comes after the settings file was removed.
    runner = InterruptedAt(environ, ("rev-parse", "--show-toplevel"), occurrence=3)
    outcome = run_helm_kit(
        ["uninstall", "--project", str(project)], environ, request.getfixturevalue("released_kit"), runner=runner
    )
    assert runner.interrupted
    left = (
        (project / "harness").is_dir(),
        (project / ".harness" / "install.json").is_file(),
        (project / ".claude" / "settings.local.json").exists(),
    )
    return outcome, UNINSTALL_CANCELLED, (True, True, False), left


def release_cancelled_before_the_tag(request) -> Case:
    repo = request.getfixturevalue("committed_repo")
    environ = request.getfixturevalue("git_environ")
    runner = InterruptedAt(environ, ("tag", "-a"))
    outcome = run_helm_kit(["release"], environ, repo, runner=runner)
    assert runner.interrupted
    return outcome, RELEASE_CANCELLED, [], git_lines(repo, environ, "tag", "--list")


class CheckoutRefusedInTheUndo(InterruptedAt):
    """The cancel, then git refuses the undo's checkout, as it does when it cannot write the index."""

    def run(self, command, *arguments, **options):
        if self.interrupted and "checkout" in command:
            return CHECKOUT_REFUSED
        return super().run(command, *arguments, **options)


def upgrade_cancelled_and_its_undo_cannot_check_out(request) -> Case:
    project = request.getfixturevalue("installed_host_project")
    environ = request.getfixturevalue("install_environ")
    kit = request.getfixturevalue("released_kit")
    first = commit_of(kit, environ, FIRST_RELEASE)
    tag_release(kit, environ, release_files(standard="# STANDARD 2\n"), NEXT_RELEASE)
    runner = CheckoutRefusedInTheUndo(environ, ("uv", "sync"))
    outcome = run_helm_kit(["upgrade", "--project", str(project)], environ, kit, runner=runner)
    assert runner.interrupted
    expected = (
        "the upgrade was cancelled, and its undo could not put everything back:\n"
        "while undoing: step 'release' failed: git -c advice.detachedHead=false checkout --quiet --detach "
        f"{first} failed in {project / 'harness'}: fatal: unable to write new index file"
    )
    # The undo could not move harness/ back, so it stays at the release the upgrade moved it to.
    return outcome, expected, commit_of(kit, environ, NEXT_RELEASE), git_lines(project / "harness", environ, "rev-parse", "HEAD")[0]


def cancelled_at_the_memory_commit(request, argv: list[str], sentence: str) -> Case:
    """The forward step staged the release's STANDARD files and was stopped before its commit; the undo writes the old
    files back, so the index equals HEAD and the undo must not try to commit."""
    project = request.getfixturevalue("installed_host_project")
    environ = request.getfixturevalue("install_environ")
    memory = project / "helm-memory"

    def memory_state() -> tuple[list[str], list[str], str]:
        return (
            git_lines(memory, environ, "log", "--format=%s"),
            git_lines(memory, environ, "status", "--porcelain"),
            (memory / "STANDARD.md").read_text(),
        )

    before = memory_state()
    runner = InterruptedAt(environ, ("commit", "--no-verify"))
    outcome = run_helm_kit(argv, environ, request.getfixturevalue("released_kit"), runner=runner)
    assert runner.interrupted
    return outcome, sentence, (before[0], [], before[2]), memory_state()


def upgrade_cancelled_at_the_memory_commit(request) -> Case:
    argv, _ = upgrade_to_a_new_release(request)
    return cancelled_at_the_memory_commit(request, argv, UPGRADE_CANCELLED)


def rollback_cancelled_at_the_memory_commit(request) -> Case:
    argv, _ = rollback_after_an_upgrade(request)
    return cancelled_at_the_memory_commit(request, argv, ROLLBACK_CANCELLED)


CASES: list[Callable[..., Case]] = [
    install_cancelled_at_its_sync,
    install_cancelled_twice,
    install_at_a_question_that_gets_ctrl_d,
    uninstall_cancelled_part_way,
    release_cancelled_before_the_tag,
    upgrade_cancelled_and_its_undo_cannot_check_out,
    upgrade_cancelled_at_the_memory_commit,
    rollback_cancelled_at_the_memory_commit,
]


@pytest.mark.parametrize("case", CASES, ids=[case.__name__ for case in CASES])
def test_command__when_cancelled__then_it_says_what_it_left(case, request):
    outcome, sentence, expected_state, state = case(request)
    assert (outcome.exit_code, outcome.text) == (1, sentence)
    assert state == expected_state


class RecordedTools(ToolRunner):
    """Every tool call is counted, so a test can say how many had been made when a line was printed."""

    calls = 0

    def run(self, command, *arguments, **options):
        self.calls += 1
        return super().run(command, *arguments, **options)


class CountedReport(Report):
    """A Report that notes how many tool calls the runner had made when each step line was printed."""

    def __init__(self, tools: RecordedTools) -> None:
        super().__init__()
        self.tools = tools
        self.calls_at_the_last_step_line = 0

    def established(self, label: str, fact: str) -> None:
        self.calls_at_the_last_step_line = self.tools.calls

    cautioned = established


def install_new(request) -> tuple[list[str], Path]:
    project = request.getfixturevalue("host_project")
    return ["install", "--project", str(project), *INSTALL_OPTIONS], request.getfixturevalue("released_kit")


def install_onto_an_existing_memory(request) -> tuple[list[str], Path]:
    project = request.getfixturevalue("host_project")
    make_repo(project / "helm-memory", request.getfixturevalue("install_environ"), {"notes.md": "owner notes\n"})
    return ["install", "--project", str(project), *INSTALL_OPTIONS], request.getfixturevalue("released_kit")


def upgrade_to_a_new_release(request) -> tuple[list[str], Path]:
    project = request.getfixturevalue("installed_host_project")
    kit = request.getfixturevalue("released_kit")
    environ = request.getfixturevalue("install_environ")
    tag_release(kit, environ, release_files(standard="# STANDARD 2\n"), NEXT_RELEASE)
    return ["upgrade", "--project", str(project)], kit


def rollback_after_an_upgrade(request) -> tuple[list[str], Path]:
    argv, kit = upgrade_to_a_new_release(request)
    environ = request.getfixturevalue("install_environ")
    assert run_helm_kit(argv, environ, kit).exit_code == 0
    return ["rollback", *argv[1:]], kit


MOVES = [install_new, install_onto_an_existing_memory, upgrade_to_a_new_release, rollback_after_an_upgrade]


@pytest.mark.parametrize("setup", MOVES, ids=[setup.__name__ for setup in MOVES])
def test_command__when_it_writes__then_its_last_tool_call_is_made_inside_a_step(setup, request):
    argv, kit = setup(request)
    environ = request.getfixturevalue("install_environ")
    tools = RecordedTools(dict(environ))
    report = CountedReport(tools)
    outcome = run_helm_kit(argv, environ, kit, runner=tools, report=report)
    assert outcome.exit_code == 0, outcome.text
    assert tools.calls == report.calls_at_the_last_step_line
