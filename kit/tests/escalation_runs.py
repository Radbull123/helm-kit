"""Lays out a project the way install leaves one, with a memory repo whose module can take questions, for the two
commands that bind an owner's answer to the id he was shown: the relay check and `harness decide`.

This repository's `bin/` and `hooks/` are copied in as the project's `harness/`, since each script reads the project
file from where its own copy stands.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.harness_runs import MEMORY_FOLDER, OWNER, HarnessLayout, project_script  # noqa: F401 - the first two are imported from here

MODULE = "billing"
PROFILE_FOLDER = "profile"
EMPTY_ROADMAP = {"module": MODULE, "iterations": [], "features": []}


def laid_out_project(tmp_path: Path, environ: Mapping[str, str]) -> Path:
    """The project at `<tmp>/project`, its one Claude profile at `<tmp>/profile`, named by absolute path."""
    root = tmp_path.resolve()
    module_files = {f"modules/{MODULE}/dossier.md": f"# {MODULE}\n", f"modules/{MODULE}/roadmap.json": json.dumps(EMPTY_ROADMAP)}
    return HarnessLayout(profiles=(str(root / PROFILE_FOLDER),)).build(root, environ, module_files)


def run_project_script(project: Path, environ: Mapping[str, str], script: str, arguments: list[str]) -> CommandResult:
    """A script of the project's harness copy, run as Helm runs it: from the project, by its installed path, on the bare
    interpreter, so a third-party import in `bin/` fails here as it fails in a project."""
    return ToolRunner(dict(environ)).run([*project_script(project, script), *arguments], cwd=project)
