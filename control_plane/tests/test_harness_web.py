"""`harness web` as the owner runs it, in a project whose harness is a copy of this tree: the real door, a stand-in uv and a stand-in docker."""

from __future__ import annotations

import errno
import json
import os
import signal
import socket
from pathlib import Path

import pytest
from pydantic import BaseModel, ConfigDict

from control_plane.tests.control_plane_runs import (
    LOOPBACK,
    MEMORY_FILES,
    MEMORY_FOLDER,
    START_SECONDS,
    TEST_OWNER_KEY,
    UNLOCK_CODE,
    UNLOCK_URL,
    path_without,
    run_unlock,
    wait_until,
)
from control_plane.tests.door_runs import DEFAULT_INFO, run_web
from control_plane.tests.host_runs import calls_folder, free_ports, lock_file, stack_name
from harness_control_plane.launch.stack_lifetime import serve_relay_while_running
from harness_control_plane.owner.keys import KEY_NAME, MIN_KEY_BYTES
from harness_control_plane.owner.relay import BEAT_FILE
from harness_control_plane.owner.runner import CliResult
from harness_control_plane.settings import MAX_PORT, SETTINGS_FILE_BYTE_LIMIT
from helm_kit.runner import ToolRunner, git_output
from kit.tests.helm_kit_runs import make_repo, project_files

WEB_VARIABLE, API_VARIABLE = "HELM_WEB_PORT", "HELM_API_PORT"
SETTINGS_FILE = Path(".harness") / "state" / "harness-web.json"
PROJECT_FILE = Path(".harness") / "project.json"
NO_MEMORY_FOLDER = "notes, not a memory"
MAX_FILE_NAME_LENGTH = 255  # one more makes a file system answer ENAMETOOLONG
# Each case: what the settings file holds, and what the refusal must say is wrong with it.
UNREADABLE_SETTINGS_FILES = [('{"refresh_seconds": 2,}\n', "is not JSON"), ("[1]\n", "is not a JSON object"),
                             ('[["refresh_seconds", 2]]\n', "is not a JSON object"), ('["ab"]\n', "is not a JSON object")]
UNREADABLE_SETTINGS_FILE_IDS = ["not JSON", "a JSON list", "a list of pairs", "a list of a two-letter string"]
# Why a refusal holds, as its sentence says it: the api container writes only below the state folder, in control-pane.
SETTINGS_FILE_MAY_BE_WRITTEN = "may lie where the Control Plane's api container writes"
CONTAINERS_WRITE_BELOW_STATE = "may write below the state folder, in its control-pane folder"


def write_settings_file(project: Path, text: str) -> Path:
    settings_file = project / SETTINGS_FILE
    settings_file.parent.mkdir(parents=True, exist_ok=True)
    settings_file.write_text(text)
    return settings_file


def test_harness_web__when_run_outside_an_installed_project__then_it_refuses_instead_of_using_generic_settings(
    project, web_environ, stand_in_docker
):
    (project / PROJECT_FILE).unlink()

    refused = run_web(project, web_environ)

    assert refused.exit_code == 2, refused
    assert "not an installed Helm project" in refused.stderr
    assert "helm-kit install" in refused.stderr
    assert stand_in_docker.calls() == []


@pytest.mark.parametrize(("text", "problem"), UNREADABLE_SETTINGS_FILES, ids=UNREADABLE_SETTINGS_FILE_IDS)
def test_harness_web__when_its_settings_file_is_not_a_json_object__then_it_refuses_in_one_line_naming_the_file(
    project, web_environ, stand_in_docker, text, problem
):
    settings_file = write_settings_file(project, text)

    refused = run_web(project, web_environ)

    assert refused.exit_code == 2, refused
    assert refused.stderr.splitlines() == [refused.stderr.rstrip("\n")], refused
    assert all(part in refused.stderr for part in (str(settings_file), problem, "correct it")), refused
    assert stand_in_docker.calls() == []


@pytest.mark.parametrize(
    ("spelling", "key"),
    [("memory_root", "memory_root"), ("workspace_root", "workspace_root"), ("MEMORY_ROOT", "memory_root"),
     ("Workspace_Root", "workspace_root")],
    ids=["memory_root", "workspace_root", "upper case", "mixed case"],
)
def test_harness_web__when_the_settings_file_names_a_folder__then_it_refuses_saying_the_container_can_write_that_file(
    project, web_environ, stand_in_docker, tmp_path, spelling, key
):
    another_memory = tmp_path / "another memory"
    (another_memory / "modules").mkdir(parents=True)
    settings_file = write_settings_file(project, json.dumps({spelling: str(another_memory)}))

    refused = run_web(project, web_environ)

    assert refused.exit_code == 2, refused
    assert all(part in refused.stderr for part in (str(settings_file), key, SETTINGS_FILE_MAY_BE_WRITTEN, "HARNESS_WEB_MEMORY_ROOT", "--memory")), refused
    assert stand_in_docker.calls() == []


@pytest.mark.parametrize("plant", ["a link", "a folder"])
def test_harness_web__when_the_settings_file_is_not_a_regular_file__then_it_refuses_without_following_it(
    project, web_environ, stand_in_docker, tmp_path, plant
):
    target = tmp_path / "target.json"
    target.write_text('{"refresh_seconds": 3}\n')
    settings_file = project / SETTINGS_FILE
    settings_file.parent.mkdir(parents=True)
    if plant == "a link":
        settings_file.symlink_to(target)
    else:
        settings_file.mkdir()

    refused = run_web(project, web_environ)

    assert refused.exit_code == 2, refused
    assert all(part in refused.stderr for part in (str(settings_file), "not a regular file", SETTINGS_FILE_MAY_BE_WRITTEN)), refused
    assert stand_in_docker.calls() == []


def test_harness_web__when_the_settings_file_lies_below_a_folder_that_is_missing__then_reading_it_makes_nothing(
    project, web_environ, stand_in_docker
):
    state = project / ".harness" / "state"
    state.mkdir()
    settings_file = state / "settings folder" / "harness-web.json"

    started = run_web(project, {**web_environ, "HARNESS_WEB_SETTINGS_FILE": str(settings_file)})

    assert started.exit_code == 0, started
    assert not settings_file.parent.exists()


def test_harness_web__when_a_link_stands_where_the_settings_file_folder_belongs__then_it_refuses_and_leaves_the_link(
    project, web_environ, stand_in_docker, tmp_path
):
    state = project / ".harness" / "state"
    state.mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "harness-web.json").write_text('{"refresh_seconds": 3}\n')
    (state / "settings folder").symlink_to(elsewhere, target_is_directory=True)

    refused = run_web(project, {**web_environ, "HARNESS_WEB_SETTINGS_FILE": str(state / "settings folder" / "harness-web.json")})

    assert refused.exit_code == 2, refused
    assert all(part in refused.stderr for part in (str(state / "settings folder"), "not a folder", SETTINGS_FILE_MAY_BE_WRITTEN)), refused
    assert (state / "settings folder").is_symlink()
    assert stand_in_docker.calls() == []


def test_harness_web__when_the_settings_file_variable_is_relative__then_compose_passes_the_file_the_host_read(
    project, web_environ, stand_in_docker
):
    write_settings_file(project, '{"refresh_seconds": 3}\n')

    started = run_web(project, {**web_environ, "HARNESS_WEB_SETTINGS_FILE": str(SETTINGS_FILE)})  # read from the project folder

    assert started.exit_code == 0, started
    (up,) = stand_in_docker.up_calls()
    assert up["variables"]["HARNESS_WEB_SETTINGS_FILE"] == str((project / SETTINGS_FILE).resolve())


def settings_file_of_size(project: Path, size: int) -> Path:
    settings = '{"refresh_seconds": 3}'
    return write_settings_file(project, settings + " " * (size - len(settings)))


def test_harness_web__when_the_settings_file_is_as_large_as_the_limit__then_it_starts_compose(project, web_environ, stand_in_docker):
    settings_file_of_size(project, SETTINGS_FILE_BYTE_LIMIT)

    started = run_web(project, web_environ)

    assert started.exit_code == 0, started
    assert len(stand_in_docker.up_calls()) == 1


def test_harness_web__when_the_settings_file_is_one_byte_over_the_limit__then_it_refuses_naming_the_limit(
    project, web_environ, stand_in_docker
):
    settings_file = settings_file_of_size(project, SETTINGS_FILE_BYTE_LIMIT + 1)

    refused = run_web(project, web_environ)

    assert refused.exit_code == 2, refused
    assert all(part in refused.stderr for part in (str(settings_file), f"larger than {SETTINGS_FILE_BYTE_LIMIT} bytes", SETTINGS_FILE_MAY_BE_WRITTEN)), refused
    assert stand_in_docker.calls() == []


@pytest.mark.skipif(
    os.geteuid() == 0, reason="REL-045 quality review: chmod(0) does not deny root, so this test would not remove the permission it needs"
)
@pytest.mark.parametrize("locked", ["the file", "its folder"])
def test_harness_web__when_the_settings_file_cannot_be_read_for_lack_of_permission__then_it_refuses_saying_so(
    project, web_environ, stand_in_docker, locked
):
    state = project / ".harness" / "state"
    settings_file = state / "settings folder" / "harness-web.json"
    settings_file.parent.mkdir(parents=True)
    settings_file.write_text('{"refresh_seconds": 3}\n')
    locked_path = settings_file if locked == "the file" else settings_file.parent
    locked_path.chmod(0)

    try:
        refused = run_web(project, {**web_environ, "HARNESS_WEB_SETTINGS_FILE": str(settings_file)})
    finally:
        locked_path.chmod(0o755)

    assert refused.exit_code == 2, refused
    assert all(part in refused.stderr for part in (str(settings_file), "cannot be read", "Permission denied")), refused
    assert "Traceback" not in refused.stderr and "not a regular file" not in refused.stderr
    assert stand_in_docker.calls() == []


def test_harness_web__when_the_system_fails_the_settings_file_for_another_reason__then_it_gives_that_reason_not_the_link_sentence(
    project, web_environ, stand_in_docker
):
    too_long = project / ".harness" / "state" / ("n" * (MAX_FILE_NAME_LENGTH + 1))
    too_long.parent.mkdir(parents=True)

    refused = run_web(project, {**web_environ, "HARNESS_WEB_SETTINGS_FILE": str(too_long)})

    assert refused.exit_code == 2, refused
    assert all(part in refused.stderr for part in (str(too_long), "cannot be read", os.strerror(errno.ENAMETOOLONG))), refused
    assert "not a regular file" not in refused.stderr
    assert stand_in_docker.calls() == []


def test_harness_web__when_the_settings_file_is_the_state_folder_itself__then_it_refuses_as_no_regular_file(
    project, web_environ, stand_in_docker
):
    state = project / ".harness" / "state"
    state.mkdir()

    refused = run_web(project, {**web_environ, "HARNESS_WEB_SETTINGS_FILE": str(state)})

    assert refused.exit_code == 2, refused
    assert all(part in refused.stderr for part in (str(state), "not a regular file")), refused
    assert "Traceback" not in refused.stderr
    assert stand_in_docker.calls() == []


def test_harness_web__when_its_memory_folder_holds_no_modules__then_it_starts_nothing_and_names_the_folder(
    project, web_environ, stand_in_docker
):
    not_a_memory = project / NO_MEMORY_FOLDER
    not_a_memory.mkdir()
    (not_a_memory / "notes.md").write_text("mine\n")

    refused = run_web(project, web_environ, "--memory", str(not_a_memory))

    assert refused.exit_code == 2, refused
    assert all(part in refused.stderr for part in ("--memory", str(not_a_memory), "modules/")), refused
    assert stand_in_docker.calls() == []


@pytest.mark.parametrize(
    ("variables", "named"),
    [({WEB_VARIABLE: "abc"}, ("HELM_WEB_PORT", "18766")), ({API_VARIABLE: "70000"}, ("HELM_API_PORT", "18767"))],
    ids=["not a number", "above 65535"],
)
def test_harness_web__when_a_port_variable_is_no_port__then_it_refuses_naming_the_variable_and_its_default(
    project, web_environ, stand_in_docker, variables, named
):
    refused = run_web(project, {**web_environ, **variables})

    assert refused.exit_code == 2, refused
    assert all(fragment in refused.stderr for fragment in named), refused.stderr
    assert "Traceback" not in refused.stderr
    assert stand_in_docker.up_calls() == []


def test_harness_web__when_both_port_variables_name_one_port__then_it_refuses_asking_for_different_ports(
    project, web_environ, stand_in_docker
):
    refused = run_web(project, {**web_environ, WEB_VARIABLE: "19000", API_VARIABLE: "19000"})

    assert refused.exit_code == 2, refused
    assert all(fragment in refused.stderr for fragment in ("HELM_WEB_PORT and HELM_API_PORT", "different ports")), refused.stderr
    assert stand_in_docker.up_calls() == []


@pytest.mark.parametrize(
    ("variables", "settings_text", "named"),
    [({"HARNESS_WEB_PORT": "19000"}, None, "HARNESS_WEB_PORT"), ({}, '{"port": 19000}\n', "port in the settings file")],
    ids=["HARNESS_WEB_PORT", "port in harness-web.json"],
)
def test_harness_web__when_an_old_port_setting_is_given__then_it_refuses_naming_the_new_variables(
    project, web_environ, stand_in_docker, variables, settings_text, named
):
    if settings_text is not None:
        (project / SETTINGS_FILE).parent.mkdir(parents=True, exist_ok=True)
        (project / SETTINGS_FILE).write_text(settings_text)

    refused = run_web(project, {**web_environ, **variables})

    assert refused.exit_code == 2, refused
    assert all(fragment in refused.stderr for fragment in (named, "HELM_WEB_PORT", "HELM_API_PORT")), refused.stderr
    assert stand_in_docker.up_calls() == []


def test_harness_web__when_a_port_is_taken__then_it_refuses_naming_the_variable_that_sets_it(project, web_environ, stand_in_docker):
    with socket.create_server((LOOPBACK, 0)) as taken:
        port = taken.getsockname()[1]
        refused = run_web(project, {**web_environ, WEB_VARIABLE: str(port)})

    assert refused.exit_code == 2, refused
    assert f"port {port} on 127.0.0.1 is in use" in refused.stderr
    assert "HELM_WEB_PORT" in refused.stderr
    assert stand_in_docker.up_calls() == []


def test_harness_web__when_the_owner_key_is_exported_in_the_shell__then_it_refuses_saying_the_key_comes_from_dot_env(
    project, web_environ, stand_in_docker
):
    refused = run_web(project, {**web_environ, KEY_NAME: "invented-shell-key-" + "k" * 32})

    assert refused.exit_code == 2, refused
    assert KEY_NAME in refused.stderr
    assert str(project / ".env") in refused.stderr
    assert "invented-shell-key" not in refused.stderr
    assert stand_in_docker.up_calls() == []


@pytest.mark.parametrize(
    ("variable", "fragment"),
    [("HARNESS_WEB_WORKSPACE_ROOT", "HARNESS_WEB_WORKSPACE_ROOT"), ("HARNESS_WEB_SETTINGS_FILE", "outside the state folder")],
    ids=["a workspace root elsewhere", "a settings file outside the state folder"],
)
def test_harness_web__when_a_path_setting_names_a_folder_the_containers_cannot_see__then_it_refuses_naming_the_setting(
    project, web_environ, stand_in_docker, tmp_path, variable, fragment
):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    value = str(elsewhere) if variable == "HARNESS_WEB_WORKSPACE_ROOT" else str(elsewhere / "settings.json")

    refused = run_web(project, {**web_environ, variable: value})

    assert refused.exit_code == 2, refused
    assert fragment in refused.stderr
    assert value in refused.stderr
    assert stand_in_docker.calls() == []


def test_harness_web__when_the_memory_is_a_linked_worktree__then_it_refuses_naming_its_git_folder(
    project, web_environ, stand_in_docker, git_environ, tmp_path
):
    main_memory = make_repo(tmp_path / "main memory", git_environ, MEMORY_FILES)
    worktree = tmp_path / "memory worktree"
    git_output(ToolRunner(git_environ), main_memory, "worktree", "add", "--detach", str(worktree))

    refused = run_web(project, web_environ, "--memory", str(worktree))

    assert refused.exit_code == 2, refused
    assert str((main_memory / ".git").resolve()) in refused.stderr
    assert all(part in refused.stderr for part in ("outside the memory folder", "not a linked worktree or a submodule")), refused
    assert stand_in_docker.calls() == []


def test_harness_web__when_the_memory_is_a_folder_inside_another_repository__then_it_refuses_naming_that_repository(
    project, web_environ, stand_in_docker, git_environ, tmp_path
):
    outer = make_repo(tmp_path / "outer repository", git_environ, {"inner memory/STANDARD.md": "# STANDARD\n"})

    refused = run_web(project, web_environ, "--memory", str(outer / "inner memory"))

    assert refused.exit_code == 2, refused
    assert str(outer.resolve()) in refused.stderr
    assert "not a repository of its own" in refused.stderr
    assert "main checkout" not in refused.stderr
    assert stand_in_docker.calls() == []


class OverlapCase(BaseModel):
    """What a test gives `harness web` to make the two folders overlap, and the reason and the fix its refusal must name."""

    model_config = ConfigDict(frozen=True)

    arguments: list[str]
    reason: str
    fix: str


def state_dir_inside_the_memory(project: Path, git_environ: dict[str, str]) -> OverlapCase:
    settings = json.loads((project / PROJECT_FILE).read_text())
    (project / PROJECT_FILE).write_text(json.dumps({**settings, "state_dir": "helm-memory/state"}))
    return OverlapCase(arguments=[], reason="its control-pane folder, which the Control Plane's containers may write, would let them "
                       "write the memory", fix="set state_dir in .harness/project.json")


def memory_inside_the_state_folder(project: Path, git_environ: dict[str, str]) -> OverlapCase:
    memory = make_repo(project / ".harness" / "state" / "memory copy", git_environ, MEMORY_FILES)
    return OverlapCase(arguments=["--memory", str(memory)], reason="the memory's read-only mount would sit inside the state folder's mounts",
                       fix="give --memory a folder outside the state folder")


@pytest.mark.parametrize(
    "case", [state_dir_inside_the_memory, memory_inside_the_state_folder],
    ids=["state_dir inside the memory", "--memory inside the state folder"],
)
def test_harness_web__when_the_state_folder_and_the_memory_lie_one_inside_the_other__then_it_refuses_naming_both(
    project, web_environ, stand_in_docker, git_environ, case
):
    overlap = case(project, git_environ)
    memory_before = project_files(project / MEMORY_FOLDER)

    refused = run_web(project, web_environ, *overlap.arguments)

    assert refused.exit_code == 2, refused
    assert overlap.reason in refused.stderr
    assert overlap.fix in refused.stderr
    assert "state folder" in refused.stderr and "memory" in refused.stderr
    assert stand_in_docker.calls() == []
    assert project_files(project / MEMORY_FOLDER) == memory_before


@pytest.mark.parametrize("shell_variables", [{}, {"COMPOSE_PROJECT_NAME": "shared-name"}], ids=["no compose name", "a compose name"])
def test_harness_web__when_every_check_passes__then_it_runs_compose_up_for_this_project_with_its_variables(
    project, web_environ, stand_in_docker, shell_variables
):
    started = run_web(project, {**web_environ, **shell_variables})  # compose ranks the shell's name above the file's, never above -p

    assert started.exit_code == 0, started
    (up,) = stand_in_docker.up_calls()
    folder = str(project / "harness" / "control_plane")  # the project's folder holds a space: it must stay one word
    stack = stack_name(project, project / MEMORY_FOLDER)
    assert up["words"] == ["compose", "-p", stack, "--project-directory", folder, "-f", f"{folder}/compose.yaml", "up",
                           "--abort-on-container-exit"]
    assert up["cwd"] == folder
    variables = up["variables"]
    assert (variables["HELM_WEB_PORT"], variables["HELM_API_PORT"]) == (web_environ[WEB_VARIABLE], web_environ[API_VARIABLE])
    assert variables["HELM_CP_PROJECT"] == str(project)
    assert variables["HELM_CP_MEMORY"] == str(project / MEMORY_FOLDER)
    assert variables["HELM_CP_STATE"] == str(project / ".harness" / "state")
    assert f"Control Plane: http://127.0.0.1:{web_environ[WEB_VARIABLE]}/" in started.stdout.splitlines()


def test_harness_web__when_a_port_variable_is_a_number_typed_loosely__then_compose_gets_the_checked_integer(
    project, web_environ, stand_in_docker
):
    web_port, api_port = int(web_environ[WEB_VARIABLE]), int(web_environ[API_VARIABLE])

    started = run_web(project, {**web_environ, WEB_VARIABLE: f" {web_port} ", API_VARIABLE: f"{api_port}.0"})

    assert started.exit_code == 0, started
    (up,) = stand_in_docker.up_calls()
    assert (up["variables"]["HELM_WEB_PORT"], up["variables"]["HELM_API_PORT"]) == (str(web_port), str(api_port))


def test_harness_web__when_the_project_has_no_state_folder_yet__then_it_makes_it_before_compose_mounts_it(
    project, web_environ, stand_in_docker
):
    state = project / ".harness" / "state"
    assert not state.exists()  # a project installed a moment ago, before any session wrote there

    started = run_web(project, web_environ)

    assert started.exit_code == 0, started
    assert state.is_dir()


@pytest.mark.parametrize("with_dot_env", [False, True], ids=["no .env", "a .env"])
def test_harness_web__when_the_project_has_a_dot_env__then_only_then_the_owner_key_file_is_passed_to_compose(
    project, web_environ, stand_in_docker, with_dot_env
):
    if with_dot_env:
        (project / ".env").write_text(f"{KEY_NAME}=invented-file-key-" + "k" * 32 + "\n")

    started = run_web(project, web_environ)

    assert started.exit_code == 0, started
    (up,) = stand_in_docker.up_calls()
    folder = str(project / "harness" / "control_plane")
    files = [word for word in up["words"] if word.endswith(".yaml")]
    assert files == [f"{folder}/compose.yaml", *([f"{folder}/compose.owner-key.yaml"] if with_dot_env else [])]


def test_harness_web__when_the_container_left_a_link_in_the_state_folder__then_the_calls_folder_is_made_without_following_it(
    project, web_environ, stand_in_docker, tmp_path
):
    state = project / ".harness" / "state"
    state.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (state / "control-pane").symlink_to(outside, target_is_directory=True)

    started = run_web(project, web_environ)

    assert started.exit_code == 0, started
    assert list(outside.iterdir()) == []
    assert (state / "control-pane").is_dir() and not (state / "control-pane").is_symlink()
    assert calls_folder(project).is_dir()


class HostCodeCase(BaseModel):
    """A `state_dir` that reaches what the host runs, and the folder (under the project) the refusal must name."""

    model_config = ConfigDict(frozen=True)

    state_dir: str
    protected: str


def state_dir_is_the_git_folder(project: Path) -> HostCodeCase:
    return HostCodeCase(state_dir=".git", protected=".git")


def state_dir_lies_in_the_harness_folder(project: Path) -> HostCodeCase:
    return HostCodeCase(state_dir="harness/control_plane", protected="harness")


def state_dir_is_a_link_to_the_project(project: Path) -> HostCodeCase:
    (project / "alias").symlink_to(project, target_is_directory=True)
    return HostCodeCase(state_dir="alias", protected=".git")  # the project holds both; the first found is named


def state_dir_is_the_claude_folder(project: Path) -> HostCodeCase:
    return HostCodeCase(state_dir=".claude", protected=".claude")


@pytest.mark.parametrize(
    "case",
    [state_dir_is_the_git_folder, state_dir_lies_in_the_harness_folder, state_dir_is_a_link_to_the_project, state_dir_is_the_claude_folder],
    ids=[".git", "inside harness/", "a link to the project folder", ".claude"],
)
def test_harness_web__when_the_state_folder_is_or_holds_what_the_host_runs__then_it_refuses_naming_the_folder_and_the_fix(
    project, web_environ, stand_in_docker, case
):
    host_code = case(project)
    settings = json.loads((project / PROJECT_FILE).read_text())
    (project / PROJECT_FILE).write_text(json.dumps({**settings, "state_dir": host_code.state_dir}))

    refused = run_web(project, web_environ)

    assert refused.exit_code == 2, refused
    assert CONTAINERS_WRITE_BELOW_STATE in refused.stderr
    assert "such as .harness/state" in refused.stderr
    assert f"is, lies inside or holds {project / host_code.protected}, which the host runs" in refused.stderr
    assert stand_in_docker.calls() == []


def docker_absent(web_environ, stand_in_docker, tmp_path):
    environ = path_without(web_environ, frozenset({"docker"}), tmp_path / "no-docker-bin")
    return environ, ("docker is not on PATH", "Docker Engine 28 or newer with the compose plugin")


def compose_missing(web_environ, stand_in_docker, tmp_path):
    stand_in_docker.answer(compose_exit=1, compose_error="docker: 'compose' is not a docker command.\n")
    return web_environ, ("docker compose is not available", "'compose' is not a docker command", "docs.docker.com/compose/install")


def daemon_down(web_environ, stand_in_docker, tmp_path):
    stand_in_docker.answer(info=None)
    return web_environ, ("the docker daemon is not running", "Cannot connect to the Docker daemon")


def rootless_daemon(web_environ, stand_in_docker, tmp_path):
    stand_in_docker.answer(info={**DEFAULT_INFO, "SecurityOptions": ["name=seccomp,profile=builtin", "name=rootless"]})
    return web_environ, ("docker runs rootless or with user-namespace remapping", "name=rootless", "rootful Docker Engine or Docker Desktop")


@pytest.mark.parametrize(
    "case", [docker_absent, compose_missing, daemon_down, rootless_daemon],
    ids=["docker absent", "compose fails", "daemon unreachable", "a rootless daemon"],
)
def test_harness_web__when_docker_is_unusable__then_it_refuses_naming_the_fix_and_starts_nothing(
    project, web_environ, stand_in_docker, tmp_path, case
):
    environ, fragments = case(web_environ, stand_in_docker, tmp_path)

    refused = run_web(project, environ)

    assert refused.exit_code == 2, refused
    assert all(fragment in refused.stderr for fragment in fragments), refused.stderr
    assert stand_in_docker.up_calls() == []


def test_harness_web__when_a_linux_engine_is_older_than_28__then_it_is_refused_naming_the_version(project, web_environ, stand_in_docker):
    stand_in_docker.answer(info={**DEFAULT_INFO, "OperatingSystem": "Ubuntu 24.04", "ServerVersion": "27.5.1"})

    refused = run_web(project, web_environ)

    assert refused.exit_code == 2, refused
    assert "upgrade to Docker Engine 28 or newer" in refused.stderr and "27.5.1" in refused.stderr
    assert stand_in_docker.up_calls() == []


def test_harness_web__when_docker_desktop_runs_an_engine_older_than_28__then_it_starts_compose(project, web_environ, stand_in_docker):
    stand_in_docker.answer(info={**DEFAULT_INFO, "OperatingSystem": "Docker Desktop", "ServerVersion": "27.5.1"})

    started = run_web(project, web_environ)

    assert started.exit_code == 0, started
    assert len(stand_in_docker.up_calls()) == 1


def test_harness_web__when_the_daemon_gives_no_server_version__then_it_refuses_as_a_daemon_that_is_not_running(
    project, web_environ, stand_in_docker
):
    stand_in_docker.answer(info={**DEFAULT_INFO, "ServerVersion": ""})

    refused = run_web(project, web_environ)

    assert refused.exit_code == 2, refused
    assert "the docker daemon is not running (docker info gave no readable answer)" in refused.stderr
    assert "OSType" not in refused.stderr  # not the whole JSON line docker printed
    assert stand_in_docker.up_calls() == []


def test_harness_web__when_a_linux_engine_s_version_is_not_a_number__then_it_is_refused_as_unchecked_against_28(
    project, web_environ, stand_in_docker
):
    stand_in_docker.answer(info={**DEFAULT_INFO, "OperatingSystem": "Ubuntu 24.04", "ServerVersion": "dev"})

    refused = run_web(project, web_environ)

    assert refused.exit_code == 2, refused
    assert "dev" in refused.stderr and "cannot be checked against 28" in refused.stderr
    assert stand_in_docker.up_calls() == []


def test_harness_web__when_docker_desktop_s_engine_version_is_not_a_number__then_it_starts_compose(project, web_environ, stand_in_docker):
    stand_in_docker.answer(info={**DEFAULT_INFO, "OperatingSystem": "Docker Desktop", "ServerVersion": "dev"})

    started = run_web(project, web_environ)

    assert started.exit_code == 0, started
    assert len(stand_in_docker.up_calls()) == 1


def test_harness_web_check__when_docker_is_not_on_path__then_it_names_the_missing_docker_not_a_compose_file_that_does_not_render(
    project, web_environ, tmp_path
):
    environ = path_without(web_environ, frozenset({"docker"}), tmp_path / "no-docker-bin")

    checked = run_web(project, environ, "check")

    assert checked.exit_code == 1, checked
    assert "cannot serve: docker is not on PATH" in checked.stdout, checked
    assert "does not render" not in checked.stdout


def test_harness_web_check__when_a_mount_is_refused_and_docker_is_missing__then_it_names_the_mount_first_as_a_start_does(
    project, web_environ, tmp_path
):
    project_file = project / PROJECT_FILE
    project_file.write_text(json.dumps({**json.loads(project_file.read_text()), "state_dir": f"{MEMORY_FOLDER}/state"}))
    environ = path_without(web_environ, frozenset({"docker"}), tmp_path / "no-docker-bin")

    checked = run_web(project, environ, "check")

    assert checked.exit_code == 1, checked
    assert "lies inside the memory" in checked.stdout, checked
    assert "docker is not on PATH" not in checked.stdout


# One container as `docker compose -p NAME ps --format json` prints it: one JSON object per line.
# TargetPort is the container's own port, not the one on the host, so a read of the wrong field names a different address.
WEB_CONTAINER = {"Service": "web", "State": "running", "Publishers": [{"URL": "127.0.0.1", "TargetPort": 5173, "PublishedPort": 19123, "Protocol": "tcp"}]}
API_CONTAINER = {"Service": "api", "State": "running", "Publishers": [{"URL": "127.0.0.1", "TargetPort": 8000, "PublishedPort": 19124, "Protocol": "tcp"}]}


def with_publisher(container: dict[str, object], **changes: object) -> dict[str, object]:
    """The container with its one publisher's fields changed, named as Docker names them."""
    return {**container, "Publishers": [{**container["Publishers"][0], **changes}]}


@pytest.mark.parametrize(
    "ps_lines", [[API_CONTAINER, WEB_CONTAINER], [[API_CONTAINER, WEB_CONTAINER]]],  # the stand-in prints each item on a line
    ids=["one object per line", "one array"],
)
def test_unlock__when_docker_publishes_the_web_port__then_it_prints_a_code_and_the_address_for_that_port(project, web_environ, stand_in_docker, ps_lines):
    (project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")
    stand_in_docker.answer(ps=ps_lines)

    unlocked = run_unlock(project, web_environ)

    assert unlocked.exit_code == 0, unlocked
    assert [int(found) for found in UNLOCK_URL.findall(unlocked.stdout)] == [19123]
    assert UNLOCK_CODE.search(unlocked.stdout) is not None
    (asked,) = [call for call in stand_in_docker.calls() if "ps" in call["words"]]
    assert asked["words"][:3] == ["compose", "-p", stack_name(project, project / MEMORY_FOLDER)]


def test_unlock__when_given_another_memory__then_it_asks_docker_for_that_memory_s_stack_and_prints_its_code(
    project, web_environ, stand_in_docker, git_environ
):
    (project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")
    memory_copy = make_repo(project / "memory copy", git_environ, MEMORY_FILES)
    stand_in_docker.answer(ps=[API_CONTAINER, WEB_CONTAINER])

    unlocked = run_unlock(project, web_environ, "--memory", "./memory copy/")

    assert unlocked.exit_code == 0, unlocked
    assert UNLOCK_CODE.search(unlocked.stdout) is not None
    (asked,) = [call for call in stand_in_docker.calls() if "ps" in call["words"]]
    assert asked["words"][:3] == ["compose", "-p", stack_name(project, memory_copy)]


@pytest.mark.parametrize("published_port", [-1, MAX_PORT + 1], ids=["below the ports", "above the ports"])
def test_unlock__when_docker_names_a_port_that_is_no_port__then_it_reads_no_stack_and_ends_in_no_traceback(
    project, web_environ, stand_in_docker, published_port
):
    (project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")
    stand_in_docker.answer(ps=[API_CONTAINER, with_publisher(WEB_CONTAINER, PublishedPort=published_port)])

    unlocked = run_unlock(project, web_environ)

    assert unlocked.exit_code == 2, unlocked
    assert "is not running for" in unlocked.stderr and "Traceback" not in unlocked.stderr
    assert "Unlock code" not in unlocked.stdout


def test_unlock__when_the_web_port_is_published_on_every_interface__then_it_is_not_named_as_the_address(project, web_environ, stand_in_docker):
    (project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")
    stand_in_docker.answer(ps=[API_CONTAINER, with_publisher(WEB_CONTAINER, URL="0.0.0.0")])

    unlocked = run_unlock(project, web_environ)

    assert unlocked.exit_code == 2, unlocked
    assert "is not running for" in unlocked.stderr
    assert "Unlock code" not in unlocked.stdout


def test_unlock__when_the_workspace_variable_names_another_folder__then_it_refuses_as_harness_web_does_and_prints_no_code(
    project, web_environ, stand_in_docker, tmp_path
):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")  # a key the API, which reads <project>/.env, does not hold
    stand_in_docker.answer(ps=[API_CONTAINER, WEB_CONTAINER])

    unlocked = run_unlock(project, {**web_environ, "HARNESS_WEB_WORKSPACE_ROOT": str(elsewhere)})

    assert unlocked.exit_code == 2, unlocked
    assert all(part in unlocked.stderr for part in ("HARNESS_WEB_WORKSPACE_ROOT", str(elsewhere), "unset it")), unlocked
    assert "Unlock code" not in unlocked.stdout
    assert stand_in_docker.calls() == []


def test_unlock__when_no_stack_runs_for_this_project__then_it_refuses_saying_how_to_go_on_and_prints_no_code(project, web_environ, stand_in_docker):
    (project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")

    unlocked = run_unlock(project, web_environ)

    assert unlocked.exit_code == 2, unlocked
    assert "is not running for" in unlocked.stderr and "start it with: harness web" in unlocked.stderr
    assert "Unlock code" not in unlocked.stdout


def test_unlock__when_docker_is_not_on_path__then_it_reads_not_running_and_prints_no_code(project, web_environ, tmp_path):
    (project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")
    environ = path_without(web_environ, frozenset({"docker"}), tmp_path / "no-docker-bin")

    unlocked = run_unlock(project, environ)

    assert unlocked.exit_code == 2, unlocked
    assert "is not running for" in unlocked.stderr and "Traceback" not in unlocked.stderr
    assert "Unlock code" not in unlocked.stdout


def test_unlock__when_the_owner_key_is_exported_in_the_shell__then_it_refuses_saying_the_key_comes_from_dot_env(project, web_environ, stand_in_docker):
    unlocked = run_unlock(project, {**web_environ, KEY_NAME: "invented-shell-key-" + "k" * 32})

    assert unlocked.exit_code == 2, unlocked
    assert str(project / ".env") in unlocked.stderr and "invented-shell-key" not in unlocked.stderr
    assert stand_in_docker.calls() == []


@pytest.mark.parametrize("key", [None, "k" * (MIN_KEY_BYTES - 1)], ids=["no key", "a key of 31 bytes"])
def test_unlock__when_there_is_no_owner_key__then_it_prints_no_code_but_where_to_add_one(project, web_environ, key):
    if key is not None:
        (project / ".env").write_text(f"{KEY_NAME}={key}\n")

    unlocked = run_unlock(project, web_environ)

    assert (unlocked.exit_code, unlocked.stdout) == (1, ""), unlocked
    assert all(part in unlocked.stderr for part in (KEY_NAME, str(project / ".env"))), unlocked
    assert key is None or key not in unlocked.stderr


@pytest.mark.parametrize(("text", "problem"), UNREADABLE_SETTINGS_FILES, ids=UNREADABLE_SETTINGS_FILE_IDS)
def test_unlock__when_its_settings_file_is_not_a_json_object__then_it_refuses_in_one_line_naming_the_file(project, web_environ, text, problem):
    settings_file = write_settings_file(project, text)

    unlocked = run_unlock(project, web_environ)

    assert (unlocked.exit_code, unlocked.stdout) == (2, ""), unlocked
    assert unlocked.stderr.splitlines() == [unlocked.stderr.rstrip("\n")], unlocked
    assert all(part in unlocked.stderr for part in (str(settings_file), problem, "correct it")), unlocked


@pytest.mark.parametrize(
    ("arguments", "settings_text", "named"),
    [(("--memory", NO_MEMORY_FOLDER), None, "harness web unlock: --memory: "), ((), '{"refresh_seconds": -1}\n', "harness web unlock: refresh_seconds: ")],
    ids=["--memory that is no memory folder", "a settings file's negative refresh"],
)
def test_unlock__when_a_setting_is_no_valid_value__then_it_refuses_in_one_line_naming_it_as_typed(project, web_environ, arguments, settings_text, named):
    (project / NO_MEMORY_FOLDER).mkdir()
    if settings_text is not None:
        write_settings_file(project, settings_text)

    unlocked = run_unlock(project, web_environ, *arguments)

    assert (unlocked.exit_code, unlocked.stdout) == (2, ""), unlocked
    assert unlocked.stderr.splitlines() == [unlocked.stderr.rstrip("\n")], unlocked
    assert unlocked.stderr.startswith(named), unlocked


@pytest.mark.parametrize(
    ("containers", "where"), [([API_CONTAINER, WEB_CONTAINER], " at http://127.0.0.1:19123/"), ([API_CONTAINER], "")],
    ids=["the front end and the API run", "only the API runs"],
)
def test_harness_web__when_docker_lists_this_stack_as_running__then_it_refuses_naming_the_address_and_the_command_that_stops_it(
    project, web_environ, stand_in_docker, containers, where
):
    stand_in_docker.answer(ps=containers)

    refused = run_web(project, web_environ)

    name = stack_name(project, project / MEMORY_FOLDER)
    assert refused.exit_code == 2, refused
    assert f"is already running{where}; stop it with Ctrl-C" in refused.stderr
    assert f"docker compose -p {name} down" in refused.stderr
    assert stand_in_docker.up_calls() == []


def test_harness_web__when_this_stack_holds_the_ports__then_the_refusal_names_the_stack_and_not_a_port_in_use(
    project, web_environ, stand_in_docker
):
    stand_in_docker.answer(ps=[API_CONTAINER, WEB_CONTAINER])
    with socket.create_server((LOOPBACK, 0)) as held:  # what the running stack's own published port looks like from outside
        refused = run_web(project, {**web_environ, WEB_VARIABLE: str(held.getsockname()[1])})

    assert refused.exit_code == 2, refused
    assert "already running" in refused.stderr
    assert "is in use" not in refused.stderr


def beat_count(calls: Path) -> int:
    try:
        return int((calls / BEAT_FILE).read_text())
    except (OSError, ValueError):
        return 0


def leave_a_call(calls: Path, call_id: str) -> CliResult:
    """A call as the API leaves it (the call, then its marker), and what the relay answers once it is served."""
    (calls / f"{call_id}.call").write_text("{}")
    (calls / f"{call_id}.sent").write_text("")
    wait_until((calls / f"{call_id}.result").is_file, START_SECONDS, "the relay answering the call")
    return CliResult.model_validate_json((calls / f"{call_id}.result").read_text())


def test_harness_web__when_a_second_start_finds_the_stack_held__then_it_is_refused_before_it_starts_or_empties_anything(
    project, web_environ, stand_in_docker, start_door
):
    stand_in_docker.answer(up="wait")  # the first start is in its build: compose up has not returned
    start_door(project, web_environ)
    calls = calls_folder(project)
    wait_until(lambda: len(stand_in_docker.up_calls()) == 1, START_SECONDS, "the first start reaching compose up")
    (calls / "kept.result").write_text("only the first start's folder holds this")

    second = start_door(project, web_environ)

    assert second.wait_until_ended() == 2, second.output()
    assert "already starting or serving" in second.output()
    assert len(stand_in_docker.up_calls()) == 1
    assert (calls / "kept.result").is_file()


def test_harness_web__when_compose_runs__then_a_call_left_in_its_folder_is_answered(project, web_environ, stand_in_docker, start_door):
    stand_in_docker.answer(up="wait")
    start_door(project, web_environ)
    calls = calls_folder(project)
    wait_until(lambda: beat_count(calls) >= 2, START_SECONDS, "two beats of the relay")

    answer = leave_a_call(calls, "a1")

    assert (answer.status, "could not be read" in answer.reason) == ("refused", True)


def test_harness_web__when_it_is_stopped__then_its_calls_folder_is_left_empty(project, web_environ, stand_in_docker, start_door):
    stand_in_docker.answer(up="wait")
    door = start_door(project, web_environ)
    calls = calls_folder(project)
    wait_until(lambda: beat_count(calls) >= 1, START_SECONDS, "the relay beating")
    leave_a_call(calls, "a1")

    door.process.send_signal(signal.SIGTERM)

    assert door.wait_until_ended() == 0, door.output()
    assert list(calls.iterdir()) == []


def test_harness_web__when_the_memory_differs__then_its_stack_and_its_calls_folder_are_its_own(
    project, web_environ, stand_in_docker, start_door, git_environ
):
    stand_in_docker.answer(up="wait")
    memory_copy = make_repo(project / "memory copy", git_environ, MEMORY_FILES)
    copy_web_port, copy_api_port = free_ports(2)  # two panes on one machine publish different ports, and a start probes its own
    start_door(project, web_environ)
    start_door(project, {**web_environ, WEB_VARIABLE: str(copy_web_port), API_VARIABLE: str(copy_api_port)}, "--memory", str(memory_copy))
    wait_until(lambda: len(stand_in_docker.up_calls()) == 2, START_SECONDS, "both stacks reaching compose up")
    own, copy = calls_folder(project), calls_folder(project, memory_copy)

    wait_until(lambda: beat_count(own) >= 1 and beat_count(copy) >= 1, START_SECONDS, "both relays beating")

    names = {call["variables"]["HELM_CP_NAME"] for call in stand_in_docker.up_calls()}
    assert len(names) == 2


def put_a_file_in_its_place(calls: Path) -> None:
    calls.rename(calls.with_name("calls moved away"))
    calls.write_text("a file where the calls folder belongs")


def move_it_away(calls: Path) -> None:
    calls.rename(calls.with_name("calls moved away"))


@pytest.mark.parametrize("take_away", [move_it_away, put_a_file_in_its_place], ids=["moved away", "replaced by a file"])
def test_harness_web__when_the_container_takes_the_calls_folder_away_while_it_runs__then_the_loop_goes_on_and_serves_the_next_call(
    project, web_environ, stand_in_docker, start_door, take_away
):
    stand_in_docker.answer(up="wait")
    door = start_door(project, web_environ)
    calls = calls_folder(project)
    wait_until(lambda: beat_count(calls) >= 2, START_SECONDS, "two beats of the relay")

    take_away(calls)

    wait_until(lambda: calls.is_dir() and beat_count(calls) >= 1, START_SECONDS, "the relay making its folder again and beating")
    assert leave_a_call(calls, "b1").status == "refused"
    assert door.process.poll() is None, door.output()


@pytest.mark.skipif(
    os.geteuid() == 0, reason="REL-045 quality review: chmod(0) does not deny root, so this test would not remove the permission it needs"
)
def test_harness_web__when_the_container_makes_the_calls_folder_unreachable__then_the_loop_says_so_and_serves_again_once_it_is_not(
    project, web_environ, stand_in_docker, start_door
):
    stand_in_docker.answer(up="wait")
    door = start_door(project, web_environ)
    calls = calls_folder(project)
    wait_until(lambda: beat_count(calls) >= 2, START_SECONDS, "two beats of the relay")

    calls.chmod(0)
    try:
        wait_until(lambda: str(calls) in door.output(), START_SECONDS, "the loop naming the folder it cannot reach")
    finally:
        calls.chmod(0o700)

    assert leave_a_call(calls, "c1").status == "refused"
    assert door.process.poll() is None, door.output()


def test_harness_web__when_the_container_renames_owner_calls_while_it_runs__then_a_second_start_is_still_refused_and_the_first_keeps_its_calls(
    project, web_environ, stand_in_docker, start_door
):
    stand_in_docker.answer(up="wait")
    start_door(project, web_environ)
    calls = calls_folder(project)
    wait_until(lambda: beat_count(calls) >= 2, START_SECONDS, "two beats of the relay")
    calls.parent.rename(calls.parent.with_name("owner-calls moved away"))
    wait_until(lambda: calls.is_dir() and beat_count(calls) >= 1, START_SECONDS, "the relay making its folder again")
    (calls / "kept.result").write_text("only the first start's folder holds this")

    second = start_door(project, web_environ)

    assert second.wait_until_ended() == 2, second.output()
    assert "already starting or serving" in second.output()
    assert (calls / "kept.result").is_file()
    assert len(stand_in_docker.up_calls()) == 1


def plant_a_link_at_the_lock(lock: Path, outside: Path) -> Path:
    lock.parent.mkdir()
    lock.symlink_to(outside / "keep.txt")
    return lock


def plant_a_folder_at_the_lock(lock: Path, outside: Path) -> Path:
    lock.mkdir(parents=True)
    return lock


def plant_a_fifo_at_the_lock(lock: Path, outside: Path) -> Path:
    lock.parent.mkdir()
    os.mkfifo(lock)
    return lock


def plant_a_link_at_the_lock_folder(lock: Path, outside: Path) -> Path:
    lock.parent.symlink_to(outside, target_is_directory=True)
    return lock.parent


@pytest.mark.parametrize(
    "plant", [plant_a_link_at_the_lock, plant_a_folder_at_the_lock, plant_a_fifo_at_the_lock, plant_a_link_at_the_lock_folder],
    ids=["a link at the lock", "a folder at the lock", "a FIFO at the lock", "a link at the lock folder"],
)
def test_harness_web__when_the_lock_or_its_folder_is_not_what_it_makes__then_it_refuses_naming_it_and_unlinks_nothing(
    project, web_environ, stand_in_docker, tmp_path, plant
):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("not the host's to change")
    lock = lock_file(project)
    planted = plant(lock, outside)

    refused = run_web(project, web_environ)

    assert refused.exit_code == 2, refused
    assert all(part in refused.stderr for part in (str(lock.parent), planted.name, "run harness web again")), refused
    assert planted.is_symlink() == (plant in (plant_a_link_at_the_lock, plant_a_link_at_the_lock_folder)) and planted.exists()
    assert "[Errno" not in refused.stderr or plant is not plant_a_fifo_at_the_lock, refused
    assert {path.name: path.read_text() for path in outside.iterdir()} == {"keep.txt": "not the host's to change"}
    assert stand_in_docker.up_calls() == []


def test_harness_web__when_the_lock_folder_is_a_link_to_itself__then_it_refuses_naming_it_without_a_traceback(
    project, web_environ, stand_in_docker
):
    lock_folder = lock_file(project).parent
    lock_folder.symlink_to(lock_folder.name)  # only the owner can plant it: no folder can be reached through it

    refused = run_web(project, web_environ)

    assert refused.exit_code == 2, refused
    assert all(part in refused.stderr for part in (str(lock_folder), "run harness web again")), refused
    assert "Traceback" not in refused.stderr
    assert lock_folder.is_symlink()
    assert stand_in_docker.up_calls() == []


@pytest.mark.skipif(
    os.geteuid() == 0, reason="REL-045 quality review: chmod(0) does not deny root, so this test would not remove the permission it needs"
)
def test_harness_web__when_the_lock_of_a_running_stack_cannot_be_opened__then_it_refuses_with_the_reason_and_the_holder_keeps_it(
    project, web_environ, stand_in_docker, start_door
):
    stand_in_docker.answer(up="wait")
    start_door(project, web_environ)
    wait_until(lambda: len(stand_in_docker.up_calls()) == 1, START_SECONDS, "the first start reaching compose up")
    lock = lock_file(project)
    lock.chmod(0)

    try:
        refused = run_web(project, web_environ)
    finally:
        lock.chmod(0o600)
    again = run_web(project, web_environ)

    assert refused.exit_code == 2, refused
    assert all(part in refused.stderr for part in (str(lock.parent), "Permission denied")), refused
    assert (again.exit_code, "already starting or serving" in again.stderr) == (2, True), again
    assert len(stand_in_docker.up_calls()) == 1


def test_harness_web__when_a_link_hides_that_the_state_folder_holds_the_lock_folder__then_it_refuses_all_the_same(
    project, web_environ, stand_in_docker
):
    (project / ".harness").rename(project / "real harness")
    (project / ".harness").symlink_to(project / "real harness", target_is_directory=True)
    project_file = project / "real harness" / "project.json"
    project_file.write_text(json.dumps({**json.loads(project_file.read_text()), "state_dir": "real harness"}))

    refused = run_web(project, web_environ)

    assert refused.exit_code == 2, refused
    assert all(part in refused.stderr for part in ("where harness web keeps its locks", CONTAINERS_WRITE_BELOW_STATE)), refused
    assert stand_in_docker.calls() == []


def test_harness_web__when_the_state_folder_holds_the_lock_folder__then_it_refuses_naming_both_and_starts_nothing(
    project, web_environ, stand_in_docker
):
    project_file = project / PROJECT_FILE
    project_file.write_text(json.dumps({**json.loads(project_file.read_text()), "state_dir": ".harness"}))

    refused = run_web(project, web_environ)

    assert refused.exit_code == 2, refused
    assert all(part in refused.stderr for part in (str(project / ".harness"), str(lock_file(project).parent), "lock")), refused
    assert stand_in_docker.calls() == []


class ScriptedRelay:
    """A relay whose turns fail as scripted: the numbers (from 1) of the turns that cannot reach the folder."""

    calls = Path("owner-calls")

    def __init__(self, failing_turns: set[int]) -> None:
        self.failing_turns = failing_turns
        self.turns = 0

    def reach_folder(self) -> None:
        self.turns += 1
        if self.turns in self.failing_turns:
            raise OSError(errno.EACCES, "Permission denied")

    def beat(self) -> None:
        pass

    def serve_once(self) -> None:
        pass


class ChildForTurns:
    """A compose child that is running for a number of polls and has then ended."""

    def __init__(self, turns: int) -> None:
        self.polls_left = turns

    def poll(self) -> int | None:
        self.polls_left -= 1
        return None if self.polls_left >= 0 else 0


def test_relay_loop__when_turns_fail_one_after_another__then_it_says_so_once_for_each_run_of_failures(capsys):
    relay = ScriptedRelay(failing_turns={1, 2, 4})

    serve_relay_while_running(ChildForTurns(turns=5), relay)

    assert relay.turns == 5
    assert capsys.readouterr().err.count("Permission denied") == 2
