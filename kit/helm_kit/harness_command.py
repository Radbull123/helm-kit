"""`harness`, typed anywhere inside an installed project, runs that project's own harness command.

It starts on every `harness` call, so it loads no library: standard library and two small modules of this package
only. A project's own copy is the only harness that knows that project, so this finds the project and hands over to
that copy, and never looks further up for another one when the nearest cannot run.
"""

from __future__ import annotations

import os
import shlex
import signal
import sys
from collections.abc import Sequence
from pathlib import Path

from helm_kit.outcome import EXIT_REFUSED
from helm_kit.project_layout import HARNESS_COMMAND_PATH, HARNESS_FOLDER, INSTALL_RECORD_PATH

NOT_IN_A_PROJECT = (
    "harness: no installed project contains {folder}; install Helm into a project with: "
    "helm-kit install --project <project>, or run harness inside an installed project"
)
CANNOT_RUN = (
    "harness: {command} is missing or cannot be run, although {project} is an installed project; "
    "put it back with: git -C {harness} checkout -- {path}"
)
NO_CURRENT_FOLDER = (
    "harness: the current folder no longer exists, so there is no project to look for; "
    "change to a folder that exists and run harness again"
)


def project_containing(folder: Path) -> Path | None:
    """`folder` or its nearest parent holding the kit's own install record; a project whose record was deleted is
    none, and a folder between holding only a project file does not count.

    A folder whose record cannot be looked for (its `.harness/` cannot be searched) ends the walk with none: it cannot
    be shown to hold no project, so the project above it must not run in its place.
    """
    for path in (folder, *folder.parents):
        try:
            if (path / INSTALL_RECORD_PATH).is_file():
                return path
        except OSError:
            return None
    return None


def main(arguments: Sequence[str] | None = None) -> int:
    arguments = sys.argv[1:] if arguments is None else arguments
    try:
        folder = Path.cwd()
    except OSError:
        print(NO_CURRENT_FOLDER, file=sys.stderr)
        return EXIT_REFUSED
    project = project_containing(folder)
    if project is None:
        print(NOT_IN_A_PROJECT.format(folder=folder), file=sys.stderr)
        return EXIT_REFUSED
    command = project / HARNESS_FOLDER / HARNESS_COMMAND_PATH
    # Python starts with SIGPIPE ignored and exec passes that on; the project's tool should end on a closed pipe
    # (`harness status | head`) as any command does.
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    try:
        os.execv(command, [str(command), *arguments])
    except OSError:  # missing, not executable, a directory, empty or a bad shebang: execv reports every one
        harness = shlex.quote(str(project / HARNESS_FOLDER))
        print(
            CANNOT_RUN.format(command=command, project=project, harness=harness, path=HARNESS_COMMAND_PATH),
            file=sys.stderr,
        )
        return EXIT_REFUSED


if __name__ == "__main__":
    sys.exit(main())
