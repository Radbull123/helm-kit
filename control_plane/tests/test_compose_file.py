"""The shipped compose file rendered by Docker's own CLI (`docker compose config`, no daemon), and `harness web` as the
owner runs it with a stand-in `docker` that only notes what it was handed; test_compose_stack.py crosses the real one."""

from __future__ import annotations

import json
import os
import pwd
import re
import shutil
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from control_plane.tests.control_plane_runs import MEMORY_FOLDER, POLL_SECONDS, PROJECT_FILE, PROJECT_FOLDER, REPOSITORY_ROOT, TEST_OWNER_KEY, docker_environ
from harness_control_plane.owner.keys import KEY_NAME
from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import EXECUTABLE_MODE
from kit.tests.hook_runs import give_environment

COMPOSE_FILE = Path("harness") / "control_plane" / "compose.yaml"
STATE_FOLDER = Path(".harness") / "state"
# What harness web exports besides the three folders, as the compose file's own tests feed it; values a test may read back.
# The stand-in case that renders what the script really exports holds these names to the script.
HARNESS_WEB_EXPORTS = {"HELM_USER": "501:20", "HELM_WEB_PORT": "18866", "HELM_API_PORT": "18867",
                       "HELM_GIT_NAME": "Mira Example", "HELM_GIT_EMAIL": "mira@example.invalid"}
SHELL_OWNER_KEY = "shell-owner-key-" + "s" * 32  # one the launching shell exports, never the project's
SCRIPT_FILES = ("bin/harness", "bin/harness-web", "bin/project_profiles.py", "hooks/project_settings.py",
                "kit/helm_kit/__init__.py", "kit/helm_kit/auto_compact.py", "control_plane/compose.yaml")
WORKER_SECONDS = 10
AWAITED_FILE = "STAND_IN_DOCKER_AWAITS"
UNLOCK_IN_API = ["exec", "-T", "api", "python", "-m", "harness_control_plane.owner.mint"]
# Notes what harness web hands compose, its arguments and its HELM_* variables, as one JSON line; it starts nothing. Given a file to
# await, it ends only once the file is there, as compose runs on while the worker starts: harness web stops the worker when compose ends.
STAND_IN_DOCKER = """#!{python}
import json, os, sys, time
open({record!r}, "a").write(json.dumps({{"argv": sys.argv[1:], "environ": {{name: value for name, value in os.environ.items() if name.startswith("HELM_")}}}}) + "\\n")
awaited, ceiling = os.environ.get({awaited_file!r}), time.monotonic() + {seconds}
while awaited and not os.path.exists(awaited):
    if time.monotonic() > ceiling:
        sys.exit(f"stand-in docker: {{awaited}} did not come within {seconds} s")
    time.sleep({poll_seconds})
"""
COMPOSE_PROJECT_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]*$")  # compose's own rule for a project name
ODD_PROJECT_FOLDER = "My Shop ü"
OTHER_PROJECT_FILE = ('{"schema_version": 1, "owner": "human:mira", "memory_dir": "team-memory", "state_dir": "var/helm-state", '
                      '"profiles": ["~/.claude"], "wiring": "settings.local.json"}\n')


def compose_project(folder: Path, memory_folder: str = MEMORY_FOLDER) -> Path:
    """A project as harness web finds it: this tree's compose file in harness/, the front end's folder, the project file,
    the memory and the state folder; no .env."""
    project = folder.resolve() / PROJECT_FOLDER
    (project / "harness" / "control_plane" / "web").mkdir(parents=True)
    shutil.copy2(REPOSITORY_ROOT / "control_plane" / "compose.yaml", project / COMPOSE_FILE)
    (project / memory_folder).mkdir()
    (project / STATE_FOLDER).mkdir(parents=True)
    (project / ".harness" / "project.json").write_text(PROJECT_FILE)
    return project


def launch_variables(project: Path, memory_folder: str = MEMORY_FOLDER) -> dict[str, str]:
    return {**HARNESS_WEB_EXPORTS, "HELM_PROJECT": str(project), "HELM_MEMORY": str(project / memory_folder), "HELM_STATE": str(project / STATE_FOLDER)}


def render(project: Path, environ: Mapping[str, str], variables: Mapping[str, str]) -> CommandResult:
    """`docker compose config` on the project's compose file with the given variables and nothing else of this shell."""
    command = ["docker", "compose", "--project-name", "t", "--file", str(project / COMPOSE_FILE), "config", "--format", "json"]
    return ToolRunner(docker_environ(environ)).run(command, extra_environ=variables)


def rendered_services(rendered: CommandResult) -> dict[str, Any]:
    assert rendered.exit_code == 0, rendered.stderr
    return json.loads(rendered.stdout)["services"]


def test_compose_file__when_rendered_with_harness_web_s_ports__then_each_service_publishes_its_port_on_loopback_only(
    tmp_path, git_environ
):
    project = compose_project(tmp_path)

    services = rendered_services(render(project, git_environ, launch_variables(project)))

    published = {name: [(port["host_ip"], port["published"], port["target"]) for port in service["ports"]] for name, service in services.items()}
    assert published == {"api": [("127.0.0.1", "18867", 18867)], "web": [("127.0.0.1", "18866", 18866)]}


def test_compose_file__when_the_launching_shell_names_a_profile__then_containers_get_the_project_s_four_paths_and_nothing_of_the_home(
    tmp_path, git_environ
):
    project = compose_project(tmp_path)
    home = git_environ["HOME"]
    shell = {**git_environ, "CLAUDE_CONFIG_DIR": f"{home}/.claude-work"}

    services = rendered_services(render(project, shell, launch_variables(project)))

    mounts = {name: sorted((volume["source"], volume["target"], volume.get("read_only", False)) for volume in service.get("volumes", []))
              for name, service in services.items()}
    harness, project_file = str(project / "harness"), str(project / ".harness" / "project.json")
    memory, state = str(project / MEMORY_FOLDER), str(project / STATE_FOLDER)
    assert mounts == {"api": sorted([(harness, harness, True), (project_file, project_file, True), (memory, memory, False), (state, state, False)]),
                      "web": []}
    variables = {name: service.get("environment") or {} for name, service in services.items()}
    named = [f"{name}: {variable}" for name, values in variables.items() for variable, value in values.items()
             if ".claude" in str(value) or home in str(value) or variable == "CLAUDE_CONFIG_DIR"]
    assert named == []
    assert variables["api"]["HOME"] == "/tmp"


def test_compose_file__when_the_owner_has_no_git_name__then_compose_refuses_naming_the_fix(tmp_path, git_environ):
    project = compose_project(tmp_path)

    refused = render(project, git_environ, {**launch_variables(project), "HELM_GIT_NAME": ""})

    assert refused.exit_code != 0, refused.stdout
    assert "HELM_GIT_NAME" in refused.stderr and "git config --global user.name" in refused.stderr, refused.stderr


def test_compose_file__when_the_memory_path_and_the_git_name_hold_hash_and_semicolon__then_the_container_s_git_reads_each_whole(
    tmp_path, git_environ
):
    memory_folder = "notes #1; team"
    project = compose_project(tmp_path, memory_folder)
    variables = {**launch_variables(project, memory_folder), "HELM_GIT_NAME": "Mira #1; Example"}

    rendered = render(project, git_environ, variables)

    assert rendered.exit_code == 0, rendered.stderr
    gitconfig = tmp_path / "gitconfig"
    gitconfig.write_text(json.loads(rendered.stdout)["configs"]["git"]["content"])
    read = {key: ToolRunner(git_environ).run(["git", "config", "--file", str(gitconfig), "--get-all", key]).stdout.splitlines()
            for key in ("user.name", "safe.directory")}
    assert read == {"user.name": ["Mira #1; Example"], "safe.directory": [str(project / memory_folder)]}


@pytest.mark.parametrize(("project_env", "keys_held"), [(None, {}), (f"{KEY_NAME}={TEST_OWNER_KEY}\n", {"api": TEST_OWNER_KEY})],
                         ids=["no .env", "a .env holding the key"])
def test_compose_file__when_the_launching_shell_exports_an_owner_key__then_containers_hold_only_the_key_the_project_env_gives_the_api(
    tmp_path, git_environ, project_env, keys_held
):
    project = compose_project(tmp_path)
    if project_env is not None:
        (project / ".env").write_text(project_env)

    services = rendered_services(render(project, {**git_environ, KEY_NAME: SHELL_OWNER_KEY}, launch_variables(project)))

    held = {name: environment[KEY_NAME] for name, service in services.items() if KEY_NAME in (environment := service.get("environment") or {})}
    assert held == keys_held


def script_project(folder: Path, project_file: str = PROJECT_FILE, name: str = PROJECT_FOLDER, memory_folder: str = MEMORY_FOLDER) -> Path:
    """A project whose harness holds only what harness web runs before compose, its two scripts, the python of
    harness/.venv, the project file's reader and that reader's checks, and the compose file it hands compose; and its
    memory folder, empty."""
    project = folder.resolve() / name
    for relative in SCRIPT_FILES:
        (project / "harness" / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPOSITORY_ROOT / relative, project / "harness" / relative)
    give_environment(project)
    (project / ".harness").mkdir()
    (project / ".harness" / "project.json").write_text(project_file)
    (project / memory_folder).mkdir()
    return project


class StandInDocker:
    """`docker` first on PATH, noting each call; `calls()` reads them back, oldest first."""

    def __init__(self, folder: Path, environ: Mapping[str, str]) -> None:
        folder.mkdir()
        self.record = folder / "calls.jsonl"
        script = folder / "docker"
        script.write_text(STAND_IN_DOCKER.format(python=sys.executable, record=str(self.record), awaited_file=AWAITED_FILE,
                                                 seconds=WORKER_SECONDS, poll_seconds=POLL_SECONDS))
        script.chmod(EXECUTABLE_MODE)
        self.environ = {**environ, "PATH": f"{folder}{os.pathsep}{environ['PATH']}"}

    def calls(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.record.read_text().splitlines()] if self.record.exists() else []


@pytest.fixture
def stand_in_docker(tmp_path: Path, git_environ: dict[str, str]) -> StandInDocker:
    return StandInDocker(tmp_path / "stand-in-docker", git_environ)


def run_harness_web(root: Path, environ: Mapping[str, str], *arguments: str) -> CommandResult:
    return ToolRunner(dict(environ)).run([str(root / "harness" / "bin" / "harness"), "web", *arguments], cwd=root)


def handed(call: dict[str, Any], option: str) -> str:
    return call["argv"][call["argv"].index(option) + 1]


def render_as_handed(call: dict[str, Any], environ: Mapping[str, str]) -> CommandResult:
    """`docker compose config` on the compose project and file harness web named, with the HELM_* variables it exported."""
    command = ["docker", "compose", "--project-name", handed(call, "--project-name"), "--file", handed(call, "--file"), "config"]
    return ToolRunner(docker_environ(environ)).run(command, extra_environ=call["environ"])


def test_harness_web__when_started__then_the_variables_it_exports_are_every_one_the_shipped_compose_file_requires(
    tmp_path, stand_in_docker, git_environ
):
    project = script_project(tmp_path)

    started = run_harness_web(project, stand_in_docker.environ)

    assert started.exit_code == 0, started
    (call,) = stand_in_docker.calls()
    rendered = render_as_handed(call, git_environ)
    assert rendered.exit_code == 0, rendered.stderr


# Runs as the suite's Python, but for the chat worker, whose environment it keeps and which it does not start. The record is
# renamed into place, so what waits for it never reads half of it.
KEEPS_WORKER_ENVIRONMENT = """#!{python}
import json, os, pathlib, sys
if "harness_control_plane.chat.worker" in sys.argv:
    pathlib.Path({record!r} + ".part").write_text(json.dumps(dict(os.environ)))
    os.replace({record!r} + ".part", {record!r})
else:
    os.execv({python!r}, [{python!r}, *sys.argv[1:]])
"""


@pytest.mark.parametrize(("profiles", "folder"), [(["~/.claude", "~/.claude-work"], None), (["~/.claude-work", "~/.claude"], ".claude-work")],
                         ids=["the default profile first", "another profile first"])
def test_harness_web__when_started__then_the_chat_worker_gets_the_variables_that_find_the_first_profile_s_login(
    tmp_path, stand_in_docker, profiles, folder
):
    project = script_project(tmp_path, project_file=json.dumps({**json.loads(PROJECT_FILE), "profiles": profiles}))
    record = tmp_path / "worker.json"
    give_environment(project, KEEPS_WORKER_ENVIRONMENT.format(python=sys.executable, record=str(record)))

    launching_shell = {"CLAUDE_CONFIG_DIR": "/the/launching/shell/s", "USER": "the-launching-shell-s"}
    started = run_harness_web(project, {**stand_in_docker.environ, **launching_shell, AWAITED_FILE: str(record)})

    assert started.exit_code == 0, started
    worker_environ = json.loads(record.read_text())
    expected = None if folder is None else f"{stand_in_docker.environ['HOME']}/{folder}"
    assert worker_environ.get("CLAUDE_CONFIG_DIR") == expected
    assert worker_environ.get("USER") == pwd.getpwuid(os.getuid()).pw_name  # without it no login is found on macOS
    assert not (project / ".harness" / "chat-claude").exists()


def test_harness_web_unlock__when_run__then_it_mints_in_the_api_container_of_the_compose_project_harness_web_starts(
    tmp_path, stand_in_docker
):
    project = script_project(tmp_path)

    for arguments in ((), ("unlock",)):
        ran = run_harness_web(project, stand_in_docker.environ, *arguments)
        assert ran.exit_code == 0, ran

    started, unlocked = stand_in_docker.calls()
    assert handed(unlocked, "--project-name") == handed(started, "--project-name")
    assert handed(unlocked, "--file") == handed(started, "--file") == str(project / COMPOSE_FILE)
    assert unlocked["argv"][-len(UNLOCK_IN_API):] == UNLOCK_IN_API


def test_harness_web_unlock__when_run_inside_a_claude_session__then_it_refuses_before_reading_the_project_file_or_minting(
    tmp_path, stand_in_docker
):
    project = script_project(tmp_path, project_file="{not json")

    refused = run_harness_web(project, {**stand_in_docker.environ, "CLAUDECODE": "1"}, "unlock")

    assert refused.exit_code == 1, refused
    assert "Only the project's owner runs this" in refused.stderr and "CLAUDECODE is set" in refused.stderr
    assert "ProjectSettingsError" not in refused.stderr, "the script went on past the refusal"
    assert stand_in_docker.calls() == []


def test_harness_web__when_two_projects_start__then_each_runs_a_compose_project_of_its_own_over_its_own_folders(tmp_path, stand_in_docker):
    first = script_project(tmp_path / "one", name=ODD_PROJECT_FOLDER)
    second = script_project(tmp_path / "two", OTHER_PROJECT_FILE, name=ODD_PROJECT_FOLDER, memory_folder="team-memory")

    for project in (first, second):
        started = run_harness_web(project, stand_in_docker.environ)
        assert started.exit_code == 0, started

    calls = stand_in_docker.calls()
    names = [handed(call, "--project-name") for call in calls]
    assert len(set(names)) == 2 and all(COMPOSE_PROJECT_NAME.match(name) for name in names), names
    assert [[call["environ"]["HELM_MEMORY"], call["environ"]["HELM_STATE"]] for call in calls] == [
        [str(first / MEMORY_FOLDER), str(first / STATE_FOLDER)],
        [str(second / "team-memory"), str(second / "var" / "helm-state")],
    ]


@pytest.mark.parametrize(("given", "ports"), [
    ({}, ["18766", "18767"]),
    ({"HELM_WEB_PORT": "19000", "HELM_API_PORT": "19001"}, ["19000", "19001"]),
], ids=["none given", "both given"])
def test_harness_web__when_started__then_its_ports_are_the_ones_given_else_18766_and_18767(tmp_path, stand_in_docker, given, ports):
    project = script_project(tmp_path)

    started = run_harness_web(project, {**stand_in_docker.environ, **given})

    (call,) = stand_in_docker.calls()
    assert [call["environ"]["HELM_WEB_PORT"], call["environ"]["HELM_API_PORT"]] == ports
    assert f"Control Plane: http://127.0.0.1:{ports[0]}/" in started.stdout


@pytest.mark.parametrize("arguments", [("--port", "19000"), ("unlock", "now")], ids=["harness web with a flag", "harness web unlock with a word"])
def test_harness_web__when_given_an_argument_it_does_not_take__then_it_refuses_before_starting_or_writing_anything(
    tmp_path, stand_in_docker, arguments
):
    project = script_project(tmp_path)

    refused = run_harness_web(project, stand_in_docker.environ, *arguments)

    assert refused.exit_code == 2, refused
    assert " ".join(arguments) in refused.stderr
    assert stand_in_docker.calls() == []
    assert not (project / STATE_FOLDER).exists()


def test_harness_web__when_its_project_is_reached_through_a_link__then_every_path_it_hands_compose_is_the_resolved_one(
    tmp_path, stand_in_docker
):
    project = script_project(tmp_path / "real")
    link = tmp_path / "link"
    link.symlink_to(project, target_is_directory=True)

    started = run_harness_web(link, stand_in_docker.environ)

    assert started.exit_code == 0, started
    (call,) = stand_in_docker.calls()
    paths = [call["environ"]["HELM_MEMORY"], call["environ"]["HELM_STATE"], handed(call, "--file")]
    assert call["environ"]["HELM_PROJECT"] == str(project)
    assert [path for path in paths if not path.startswith(f"{project}/")] == []


def an_unreadable_project_file(project: Path) -> str:
    (project / ".harness" / "project.json").write_text("{not json\n")
    return str(project / ".harness" / "project.json")


def no_memory_folder(project: Path) -> str:
    (project / MEMORY_FOLDER).rmdir()
    return str(project / MEMORY_FOLDER)


@pytest.mark.parametrize("broken", [an_unreadable_project_file, no_memory_folder])
def test_harness_web__when_its_project_cannot_be_used__then_it_stops_naming_what_is_wrong_before_compose_runs(tmp_path, stand_in_docker, broken):
    project = script_project(tmp_path)
    named = broken(project)

    stopped = run_harness_web(project, stand_in_docker.environ)

    assert stopped.exit_code == 1, stopped
    assert named in stopped.stderr and "Traceback" not in stopped.stderr, stopped.stderr
    assert stand_in_docker.calls() == []
    assert not (project / STATE_FOLDER).exists()
