"""The `harness` command finds the installed project it is typed in and runs that project's own harness.

Each run is a real process that replaces itself with a fake project's own script, so what the project's tool was given
is read from what it printed. The package folder arrives as an argument and `-I` ignores PYTHONPATH, as in
`test_imports.py`: a scratch copy of the package put first on `sys.path` is what runs.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import helm_kit
import pytest
from helm_kit.runner import CommandResult, ToolRunner

PACKAGE_FOLDER = Path(helm_kit.__file__).resolve().parent.parent
RUN_HARNESS_COMMAND = (
    "import sys; sys.path.insert(0, sys.argv[1]); "
    "from helm_kit.harness_command import main; sys.exit(main(sys.argv[2:]))"
)
HARNESS_SCRIPT = """#!/bin/sh
printf '%s\\n' "ran $0" "args $*" "cwd $(pwd -P)"
exit 3
"""
# Prints what became of a signal the Python shim ignored: a `yes` writing into a pipe that has closed dies of SIGPIPE
# (the shell reports 141) when it starts with the default, and fails with an error (1) when it starts ignoring it.
SIGPIPE_SCRIPT = """#!/bin/sh
{ { yes 2>/dev/null; echo "yes exit $?" >&3; } | head -1 >/dev/null; } 3>&1
"""
INSTALL_RECORD = '{"schema_version": 1}\n'
# Removes the folder it was started in, so the folder is gone before `main` asks for it.
RUN_IN_A_REMOVED_FOLDER = (
    "import os, sys; sys.path.insert(0, sys.argv[1]); os.rmdir(os.getcwd()); "
    "from helm_kit.harness_command import main; sys.exit(main([]))"
)
EXECUTABLE_MODE = 0o755
NOT_EXECUTABLE_MODE = 0o644


def make_project(tmp_path: Path, script: str = HARNESS_SCRIPT) -> Path:
    """An installed project as the kit leaves one: its record, and its own harness command."""
    project = tmp_path / "project"
    (project / ".harness").mkdir(parents=True)
    (project / ".harness" / "install.json").write_text(INSTALL_RECORD)
    (project / "helm-memory" / "modules" / "billing").mkdir(parents=True)
    command = project / "harness" / "bin" / "harness"
    command.parent.mkdir(parents=True)
    command.write_text(script)
    command.chmod(EXECUTABLE_MODE)
    return project


def run_harness(
    tmp_path: Path, folder: Path, arguments: tuple[str, ...] = (), extra: dict[str, str] | None = None
) -> CommandResult:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    runner = ToolRunner({"PATH": os.environ["PATH"], "HOME": str(home), **(extra or {})})
    return runner.run([sys.executable, "-I", "-c", RUN_HARNESS_COMMAND, str(PACKAGE_FOLDER), *arguments], cwd=folder)


@pytest.mark.parametrize(
    ("where", "extra"),
    [
        ("project", {}),
        ("project/helm-memory/modules/billing", {}),
        ("project/harness/bin", {"CLAUDECODE": "1"}),
        ("elsewhere", {}),
    ],
    ids=["the project root", "deep in the memory", "inside harness/, in a session", "through a symlinked folder"],
)
def test_harness_command__when_run_inside_an_installed_project__then_it_runs_that_project_s_harness(
    tmp_path, where, extra
):
    tmp_path = tmp_path.resolve()
    project = make_project(tmp_path)
    (tmp_path / "elsewhere").symlink_to(project / "helm-memory")
    folder = tmp_path / where
    ran = run_harness(tmp_path, folder, ("status", "--json"), extra)
    assert ran.exit_code == 3
    assert ran.stderr == ""
    assert ran.stdout.splitlines() == [
        f"ran {project}/harness/bin/harness",
        "args status --json",
        f"cwd {folder.resolve()}",
    ]


@pytest.mark.parametrize("held", ["nothing", "a project file only"])
def test_harness_command__when_no_installed_project_contains_the_folder__then_it_exits_2_naming_helm_kit_install(
    tmp_path, held
):
    tmp_path = tmp_path.resolve()
    folder = tmp_path / "plain" if held == "nothing" else tmp_path / "half"
    folder.mkdir()
    if held != "nothing":
        (folder / ".harness").mkdir()
        (folder / ".harness" / "project.json").write_text("{}\n")
    ran = run_harness(tmp_path, folder)
    assert ran.exit_code == 2
    assert ran.stdout == ""
    assert ran.stderr == (
        f"harness: no installed project contains {folder}; install Helm into a project with: "
        "helm-kit install --project <project>, or run harness inside an installed project\n"
    )


@pytest.mark.skipif(os.geteuid() == 0, reason="root searches a folder whatever its mode, so nothing is unsearchable")
def test_harness_command__when_a_parent_s_record_folder_cannot_be_searched__then_it_runs_no_other_project(tmp_path):
    """An installed project above holds a folder whose own `.harness/` cannot be searched: that folder cannot be shown
    to hold no project, so the project above must not run in its place."""
    tmp_path = tmp_path.resolve()
    outer = make_project(tmp_path)
    folder = outer / "locked" / "work"
    folder.mkdir(parents=True)
    unsearchable = outer / "locked" / ".harness"
    unsearchable.mkdir()
    unsearchable.chmod(0o000)
    try:
        ran = run_harness(tmp_path, folder)
    finally:
        unsearchable.chmod(0o755)
    assert ran.exit_code == 2
    assert ran.stdout == ""
    assert ran.stderr == (
        f"harness: no installed project contains {folder}; install Helm into a project with: "
        "helm-kit install --project <project>, or run harness inside an installed project\n"
    )


def test_harness_command__when_the_current_folder_was_removed__then_it_exits_2_asking_for_a_folder_that_exists(
    tmp_path,
):
    tmp_path = tmp_path.resolve()
    folder = tmp_path / "gone"
    folder.mkdir()
    runner = ToolRunner({"PATH": os.environ["PATH"], "HOME": str(tmp_path)})
    ran = runner.run([sys.executable, "-I", "-c", RUN_IN_A_REMOVED_FOLDER, str(PACKAGE_FOLDER)], cwd=folder)
    assert ran.exit_code == 2
    assert ran.stdout == ""
    assert ran.stderr == (
        "harness: the current folder no longer exists, so there is no project to look for; "
        "change to a folder that exists and run harness again\n"
    )


@pytest.mark.parametrize("breakage", ["deleted", "not executable", "empty"])
def test_harness_command__when_the_project_s_harness_cannot_be_run__then_it_exits_2_naming_it(tmp_path, breakage):
    tmp_path = tmp_path.resolve()
    project = make_project(tmp_path)
    command = project / "harness" / "bin" / "harness"
    if breakage == "deleted":
        command.unlink()
    elif breakage == "not executable":
        command.chmod(NOT_EXECUTABLE_MODE)
    else:
        command.write_text("")
    ran = run_harness(tmp_path, project)
    assert ran.exit_code == 2
    assert ran.stdout == ""
    assert f"harness: {command} is missing or cannot be run" in ran.stderr
    assert f"put it back with: git -C {project}/harness checkout -- bin/harness" in ran.stderr


def test_harness_command__when_it_hands_over__then_the_project_s_tool_starts_with_sigpipe_at_its_default(tmp_path):
    tmp_path = tmp_path.resolve()
    project = make_project(tmp_path, SIGPIPE_SCRIPT)
    ran = run_harness(tmp_path, project)
    assert ran.exit_code == 0
    assert ran.stdout == "yes exit 141\n"
