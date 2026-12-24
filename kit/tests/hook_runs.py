"""Lays out a project the way install leaves one, and starts a hook the way Claude Code does: through the kit's one process boundary."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import NamedTuple

from helm_kit.kit_tree import WIRING_TEMPLATE_PATH, WiringTemplate, parse_wiring_template
from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import EXECUTABLE_MODE, REPOSITORY_ROOT, RUNS_SUITE_PYTHON, copy_harness

HOOKS_SOURCE = REPOSITORY_ROOT / "hooks"
KIT_PACKAGE_SOURCE = REPOSITORY_ROOT / "kit" / "helm_kit"
# Not the default `helm-memory`: a hook that ignored the project's `memory_dir` would then watch an empty folder.
MEMORY_FOLDER = "records"
HELM_SESSION_ID = "helm-main"
TEAM_MODULES = ("billing", "ops")
# The two agents the plugin ships to run a whole session, as `claude --agent` and a hook's input name them.
LEAD_AGENT = "helm:lead"
HELM_AGENT = "helm:helm"
ENVIRONMENT_PYTHON_PARTS = ("harness", ".venv", "bin", "python")
EXITS_ONE = "#!/bin/sh\nexit 1\n"
START_SCRIPT = Path("harness", "hooks", "start_hook.sh")
HOOK_FILE_IN_COMMAND = re.compile(r"(harness/(?:hooks|bin)/(\w+\.py))")
ROLE_FILE_NAME = "helm-session-id"
DEFAULT_STATE_FOLDER = ".harness/state"
PROJECT_FILE: dict[str, object] = {
    "schema_version": 1,
    "memory_dir": MEMORY_FOLDER,
    "owner": "human:anna",
    "profiles": ["~/.claude"],
}


class HookOutcome(NamedTuple):
    exit_code: int
    output: dict
    errors: str


class HookRun(NamedTuple):
    """What a hook that may block, or print plain text, did: its exit code and both streams as they were."""

    exit_code: int
    stdout: str
    errors: str


def project_layout(folder: Path, **project_file: object) -> Path:
    """A project without hooks, for example another project on the machine."""
    settings = {**PROJECT_FILE, **project_file}
    settings_file = folder / ".harness" / "project.json"
    settings_file.parent.mkdir(parents=True)
    settings_file.write_text(json.dumps(settings))
    role_file = folder / str(settings.get("state_dir") or DEFAULT_STATE_FOLDER) / ROLE_FILE_NAME
    role_file.parent.mkdir(parents=True, exist_ok=True)
    role_file.write_text(HELM_SESSION_ID + "\n")
    memory = folder / MEMORY_FOLDER
    (memory / "archive").mkdir(parents=True)
    (memory / "archive" / ".migrated").touch()
    for module in TEAM_MODULES:
        (memory / "modules" / module).mkdir(parents=True)
    return folder


def installed_project(folder: Path, **project_file: object) -> Path:
    """A project with the hooks installed. The hooks are copied because they find their workspace two folders above
    their own file: run in place, they would read whatever `.harness/` lies above this repository."""
    for source in (HOOKS_SOURCE, KIT_PACKAGE_SOURCE):  # the hooks' settings reader imports the kit's package
        copied = folder / "harness" / source.relative_to(REPOSITORY_ROOT)
        shutil.copytree(source, copied, ignore=shutil.ignore_patterns("__pycache__"))
    return project_layout(folder, **project_file)


def tool_call(
    project: Path,
    tool_name: str,
    tool_input: Mapping[str, str],
    session_id: str = "s1",
    agent_id: str | None = None,
) -> dict:
    call: dict = {"session_id": session_id, "tool_name": tool_name, "tool_input": dict(tool_input), "cwd": str(project)}
    if agent_id is not None:
        call["agent_id"] = agent_id
    return call


def main_agent_fields(agent: str) -> dict[str, str]:
    """What a hook's input says about the agent a whole session runs as: its name, and no `agent_id`, which marks a
    sub-agent. test_main_session_agents.py holds the real `claude` to this."""
    return {"agent_type": agent}


def _outcome(exit_code: int, stdout: str, errors: str) -> HookOutcome:
    return HookOutcome(exit_code, json.loads(stdout) if stdout.strip() else {}, errors)


def _run_script(
    project: Path, script: Path, arguments: list[str], stdin_text: str, environ: Mapping[str, str]
) -> CommandResult:
    """A script of the project's harness copy started as Claude Code starts a hook, in the project, on the suite's
    python, which stands for `harness/.venv/bin/python`."""
    return ToolRunner(environ).run(
        [sys.executable, "-S", script, *arguments],
        cwd=project,
        extra_environ={"CLAUDE_PROJECT_DIR": str(project)},
        stdin_text=stdin_text,
    )


def _start_hook(
    project: Path, hook_file: str, payload: Mapping[str, object] | str, environ: Mapping[str, str]
) -> CommandResult:
    stdin_text = payload if isinstance(payload, str) else json.dumps(payload)
    return _run_script(project, project / "harness" / "hooks" / hook_file, [], stdin_text, environ)


def run_hook(project: Path, hook_file: str, payload: Mapping[str, object] | str, environ: Mapping[str, str]) -> HookOutcome:
    """`payload` as a `str` is sent as it is, so a test can send input that is not JSON.

    Every run must be clean, exit 0 with nothing on stderr: a hook's last-resort handler prints its error there and
    still exits 0, which would otherwise read as an allow.
    """
    finished = _start_hook(project, hook_file, payload, environ)
    assert (finished.exit_code, finished.stderr) == (0, ""), f"{hook_file} did not run cleanly: {finished}"
    return _outcome(finished.exit_code, finished.stdout, finished.stderr)


def run_blocking_hook(project: Path, hook_file: str, payload: Mapping[str, object] | str, environ: Mapping[str, str]) -> HookRun:
    """Not checked for a clean run, unlike `run_hook`: a PreCompact gate exits 2 to block and prints plain text."""
    finished = _start_hook(project, hook_file, payload, environ)
    return HookRun(finished.exit_code, finished.stdout, finished.stderr)


def run_shell(
    command: str, project: Path, environ: Mapping[str, str], payload: Mapping[str, object] | None = None
) -> HookOutcome:
    """Not checked for a clean run, unlike `run_hook`: a test asks what the command does when its hook cannot run."""
    finished = ToolRunner(environ).run(
        ["sh", "-c", command],
        cwd=project,
        extra_environ={"CLAUDE_PROJECT_DIR": str(project)},
        stdin_text="" if payload is None else json.dumps(payload),
    )
    return _outcome(finished.exit_code, finished.stdout, finished.stderr)


def denial(outcome: HookOutcome) -> str | None:
    decision = outcome.output.get("hookSpecificOutput", {})
    return decision["permissionDecisionReason"] if decision.get("permissionDecision") == "deny" else None


def release_wiring_template() -> WiringTemplate:
    return parse_wiring_template((REPOSITORY_ROOT / WIRING_TEMPLATE_PATH).read_text(), WIRING_TEMPLATE_PATH)


def template_entries(event: str) -> list[tuple[str | None, str]]:
    """The matcher and command of every hook the release's template wires for an event, the auto-compact unit's included."""
    template = release_wiring_template()
    unit_groups = template.auto_compact.hooks.get(event, []) if template.auto_compact else []
    return [
        (group.get("matcher"), hook["command"])
        for group in [*template.hooks.get(event, []), *unit_groups]
        for hook in group["hooks"]
    ]


def doctor_project(folder: Path, **project_file: object) -> Path:
    """An installed project that also holds the harness command, so `harness doctor` can run in it."""
    installed_project(folder, **project_file)
    copy_harness(folder)
    return folder


def wire_auto_compact(project: Path, window: int) -> None:
    """The settings file as a kit run leaves it with the unit on: the release's own gate group, and the window."""
    template = release_wiring_template()
    settings = {"autoCompactWindow": window, "precomputeCompactionEnabled": False, "hooks": template.auto_compact.hooks}
    settings_file = project / ".claude" / "settings.local.json"
    settings_file.parent.mkdir(exist_ok=True)
    settings_file.write_text(json.dumps(settings, indent=2) + "\n")


def run_doctor(project: Path, environ: Mapping[str, str]) -> list[str]:
    """What `harness doctor` prints in the project, line by line; a traceback is a failed test, a problem is not."""
    command = [sys.executable, project / "harness" / "bin" / "harness.py", "doctor"]
    finished = ToolRunner(environ).run(command, cwd=project, extra_environ={"CLAUDE_PROJECT_DIR": str(project)}, stdin_text="")
    assert "Traceback" not in finished.stderr, finished.stderr
    return finished.stdout.splitlines()


def environment_python(project: Path) -> Path:
    return project.joinpath(*ENVIRONMENT_PYTHON_PARTS)


def give_environment(project: Path, script: str = RUNS_SUITE_PYTHON) -> Path:
    """`harness/.venv/bin/python` as install's uv leaves it, a script that `script` replaces (one that records or fails).

    A python that is already there as a link is unlinked first, or the write would go through it."""
    python = environment_python(project)
    python.parent.mkdir(parents=True, exist_ok=True)
    python.unlink(missing_ok=True)
    python.write_text(script)
    python.chmod(EXECUTABLE_MODE)
    return python


def environment_exits_one(project: Path) -> None:
    """An interpreter that is there and exits 1: the one state plain `uv sync` cannot repair."""
    give_environment(project, EXITS_ONE)


def environment_missing(project: Path) -> None:
    """Nothing at `harness/.venv`: the release was never synced, or it was deleted."""


def dangling_environment(project: Path) -> Path:
    """A `.venv/bin/python` whose base Python was removed, which is how uv leaves a link then."""
    python = environment_python(project)
    python.parent.mkdir(parents=True, exist_ok=True)
    python.symlink_to(project / "removed-python")
    return python


def environment_folder(project: Path) -> Path:
    """A folder where `.venv/bin/python` should be: executable as a folder, never as a program."""
    python = environment_python(project)
    python.mkdir(parents=True)
    return python


def python3_first_on_path(folder: Path, script: str, environ: Mapping[str, str]) -> dict[str, str]:
    """`environ` with a `python3` made of `script` first on its PATH, so a command that starts it can be told."""
    folder.mkdir()
    python3 = folder / "python3"
    python3.write_text(script)
    python3.chmod(EXECUTABLE_MODE)
    return {**environ, "PATH": os.pathsep.join([str(folder), environ["PATH"]])}


def wired_commands() -> list[str]:
    """Every distinct command the release's template wires, the auto-compact unit's included, in the template's order."""
    template = release_wiring_template()
    unit_events = template.auto_compact.hooks if template.auto_compact else {}
    events = [*template.hooks, *(event for event in unit_events if event not in template.hooks)]
    return list(dict.fromkeys(command for event in events for _, command in template_entries(event)))


def hook_path_of(command: str) -> str:
    """The `harness/hooks/<hook>.py` (or `harness/bin/<script>.py`) a wired command starts."""
    return HOOK_FILE_IN_COMMAND.search(command).group(1)


def hook_file_of(command: str) -> str:
    """The file name of that hook."""
    return HOOK_FILE_IN_COMMAND.search(command).group(2)


def project_with_start_script(folder: Path) -> Path:
    """A folder that holds the one file every wired command reads first, and no hook."""
    script = folder / START_SCRIPT
    script.parent.mkdir(parents=True)
    shutil.copy(HOOKS_SOURCE / script.name, script)
    return folder


def project_holding_hook(folder: Path, command: str) -> Path:
    """A folder with an empty file where `command` looks for its hook, so its file test passes and the next thing it
    asks is whether the environment's python can start."""
    hook_file = project_with_start_script(folder) / hook_path_of(command)
    hook_file.parent.mkdir(exist_ok=True)
    hook_file.write_text("")
    return folder
