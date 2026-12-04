"""The `docker` suite's helpers: `harness web` run for real against the machine's Docker, and what Docker says about the stack it started."""

from __future__ import annotations

import json
import os
import shutil
import signal
from contextlib import suppress
from pathlib import Path

from pydantic import ConfigDict, Field

from control_plane.tests.control_plane_runs import LOOPBACK, MEMORY_FOLDER
from control_plane.tests.door_runs import HarnessWeb
from control_plane.tests.host_runs import free_ports, stack_name
from harness_control_plane.launch.docker import DockerModel
from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import stand_in_uv

BUILD_SECONDS = 900  # a first start downloads two base images and the locked packages
WEB_VARIABLE, API_VARIABLE = "HELM_WEB_PORT", "HELM_API_PORT"
# Docker finds its daemon through these, and through ~/.docker (contexts, credential helpers), none of which a temporary HOME holds.
FORWARDED_DOCKER_VARIABLES = ("DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CERT_PATH", "DOCKER_TLS_VERIFY")
PROJECT_LABEL = "com.docker.compose.project"
SERVICE_LABEL = "com.docker.compose.service"
FOLDER_LABEL = "com.docker.compose.project.working_dir"
# One line per running container: its compose project and the folder compose ran from, tab apart (any other container: two empty fields).
RUNNING_STACKS_FORMAT = f'{{{{.Label "{PROJECT_LABEL}"}}}}\t{{{{.Label "{FOLDER_LABEL}"}}}}'
LEFT_BEHIND = (
    "a stack an earlier run started is still running: {name} (started from {folder}); this suite removes only the stacks it starts, "
    "so stop it with: docker compose -p {name} down --volumes, and remove its images with: docker image rm {name}-api {name}-web"
)


def docker_environ(folder: Path, home: str) -> dict[str, str]:
    """What the owner's terminal holds for a real start: the real docker with the machine's own CLI configuration, the stand-in uv
    (the project's real environment takes a network to build), a home of its own for git, and two free ports."""
    web_port, api_port = free_ports(2)
    uv_folder = stand_in_uv(folder / "uv-bin", shutil.which("uv"))
    forwarded = {name: os.environ[name] for name in FORWARDED_DOCKER_VARIABLES if name in os.environ}
    return {
        "PATH": f"{uv_folder}{os.pathsep}{os.environ['PATH']}", "HOME": home,
        "DOCKER_CONFIG": os.environ.get("DOCKER_CONFIG", str(Path.home() / ".docker")), **forwarded,
        WEB_VARIABLE: str(web_port), API_VARIABLE: str(api_port),
    }


def running_stacks_under(root: Path, environ: dict[str, str]) -> dict[str, Path]:
    """The running compose projects whose project folder lies under `root`, as name to folder; no other project is named."""
    listed = ToolRunner(environ).run(["docker", "ps", "--format", RUNNING_STACKS_FORMAT])
    assert listed.ok, listed.stderr
    found = {}
    for line in listed.stdout.splitlines():
        name, _, folder = line.partition("\t")
        if name and Path(folder).is_relative_to(root):
            found[name] = Path(folder)
    return found


class MountFact(DockerModel):
    """One bind mount as `docker inspect` reports it: the source exactly as the compose file gave it."""

    model_config = ConfigDict(validate_by_name=True)  # docker's own names read it; a test states what it wants by field name

    source: str = Field(alias="Source")
    target: str = Field(alias="Destination")
    writable: bool = Field(alias="RW")


class PortBinding(DockerModel):
    host_ip: str = Field(alias="HostIp")
    host_port: str = Field(alias="HostPort")


class HostConfigFacts(DockerModel):
    port_bindings: dict[str, list[PortBinding] | None] | None = Field(None, alias="PortBindings")


class ConfigFacts(DockerModel):
    variables: list[str] | None = Field(None, alias="Env")


class ContainerFacts(DockerModel):
    """What the suite reads of one running container: its mounts, its published ports and its environment."""

    mounts: list[MountFact] = Field(alias="Mounts")
    host_config: HostConfigFacts = Field(alias="HostConfig")
    config: ConfigFacts = Field(alias="Config")

    @property
    def published(self) -> list[PortBinding]:
        return [binding for bindings in (self.host_config.port_bindings or {}).values() for binding in bindings or []]

    @property
    def variables(self) -> list[str]:
        return self.config.variables or []


class DockerPane:
    """`harness web` of `project` run for real: the door, compose and the two containers on the two ports `environ` names."""

    def __init__(self, project: Path, environ: dict[str, str]) -> None:
        self.project = project
        self.environ = dict(environ)
        self.web_port = int(environ[WEB_VARIABLE])
        self.api_port = int(environ[API_VARIABLE])
        self.name = stack_name(project, project / MEMORY_FOLDER)
        self.door = HarnessWeb(project, environ)

    def wait_until_served(self) -> None:
        """Until the page's own memory route answers through the front end, which needs both containers up and the proxy working."""
        self.door.wait_until_answers(self.web_port, "/api/memory", f"{LOOPBACK}:{self.web_port}", BUILD_SECONDS)

    def docker(self, *words: str) -> CommandResult:
        return ToolRunner(self.environ).run(["docker", *words], cwd=self.project)

    def container_ids(self, service: str | None = None) -> list[str]:
        """The running containers of this stack (of one service), found by compose's own labels so no compose file is needed."""
        filters = [f"label={PROJECT_LABEL}={self.name}", *([f"label={SERVICE_LABEL}={service}"] if service else [])]
        listed = self.docker("ps", "--quiet", *(word for one in filters for word in ("--filter", one)))
        assert listed.ok, listed.stderr
        return listed.stdout.split()

    def facts(self, service: str) -> ContainerFacts:
        (identifier,) = self.container_ids(service)
        inspected = self.docker("inspect", identifier)
        assert inspected.ok, inspected.stderr
        return ContainerFacts.model_validate(json.loads(inspected.stdout)[0])

    def stop(self) -> None:
        """Ends the wrapper (compose stops its containers), then removes the stack and its two images, so a run leaves nothing behind;
        a removal docker refuses fails the test that ran, naming what docker said."""
        self.door.stop()
        removals = {
            "docker compose down": self.docker("compose", "-p", self.name, "down", "--volumes", "--remove-orphans"),
            "docker image rm": self.docker("image", "rm", "--force", f"{self.name}-api", f"{self.name}-web"),
        }
        with suppress(ProcessLookupError):  # a compose a killed wrapper left behind
            os.killpg(self.door.process.pid, signal.SIGKILL)
        refused = [f"{call} exited {done.exit_code}: {done.stderr.strip() or done.stdout.strip()}"
                   for call, done in removals.items() if not done.ok]
        assert not refused, f"stack {self.name} may still hold containers or images; remove them by hand:\n" + "\n".join(refused)
