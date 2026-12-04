"""`harness web`: the Control Plane's two containers, run by docker compose once every check that can refuse has passed on the host."""

from __future__ import annotations

import hashlib
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Self

from pydantic import ValidationError

from harness_control_plane.launch.command_line import LAUNCH_PROGRAM, LaunchOptions, read_options, say_errors, settings_from_options
from harness_control_plane.launch.docker import docker_problems, published_web_port, run_tool, stack_containers
from harness_control_plane.launch.ports import (
    API_PORT_VARIABLE,
    WEB_PORT_VARIABLE,
    LaunchPorts,
    legacy_port_refusals,
    port_refusals,
    taken_port_refusals,
)
from harness_control_plane.launch.stack_lifetime import run_compose, start_relay, stop_relay, take_stack_lock
from harness_control_plane.layout import PROJECT_FOLDER_NAME, HarnessLayout
from harness_control_plane.models import FrozenModel
from harness_control_plane.origin import PublicOrigin
from harness_control_plane.owner.keys import ENV_FILE_NAME, shell_key_problem
from harness_control_plane.settings import WebSettings

STACK_PREFIX = "helm-cp-"
STACK_DIGITS = 12
CALLS_PARENT = Path("control-pane") / "owner-calls"
LOCK_FOLDER = "control-pane-locks"
COMPOSE_FILE = "compose.yaml"
OWNER_KEY_OVERLAY = "compose.owner-key.yaml"
SETTINGS_FILE_VARIABLE = "HARNESS_WEB_SETTINGS_FILE"
EXIT_REFUSED = 2
STACK_HELD = (
    "another harness web is already starting or serving the Control Plane of this project and memory folder; use that one, "
    "or stop it with Ctrl-C in its terminal, then run harness web again"
)
FOLDER_UNUSABLE = "{folder} cannot be used ({reason}); fix or remove what it names by hand, then run harness web again"
STATE_HOLDS_LOCKS = (
    "the state folder {state} is or holds {lock_folder}, where harness web keeps its locks, and the Control Plane's containers "
    "may write below the state folder, in its control-pane folder; point state_dir in .harness/project.json at a folder of its "
    "own, such as .harness/state"
)
GIT_FOLDER_NAME = ".git"
CLAUDE_FOLDER_NAME = ".claude"
URL_LINE = "Control Plane: {url}"
OWNER_LINE = "Owner: {owner_url} (unlock with harness web unlock)"
NOT_AN_INSTALLED_PROJECT = (
    "{project_file} is missing, so this is not an installed Helm project; install it with helm-kit install, then run harness web"
)
WORKSPACE_ELSEWHERE = "HARNESS_WEB_WORKSPACE_ROOT names {named}, but the Control Plane's containers see only this project; unset it"
SETTINGS_FILE_OUTSIDE_STATE = (
    "the settings file {settings_file} lies outside the state folder {state}, the only one the containers see; move it there"
)
NOT_ITS_OWN_REPOSITORY = (
    "the memory {memory} lies inside the git repository {toplevel} and is not a repository of its own, and the Control "
    "Plane's containers see only the memory folder, without that repository's git folder; make the memory a repository of its own"
)
# The kit's preflight.py copies this sentence and NOT_ITS_OWN_REPOSITORY, and the rule that picks them; change both.
GIT_FOLDER_OUTSIDE = (
    "the memory {memory} keeps its git folder at {git_folder}, outside the memory folder, and the Control Plane's containers "
    "see only the memory folder; make the memory a repository whose git folder lies inside it, such as its main checkout, "
    "not a linked worktree or a submodule"
)
STATE_INSIDE_MEMORY = (
    "the state folder {state} is or lies inside the memory {memory}, so its control-pane folder, which the Control Plane's "
    "containers may write, would let them write the memory; set state_dir in .harness/project.json to a folder outside the memory"
)
MEMORY_INSIDE_STATE = (
    "the memory {memory} lies inside the state folder {state}, so the memory's read-only mount would sit inside the state folder's "
    "mounts, one of which the Control Plane's containers may write; give --memory a folder outside the state folder"
)
STATE_HOLDS_HOST_CODE = (
    "the state folder {state} is, lies inside or holds {protected}, which the host runs, and the Control Plane's containers may "
    "write below the state folder, in its control-pane folder; point state_dir in .harness/project.json at a folder of its own, "
    "such as .harness/state"
)
STACK_RUNNING = (
    "the Control Plane of this project and memory folder is already running{where}; stop it with Ctrl-C in its terminal, "
    "or with docker compose -p {name} down"
)


def stack_name(project: Path, memory: Path) -> str:
    """One compose project per project folder and memory folder, so a pane over a copy of the memory runs beside the other."""
    return STACK_PREFIX + hashlib.sha256(f"{project}\0{memory}".encode()).hexdigest()[:STACK_DIGITS]


class ProjectMounts(FrozenModel):
    """The host folders the containers may see, each resolved and mounted at the same path, and the settings file the host read,
    resolved too, so the api container reads that file and not what the name would mean from its own folder and HOME."""

    project: Path
    harness: Path
    memory: Path
    state: Path
    settings_file: Path
    env_file: Path | None = None

    @classmethod
    def of(cls, settings: WebSettings, layout: HarnessLayout) -> Self:
        project = layout.project_root.resolve()
        env_file = project / ENV_FILE_NAME
        return cls(project=project, harness=layout.root.resolve(), memory=settings.memory_root.resolve(),
                   state=settings.project.state_dir.resolve(), settings_file=settings.settings_file.expanduser().resolve(),
                   env_file=env_file if env_file.is_file() else None)

    @property
    def stack(self) -> str:
        return stack_name(self.project, self.memory)

    @property
    def calls_folder(self) -> Path:
        return self.state / CALLS_PARENT / self.stack

    @property
    def lock_folder(self) -> Path:
        """Lies outside every mount, so the lock is touched only by host processes."""
        return self.project / PROJECT_FOLDER_NAME / LOCK_FOLDER

    @property
    def lock_file(self) -> Path:
        return self.lock_folder / f"{self.stack}.lock"


class ComposeCommand(FrozenModel):
    """One `docker compose` call for one project: the files, and the variables the compose file requires."""

    mounts: ProjectMounts
    ports: LaunchPorts
    uid: int
    gid: int

    @property
    def compose_folder(self) -> Path:
        return HarnessLayout(root=self.mounts.harness).control_plane_folder

    def environment(self, caller: Mapping[str, str]) -> dict[str, str]:
        """The caller's own environment, where Docker finds its host and context, and what the compose file requires."""
        return {**caller, "HELM_CP_NAME": self.mounts.stack, "HELM_CP_UID": str(self.uid), "HELM_CP_GID": str(self.gid),
                "HELM_CP_PROJECT": str(self.mounts.project), "HELM_CP_MEMORY": str(self.mounts.memory),
                "HELM_CP_STATE": str(self.mounts.state), "HELM_CP_CALLS": str(self.mounts.calls_folder),
                SETTINGS_FILE_VARIABLE: str(self.mounts.settings_file), WEB_PORT_VARIABLE: str(self.ports.web_port), API_PORT_VARIABLE: str(self.ports.api_port)}

    def words(self, *verb: str) -> list[str]:
        """One word per path, a space in it or not; the owner-key file only when the project has a .env. The stack is named
        by -p, which compose ranks above a COMPOSE_PROJECT_NAME in the caller's shell."""
        files = [COMPOSE_FILE, *([OWNER_KEY_OVERLAY] if self.mounts.env_file is not None else [])]
        return ["docker", "compose", "-p", self.mounts.stack, "--project-directory", str(self.compose_folder),
                *(word for file in files for word in ("-f", str(self.compose_folder / file))), *verb]


def workspace_problem(settings: WebSettings, project: Path) -> str | None:
    """The containers see only the project, so a workspace elsewhere is refused, by `harness web` and `harness web unlock` alike."""
    if settings.workspace_root.resolve() != project:
        return WORKSPACE_ELSEWHERE.format(named=settings.workspace_root)
    return None


def mount_refusals(mounts: ProjectMounts, settings: WebSettings) -> list[str]:
    """A folder the containers could not use, or a state folder that would reach the host's own folders or the memory."""
    reasons = []
    if (workspace_refusal := workspace_problem(settings, mounts.project)) is not None:
        reasons.append(workspace_refusal)
    if not mounts.settings_file.is_relative_to(mounts.state):
        reasons.append(SETTINGS_FILE_OUTSIDE_STATE.format(settings_file=mounts.settings_file, state=mounts.state))
    # Only PATH and HOME, so a GIT_DIR in the caller's shell cannot answer for the memory.
    located = run_tool(["git", "-C", str(mounts.memory), "rev-parse", "--show-toplevel", "--git-common-dir"],
                       {"PATH": os.environ.get("PATH", os.defpath), "HOME": os.environ.get("HOME", "")})
    if located.exit_code == 0:
        toplevel, common_dir = [(mounts.memory / line).resolve() for line in located.stdout.splitlines()]
        if toplevel != mounts.memory:
            reasons.append(NOT_ITS_OWN_REPOSITORY.format(memory=mounts.memory, toplevel=toplevel))
        elif not common_dir.is_relative_to(mounts.memory):
            reasons.append(GIT_FOLDER_OUTSIDE.format(memory=mounts.memory, git_folder=common_dir))
    # The git folder holds the hooks git runs, harness/ the release the host runs and .claude the settings and hooks Claude Code
    # runs: none may be written from a container.
    host_run_folders = [mounts.project / GIT_FOLDER_NAME, mounts.harness, mounts.project / CLAUDE_FOLDER_NAME]
    if protected := next((folder for folder in host_run_folders
                          if mounts.state.is_relative_to(folder) or folder.is_relative_to(mounts.state)), None):
        reasons.append(STATE_HOLDS_HOST_CODE.format(state=mounts.state, protected=protected))
    # Only `.harness` is resolved, so a link there cannot hide the lock folder, and a link at the lock folder is never followed.
    if ((mounts.project / PROJECT_FOLDER_NAME).resolve() / LOCK_FOLDER).is_relative_to(mounts.state):
        reasons.append(STATE_HOLDS_LOCKS.format(state=mounts.state, lock_folder=mounts.lock_folder))
    if mounts.state.is_relative_to(mounts.memory):  # true for equal folders too
        reasons.append(STATE_INSIDE_MEMORY.format(state=mounts.state, memory=mounts.memory))
    elif mounts.memory.is_relative_to(mounts.state):
        reasons.append(MEMORY_INSIDE_STATE.format(state=mounts.state, memory=mounts.memory))
    return reasons


def stack_running_refusals(name: str, environ: Mapping[str, str]) -> list[str]:
    """A stack a killed `harness web` left running holds its own ports, so this is what to read, not `port in use`."""
    containers = stack_containers(name, environ)
    if not containers:
        return []
    port = published_web_port(containers)
    return [STACK_RUNNING.format(where="" if port is None else f" at {PublicOrigin(port=port).url()}", name=name)]


def refuse(reasons: Sequence[str]) -> int:
    say_errors(reasons, sys.stderr, LAUNCH_PROGRAM)
    return EXIT_REFUSED


def main(argv: Sequence[str]) -> int:
    options = read_options(LaunchOptions, argv, LAUNCH_PROGRAM)
    layout = HarnessLayout.of_this_copy()
    if not layout.project_file.is_file():
        return refuse([NOT_AN_INSTALLED_PROJECT.format(project_file=layout.project_file)])
    settings = settings_from_options(options, layout, os.environ, sys.stderr, LAUNCH_PROGRAM)
    if settings is None:
        return EXIT_REFUSED
    mounts = ProjectMounts.of(settings, layout)
    if refusals := mount_refusals(mounts, settings):
        return refuse(refusals)
    try:
        held = take_stack_lock(mounts.lock_file)  # referenced until main returns: the lock lives as long as this process
    except OSError as error:
        return refuse([FOLDER_UNUSABLE.format(folder=mounts.lock_folder, reason=error)])
    if held is None:
        return refuse([STACK_HELD])
    refusals = legacy_port_refusals(os.environ)
    try:
        ports: LaunchPorts | None = LaunchPorts()
    except ValidationError as error:
        ports = None
        refusals += port_refusals(error)
    if (key_problem := shell_key_problem(os.environ, mounts.project / ENV_FILE_NAME)) is not None:
        refusals.append(key_problem)
    unusable_docker = docker_problems(os.environ)
    running = [] if unusable_docker else stack_running_refusals(mounts.stack, os.environ)
    refusals += unusable_docker + running
    if ports is not None and not running:
        refusals += taken_port_refusals(ports)
    if refusals or ports is None:
        return refuse(refusals)
    # Compose creates no host folder (create_host_path: false). Only the state folder is made by path, as the host chose it;
    # below it a link the container left is replaced, never followed.
    mounts.state.mkdir(parents=True, exist_ok=True)
    try:
        relay = start_relay(mounts, layout)
    except OSError as error:
        return refuse([FOLDER_UNUSABLE.format(folder=mounts.calls_folder, reason=error)])
    origin = PublicOrigin(port=ports.web_port)
    print(URL_LINE.format(url=origin.url()))
    print(OWNER_LINE.format(owner_url=origin.owner_url()), flush=True)
    try:
        return run_compose(ComposeCommand(mounts=mounts, ports=ports, uid=os.getuid(), gid=os.getgid()), relay)
    finally:
        stop_relay(relay)
