"""The commands the release wires for each hook, run as Claude Code runs them: through `sh -c`, in the project.

Which interpreter a command starts, and what it does when `harness/.venv` has no python that can start, is decided in
the command's own shell text, so only a run of that text shows it. Each hook's file is an empty stub here: nothing
below asks what a hook decides.
"""

from __future__ import annotations

import sys

import pytest

from kit.tests.hook_runs import (
    environment_exits_one,
    environment_folder,
    environment_missing,
    environment_python,
    give_environment,
    hook_file_of,
    hook_path_of,
    project_holding_hook,
    python3_first_on_path,
    run_shell,
    wired_commands,
)

COMMANDS = wired_commands()
ENV_HOOK = "block_env_access.py"
GUARD_HOOKS = (ENV_HOOK, "memory_guard.py")
GUARDS = [command for command in COMMANDS if any(hook in command for hook in GUARD_HOOKS)]
OTHERS = [command for command in COMMANDS if command not in GUARDS]
SILENT_HOOK = "session_names_check.py"
READABILITY_TEST = '[ -r "$f" ]'
RECORDS_ITS_START = '#!/bin/sh\necho started >> "{record}"\nexec "{interpreter}" "$@"\n'
FAILS_AND_RECORDS_ITS_START = '#!/bin/sh\necho started >> "{record}"\nexit 1\n'


def ids_of(commands: list[str]) -> list[str]:
    """The hook's file name, and which file test its command makes where two commands start the same file."""
    files = [hook_file_of(command) for command in commands]
    return [
        file if files.count(file) == 1 else f"{file} ({'readable' if READABILITY_TEST in command else 'exists'})"
        for file, command in zip(files, commands)
    ]


@pytest.mark.parametrize("command", COMMANDS, ids=ids_of(COMMANDS))
def test_hook_command__when_its_hook_runs__then_it_starts_on_the_harness_environment_not_python3_from_path(
    tmp_path, git_environ, command
):
    project = project_holding_hook(tmp_path / "my project", command)
    environment_starts, path_starts = tmp_path / "environment-starts", tmp_path / "path-starts"
    give_environment(project, RECORDS_ITS_START.format(record=environment_starts, interpreter=sys.executable))
    environ = python3_first_on_path(
        tmp_path / "first-on-path", FAILS_AND_RECORDS_ITS_START.format(record=path_starts), git_environ
    )

    run_shell(command, project, environ)

    assert environment_starts.exists()
    assert not path_starts.exists()


@pytest.mark.parametrize(
    "spoil", [environment_missing, environment_exits_one], ids=["missing", "an interpreter that exits 1"]
)
@pytest.mark.parametrize("command", GUARDS, ids=ids_of(GUARDS))
def test_guard_hook_command__when_its_hook_does_not_run_to_an_answer__then_the_call_is_blocked_naming_helm_kit_upgrade(
    tmp_path, git_environ, command, spoil
):
    """A guard that fails open exits 0 and says nothing. An interpreter that exits 1 stands for a hook that crashes,
    because the command sees one exit code either way."""
    project = project_holding_hook(tmp_path / "project", command)
    spoil(project)

    run = run_shell(command, project, git_environ)

    assert run.exit_code == 2, run
    assert "helm-kit upgrade" in run.output["systemMessage"]
    assert "helm-kit upgrade" in run.errors


# Red when, in a scratch copy, the command lets the call through when it finds no hook file. The memory guard's command does
# that on purpose, with a warning, so it is not asked here.
def test_env_hook_command__when_its_hook_file_is_missing__then_the_call_is_blocked_naming_the_file(tmp_path, git_environ):
    [command] = [command for command in GUARDS if hook_file_of(command) == ENV_HOOK]
    project = tmp_path / "project"
    give_environment(project)

    run = run_shell(command, project, git_environ)

    assert run.exit_code == 2, run
    assert str(project / hook_path_of(command)) in run.output["systemMessage"]
    assert str(project / hook_path_of(command)) in run.errors


@pytest.mark.parametrize("command", OTHERS, ids=ids_of(OTHERS))
def test_hook_command__when_harness_venv_cannot_start__then_it_does_what_it_does_when_its_hook_file_is_missing(
    tmp_path, git_environ, command
):
    """The oracle is the same command in a project whose hook file is missing, which no change here touches. A folder
    stands where the python should be, because it passes `-x`: a command that asks only that goes red too."""
    project = project_holding_hook(tmp_path / "project", command)
    environment_folder(project)
    oracle = tmp_path / "oracle"
    oracle.mkdir()

    run = run_shell(command, project, git_environ)
    expected = run_shell(command, oracle, git_environ)

    assert run.exit_code == expected.exit_code
    if hook_file_of(command) == SILENT_HOOK:
        assert "systemMessage" not in run.output
        assert "systemMessage" not in expected.output
        return
    message, expected_message = run.output["systemMessage"], expected.output["systemMessage"]
    assert "helm-kit upgrade" in message
    assert str(project / hook_path_of(command)) in message or str(environment_python(project)) in message
    assert str(oracle / hook_path_of(command)) in expected_message
