"""The commands the release wires for each hook, run as Claude Code runs them: through `sh -c`, in the project.

Which interpreter a command starts, and what it does when its hook cannot run, is decided in the command's own shell
text and in `start_hook.sh`, so only a run of that text shows it. Each hook's file is an empty stub here, but
for the one test that sends the two guards real calls.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from kit.tests.hook_runs import (
    MEMORY_FOLDER,
    START_SCRIPT,
    denial,
    environment_exits_one,
    environment_folder,
    environment_missing,
    environment_python,
    give_environment,
    hook_file_of,
    hook_path_of,
    project_holding_hook,
    project_with_start_script,
    python3_first_on_path,
    run_shell,
    template_entries,
    tool_call,
    wired_commands,
)

COMMANDS = wired_commands()
ENV_HOOK = "block_env_access.py"
MEMORY_GUARD = "memory_guard.py"
GUARD_HOOKS = (ENV_HOOK, MEMORY_GUARD)
GUARDS = [command for command in COMMANDS if any(hook in command for hook in GUARD_HOOKS)]
OTHERS = [command for command in COMMANDS if command not in GUARDS]
SILENT_HOOK = "session_names_check.py"
RECORDS_ITS_START = '#!/bin/sh\necho started >> "{record}"\nexec "{interpreter}" "$@"\n'
# Options a person exported: bash as `sh` takes them from the environment, dash does not.
EXPORTED_SHELL_OPTIONS = {"SHELLOPTS": "errexit:nounset"}
FAILS_AND_RECORDS_ITS_START = '#!/bin/sh\necho started >> "{record}"\nexit 1\n'
# Repeats its input, so a hook that was started without the call shows too.
BLOCKS_AND_REPEATS_ITS_INPUT = "#!/bin/sh\ncat >&2\nexit 2\n"
MAY_BLOCK = list(dict.fromkeys(command for event in ("Stop", "PreCompact") for _, command in template_entries(event)))


def ids_of(commands: list[str]) -> list[str]:
    return [hook_file_of(command) for command in commands]


def guard_command_of(hook: str) -> str:
    """The one command the guard's entries wire: its matchers share it."""
    [command] = [command for command in GUARDS if hook_file_of(command) == hook]
    return command


def script_missing(script: Path) -> None:
    script.unlink()


def script_empty(script: Path) -> None:
    script.write_text("")


def script_ends_early(script: Path) -> None:
    """What a copy with Windows line ends does where `sh` is dash: it ends with 0 and starts nothing."""
    script.write_text("exit 0\n")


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


# Red when, in a scratch copy, `start_hook` ends a check with a code of its own, or does not pass it the call.
@pytest.mark.parametrize("command", MAY_BLOCK, ids=ids_of(MAY_BLOCK))
def test_stop_or_precompact_command__when_its_hook_blocks__then_claude_code_gets_that_block(tmp_path, git_environ, command):
    project = project_holding_hook(tmp_path / "project", command)
    give_environment(project, BLOCKS_AND_REPEATS_ITS_INPUT)

    run = run_shell(command, project, git_environ, {"session_id": "s1"})

    assert run.exit_code == 2 and "s1" in run.errors, run


# Red when, in a scratch copy, a guard's entry loses `set +e`: every case, and only where `sh` is bash.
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

    run = run_shell(command, project, {**git_environ, **EXPORTED_SHELL_OPTIONS})

    assert run.exit_code == 2, run
    assert "helm-kit upgrade" in run.output["systemMessage"]
    assert "helm-kit upgrade" in run.errors
    assert "no answer" not in run.errors


# Red when, in a scratch copy, `start_hook` ends an allowed call with 0, or a guard's own output does not reach stdout; and,
# only where `sh` is bash, when a guard's entry loses `set +e` or the script its `set +eu`.
@pytest.mark.parametrize(("hook", "tool_name", "guarded_file"), [
    (ENV_HOOK, "Read", ".env"),
    (MEMORY_GUARD, "Write", f"{MEMORY_FOLDER}/decisions/D-T-0001.md"),
], ids=GUARD_HOOKS)
def test_guard_hook_command__when_its_hook_answers__then_claude_code_gets_that_answer(
    hook_project, git_environ, hook, tool_name, guarded_file
):
    give_environment(hook_project)
    command = guard_command_of(hook)

    def ask(file_name):
        call = tool_call(hook_project, tool_name, {"file_path": str(hook_project / file_name)})
        return run_shell(command, hook_project, {**git_environ, **EXPORTED_SHELL_OPTIONS}, call)

    refused, allowed = ask(guarded_file), ask("notes.md")

    assert refused.exit_code == 0 and denial(refused) is not None, refused
    assert allowed.exit_code == 0 and denial(allowed) is None, allowed


# Red when, in a scratch copy, a guard's entry ends with the start script's own exit code, or lets through any code but 98.
@pytest.mark.parametrize("spoil", [script_missing, script_empty, script_ends_early], ids=["missing", "empty", "ends early"])
@pytest.mark.parametrize("command", GUARDS, ids=ids_of(GUARDS))
def test_guard_hook_command__when_the_start_script_does_not_do_its_work__then_the_call_is_blocked_naming_the_way_out(
    tmp_path, git_environ, command, spoil
):
    project = project_holding_hook(tmp_path / "project", command)
    give_environment(project)
    spoil(project / START_SCRIPT)

    run = run_shell(command, project, git_environ)

    assert run.exit_code == 2, run
    assert ".claude/settings.json" in run.errors and "helm-kit upgrade" in run.errors


# Red when, in a scratch copy, an entry ends with 2, or, where `sh` is dash, with the code of the shell that found no script.
@pytest.mark.parametrize("command", OTHERS, ids=ids_of(OTHERS))
def test_hook_command__when_the_start_script_does_not_do_its_work__then_nothing_is_blocked(
    tmp_path, git_environ, command
):
    project = project_with_start_script(tmp_path / "project")
    script_missing(project / START_SCRIPT)

    assert run_shell(command, project, git_environ).exit_code != 2


# Red when, in a scratch copy, the env hook's entry gains `skip`.
def test_env_hook_command__when_its_hook_file_is_missing__then_the_call_is_blocked_naming_the_file(tmp_path, git_environ):
    command = guard_command_of(ENV_HOOK)
    project = project_with_start_script(tmp_path / "project")
    give_environment(project)

    run = run_shell(command, project, git_environ)

    assert run.exit_code == 2, run
    assert str(project / hook_path_of(command)) in run.output["systemMessage"]
    assert str(project / hook_path_of(command)) in run.errors


# Red when, in a scratch copy, the memory guard's entry loses `skip`.
def test_memory_guard_command__when_its_hook_file_is_missing__then_the_call_goes_through_with_a_warning(tmp_path, git_environ):
    command = guard_command_of(MEMORY_GUARD)
    project = project_with_start_script(tmp_path / "project")
    give_environment(project)

    run = run_shell(command, project, git_environ)

    assert run.exit_code == 0, run
    assert str(project / hook_path_of(command)) in run.output["systemMessage"]


@pytest.mark.parametrize("command", OTHERS, ids=ids_of(OTHERS))
def test_hook_command__when_harness_venv_cannot_start__then_it_does_what_it_does_when_its_hook_file_is_missing(
    tmp_path, git_environ, command
):
    """The oracle is the same command in a project whose hook file is missing, which no change here touches. A folder
    stands where the python should be, because it passes `-x`: a command that asks only that goes red too."""
    project = project_holding_hook(tmp_path / "project", command)
    environment_folder(project)
    oracle = project_with_start_script(tmp_path / "oracle")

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
