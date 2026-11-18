from pathlib import Path

import pytest

from control_plane.tests.control_plane_runs import MEMORY_FILES, MEMORY_FOLDER
from harness_control_plane.layout import ProjectLocations
from kit.tests.helm_kit_runs import (
    front_end_prerequisites,  # noqa: F401 - a fixture registers by being imported
    isolated_git_environ,
    make_repo,
)


@pytest.fixture
def git_environ(tmp_path: Path) -> dict[str, str]:
    home = tmp_path / "home"
    home.mkdir()
    return isolated_git_environ(home)


@pytest.fixture
def memory_project(tmp_path: Path, git_environ: dict[str, str]) -> ProjectLocations:
    workspace = tmp_path / "project"
    memory = make_repo(workspace / MEMORY_FOLDER, git_environ, MEMORY_FILES)
    return ProjectLocations(workspace_root=workspace, memory_dir=memory, state_dir=workspace / ".harness" / "state")
