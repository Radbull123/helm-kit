"""Parse one helm-kit command and run it; refuse inside a Claude Code session."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import assert_never

from helm_kit.command_line import GivenFlags, complete, parse
from helm_kit.commands import (
    Ask,
    InstallCommand,
    ReleaseCommand,
    RollbackCommand,
    StatusCommand,
    UninstallCommand,
    UpgradeCommand,
)
from helm_kit.installer import Cancelled, Installer
from helm_kit.kit_repo import CHECKOUT_ROOT, KitRepo
from helm_kit.outcome import Refused, Result, StepFailed, failed, refused, refused_because
from helm_kit.preflight import kit_checkout_refusals
from helm_kit.release import ReleaseTagger
from helm_kit.report import Report, report_for
from helm_kit.runner import Runner, ToolRunner

SESSION_MARKER_ENV = "CLAUDECODE"
# Ctrl-C used to restore the tree correctly and then re-raise into a traceback, so a cancelled run looked like a
# crash. What a cancel leaves differs by command -- an install is undone whole, a release leaves no tag or all of it,
# an uninstall has no undo -- so each command says what is true of its own.
UPGRADE_UNDONE = (
    "the {command} was cancelled; harness/, the settings file and the memory's files are back as they were, but the "
    "memory's history may keep the commits the {command} and its undo made"
)
# A cancel whose undo could not put something back says what instead of the sentence that claims all is back.
CANCELLED_UNDO_INCOMPLETE = "the {command} was cancelled, and its undo could not put everything back:"
CANCELLED_BY_COMMAND = {
    "release": (
        "the release was cancelled; it writes only the tag, so either no tag was written or all of it was: "
        "git tag --points-at HEAD shows which"
    ),
    "install": "the install was cancelled; the project is as it was before it",
    "upgrade": UPGRADE_UNDONE.format(command="upgrade"),
    "rollback": UPGRADE_UNDONE.format(command="rollback"),
    "uninstall": (
        "the uninstall was cancelled part-way, and uninstall has no undo: what it removed stays removed; run it "
        "again, and if it refuses, delete what is left of harness/ and .harness/ by hand"
    ),
    "status": "status was cancelled; it writes nothing",
}
SESSION_MARKER_VALUE = "1"
# Uninstall reads no release: it removes what the install record lists, so it runs from a copy that is not a clone.
COMMANDS_WITHOUT_A_KIT = ("uninstall",)


def main(
    argv: Sequence[str],
    environ: Mapping[str, str] | None = None,
    runner: Runner | None = None,
    kit_root: Path | None = None,
    out: Callable[[str], object] = print,
    report: Report | None = None,
) -> int:
    environment = os.environ if environ is None else environ
    flags = parse(argv)
    try:
        outcome = run_command(
            flags, environment, runner or ToolRunner(environment), kit_root or CHECKOUT_ROOT, report
        )
    except StepFailed as error:
        outcome = failed(f"helm-kit stopped: {error}")
    except (KeyboardInterrupt, EOFError) as stop:  # EOFError is what `input()` raises on Ctrl-D at a question
        notes = stop.undo_notes if isinstance(stop, Cancelled) else []
        outcome = (
            failed(CANCELLED_UNDO_INCOMPLETE.format(command=flags.command), *notes)
            if notes
            else failed(CANCELLED_BY_COMMAND[flags.command])
        )
    for line in outcome.lines:
        out(line)
    return outcome.exit_code


def run_command(
    flags: GivenFlags,
    environ: Mapping[str, str],
    runner: Runner,
    kit_root: Path,
    report: Report | None = None,
) -> Result:
    if environ.get(SESSION_MARKER_ENV) == SESSION_MARKER_VALUE:
        return refused_because(
            "helm-kit does not run inside a Claude Code session; its owner runs it in their own terminal"
        )
    refusals = kit_checkout_refusals(kit_root)
    if refusals and flags.command not in COMMANDS_WITHOUT_A_KIT:
        return refused(refusals)
    try:
        command = complete(flags, terminal_question(), environ)
    except Refused as stop:
        return refused(stop.refusals)
    kit = KitRepo(kit_root, runner)

    def installer() -> Installer:
        return Installer(kit, runner, environ, report=report)

    match command:
        case ReleaseCommand():
            return ReleaseTagger(kit).release()
        case InstallCommand():
            return installer().install(command)
        case UpgradeCommand():
            return installer().upgrade(command)
        case RollbackCommand():
            return installer().rollback(command.project)
        case UninstallCommand():
            return installer().uninstall(command.project)
        case StatusCommand():
            return installer().status(command.project)
        case _:
            assert_never(command)


def terminal_question() -> Ask | None:
    """Asking needs a terminal on both sides; a piped run is answered by flags, by defaults, or not at all.

    A closed stream is `None`, not a pipe, and is no terminal either.
    """
    streams = (sys.stdin, sys.stdout)
    return input if all(stream is not None and stream.isatty() for stream in streams) else None


def console_main() -> int:
    """The installed `helm-kit` command: what the repository's own launcher does, with no repository around it.

    `./helm-kit` re-executes on the repository's pinned interpreter and puts `kit/` on `sys.path` before it can
    import anything. An installed console script needs neither: the interpreter is the one the tool was installed
    with, and the package is already importable. What it does need is what the launcher also does -- start `main`
    with the real argv and a Report that colours for a person at a terminal -- so that an install and a clone behave
    the same way.
    """
    return main(sys.argv[1:], report=report_for(sys.stdout, os.environ))
