"""Lays out a project the way install leaves one, with a memory repo whose module can take questions, for the two
commands that bind an owner's answer to the id he was shown: the relay check and `harness decide`.

This repository's `bin/` and `hooks/` are copied in as the project's `harness/`, since each script reads the project
file from where its own copy stands.
"""

from __future__ import annotations

import json
import shutil
import sys
from collections.abc import Mapping
from pathlib import Path

from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import REPOSITORY_ROOT, make_repo

OWNER = "human:anna"
MODULE = "billing"
MEMORY_FOLDER = "helm-memory"
PROFILE_FOLDER = "profile"
COPIED_FOLDERS = ("bin", "hooks")
EMPTY_ROADMAP = {"module": MODULE, "iterations": [], "features": []}


def laid_out_project(tmp_path: Path, environ: Mapping[str, str]) -> Path:
    """The project at `<tmp>/project`, its one Claude profile at `<tmp>/profile`, named by absolute path."""
    root = tmp_path.resolve()
    project = root / "project"
    for folder in COPIED_FOLDERS:
        shutil.copytree(REPOSITORY_ROOT / folder, project / "harness" / folder, ignore=shutil.ignore_patterns("__pycache__"))
    settings = {"schema_version": 1, "owner": OWNER, "profiles": [str(root / PROFILE_FOLDER)]}
    (project / ".harness").mkdir()
    (project / ".harness" / "project.json").write_text(json.dumps(settings))
    module_files = {f"modules/{MODULE}/dossier.md": f"# {MODULE}\n", f"modules/{MODULE}/roadmap.json": json.dumps(EMPTY_ROADMAP)}
    make_repo(project / MEMORY_FOLDER, environ, module_files)
    return project


def run_project_script(project: Path, environ: Mapping[str, str], script: str, arguments: list[str]) -> CommandResult:
    """A script of the project's harness copy, run as Helm runs it: from the project, by its installed path, on the bare
    interpreter, so a third-party import in `bin/` fails here as it fails in a project."""
    return ToolRunner(dict(environ)).run([sys.executable, "-S", str(project / "harness" / "bin" / script), *arguments], cwd=project)
