"""The harness command's launcher, started as a real process in a project laid out as install leaves one.

What it decides happens before any Python module is read: which interpreter runs the command. `python3` on PATH is a
script here that fails the way a Python without pydantic does and records that it was started.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

import pytest

from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import EXECUTABLE_MODE
from kit.tests.hook_runs import (
    dangling_environment,
    environment_folder,
    environment_missing,
    environment_python,
    give_environment,
    python3_first_on_path,
)
from kit.tests.roadmap_runs import MODULE, harness_project, memory_files, run_writing_nothing

LAUNCHER = Path("harness") / "bin" / "harness"
PATH_PYTHON_STARTS = "python3-started"
# What a `python3` without pydantic does when anything asks it to run the harness.
PYTHON3_WITHOUT_PYDANTIC = (
    "#!/bin/sh\n"
    f': > "$(dirname "$0")/{PATH_PYTHON_STARTS}"\n'
    "echo \"ModuleNotFoundError: No module named 'pydantic'\" >&2\n"
    "exit 1\n"
)
NO_FEATURE_IN_FLIGHT = f"no feature of {MODULE} is in_progress or blocked"
WRITE_CALL = ["feature", MODULE, "BIL-001", "--label", "control-plane"]
# Stands for Docker: it prints what it was handed, so `harness web` handing over to compose shows on stdout.
DOCKER_SAYS_ITS_CALL = "#!/bin/sh\nprintf 'docker %s\\n' \"$*\"\n"
COMPOSE_CALLED = "docker compose --project-name"
# A CDPATH entry makes `cd` print the folder it changed to, which a relative start then reads as part of a path.
CDPATH_SET = {"CDPATH": "."}
# A sh whose echo reads escapes would print the `\f` in it as a form feed, so the refusal would name another path.
BACKSLASH_FOLDER = "back\\folder"


def run_launcher(project: Path, environ: Mapping[str, str], arguments: list[str]) -> CommandResult:
    """Started by its path relative to the project, as from a shell in the project folder."""
    return ToolRunner(dict(environ)).run([str(LAUNCHER), *arguments], cwd=project)


def stand_in_docker_first_on_path(folder: Path, environ: Mapping[str, str]) -> dict[str, str]:
    """`environ` with a `docker` that only prints its call first on its PATH, so no test starts a real stack."""
    folder.mkdir()
    docker = folder / "docker"
    docker.write_text(DOCKER_SAYS_ITS_CALL)
    docker.chmod(EXECUTABLE_MODE)
    return {**environ, "PATH": os.pathsep.join([str(folder), environ["PATH"]])}


@pytest.mark.parametrize(
    ("arguments", "shell_variables", "printed"),
    [
        (["status", MODULE], {}, "BIL-001"),
        (["progress", MODULE], {}, NO_FEATURE_IN_FLIGHT),
        (["status", MODULE], CDPATH_SET, "BIL-001"),
        (["web"], {}, COMPOSE_CALLED),
    ],
    ids=["status", "progress", "status with CDPATH set", "web"],
)
def test_harness_command__when_python3_on_path_cannot_import_pydantic__then_it_runs_on_the_harness_environment(
    tmp_path, git_environ, arguments, shell_variables, printed
):
    project = harness_project(tmp_path / "my folder", git_environ, memory_files())
    give_environment(project)
    first_on_path = tmp_path / "first-on-path"
    path_python3 = python3_first_on_path(first_on_path, PYTHON3_WITHOUT_PYDANTIC, {**git_environ, **shell_variables})
    environ = stand_in_docker_first_on_path(tmp_path / "stand-in-docker", path_python3)

    ran = run_launcher(project, environ, arguments)

    assert ran.exit_code == 0, ran
    assert printed in ran.stdout
    assert not (first_on_path / PATH_PYTHON_STARTS).exists()


@pytest.mark.parametrize("arguments", [WRITE_CALL, ["web"]], ids=["a write", "web"])
@pytest.mark.parametrize(
    "spoil",
    [environment_missing, dangling_environment, environment_folder],
    ids=["missing", "a dangling link", "a folder"],
)
def test_harness_command__when_harness_venv_cannot_start__then_it_refuses_naming_helm_kit_upgrade_and_writes_nothing(
    tmp_path, git_environ, spoil, arguments
):
    project = harness_project(tmp_path / BACKSLASH_FOLDER, git_environ, memory_files())
    spoil(project)

    environ = stand_in_docker_first_on_path(tmp_path / "stand-in-docker", git_environ)

    ran = run_writing_nothing(project, environ, arguments, run=run_launcher)

    assert ran.exit_code == 1, ran
    assert ran.stdout == ""
    assert "helm-kit upgrade" in ran.stderr
    assert str(environment_python(project)) in ran.stderr
