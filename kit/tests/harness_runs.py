"""Runs the harness command as a project runs it, in a project laid out as install leaves one, and reads back everything
one run can change: its exit code and two streams, each memory file whose bytes changed, and each memory commit it made.

The expected outcomes are plain text under `pinned/`, captured once from the release this suite protects. Nothing here
writes them, so a later change can alter a pin only by a hand edit that shows in review.
"""

from __future__ import annotations

import json
import shutil
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from helm_kit.kit_tree import WIRING_TEMPLATE_PATH, WiringTemplate, parse_wiring_template
from kit.tests.helm_kit_runs import REPOSITORY_ROOT, make_repo

# The one place the interpreter that runs a project's harness scripts is named; a move of the launcher changes it here.
PROJECT_PYTHON: tuple[str, ...] = (sys.executable, "-S")
OWNER = "human:anna"
MEMORY_FOLDER = "helm-memory"
BUNDLE_FOLDERS = ("bin", "hooks")
DEFAULT_PROFILES = ("~/.claude",)
PROJECT_FILE = ".harness/project.json"


def copy_bundle(project: Path, folders: Sequence[str] = BUNDLE_FOLDERS) -> None:
    """This repository's own harness scripts as a project's `harness/`: each script finds its project from where it stands."""
    for folder in folders:
        shutil.copytree(REPOSITORY_ROOT / folder, project / "harness" / folder, ignore=shutil.ignore_patterns("__pycache__"))


def release_wiring_template() -> WiringTemplate:
    return parse_wiring_template((REPOSITORY_ROOT / WIRING_TEMPLATE_PATH).read_text(), WIRING_TEMPLATE_PATH)


def project_script(project: Path, script: str) -> list[str]:
    """A script of the project's harness copy started directly on the project interpreter, as the older tests start it."""
    return [*PROJECT_PYTHON, str(project / "harness" / "bin" / script)]


class HarnessLayout(BaseModel):
    """A project with this repository's `bin/` and `hooks/` as its `harness/`, its project file and a git memory."""

    model_config = ConfigDict(frozen=True)

    profiles: tuple[str, ...] = DEFAULT_PROFILES

    def build(self, root: Path, environ: Mapping[str, str], memory_files: Mapping[str, str]) -> Path:
        project = root.resolve() / "project"
        copy_bundle(project)
        settings: dict[str, object] = {"schema_version": 1, "owner": OWNER, "profiles": list(self.profiles)}
        (project / ".harness").mkdir()
        (project / PROJECT_FILE).write_text(json.dumps(settings))
        make_repo(project / MEMORY_FOLDER, environ, memory_files)
        return project
