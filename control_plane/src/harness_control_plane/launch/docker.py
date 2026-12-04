"""What Docker says is true, asked through its CLI and read through models: whether compose and the daemon answer, how the engine runs, and which containers of a stack run."""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from harness_control_plane.models import FrozenModel
from harness_control_plane.settings import LOOPBACK_HOST, MAX_PORT

WEB_SERVICE = "web"
TOOL_SECONDS = 30
NOT_STARTED_EXIT = 127
# A copy of kit/helm_kit/preflight.py's, which this package may not import; change both.
COMPOSE_NOTICE_PREFIX = "time="  # compose's `time=… level=warning` lines, never the error itself
FIRST_SAFE_ENGINE = 28  # an older Linux engine lets the local network reach ports published on 127.0.0.1
DOCKER_DESKTOP = "Docker Desktop"
LINUX = "linux"
OWNERSHIP_OPTIONS = ("name=rootless", "name=userns")
DOCKER_MISSING = (
    "docker is not on PATH; install Docker Desktop (https://docs.docker.com/desktop/) or Docker Engine 28 or newer with the "
    "compose plugin, then run harness web again"
)
# A copy of kit/helm_kit/preflight.py's, which the kit says on install; change both.
COMPOSE_MISSING = "docker compose is not available ({detail}); install the Docker Compose plugin: https://docs.docker.com/compose/install/"
NO_READABLE_ANSWER = "docker info gave no readable answer"
DAEMON_DOWN = "the docker daemon is not running ({detail}); start Docker Desktop or the docker service, then run harness web again"
OWNERSHIP_BROKEN = (
    "docker runs rootless or with user-namespace remapping ({option}), so the Control Plane's containers cannot act as your "
    "user on the memory and state folders; run harness web with a rootful Docker Engine or Docker Desktop"
)
OLD_ENGINE = (
    "this Docker Engine ({version}) lets hosts on the local network reach ports published on 127.0.0.1; upgrade to Docker "
    "Engine 28 or newer"
)
UNCHECKABLE_ENGINE = (
    "this Docker Engine's version ({version}) is not a number, so it cannot be checked against 28; use a Docker Engine 28 or "
    "newer that reports its version, or Docker Desktop"
)


class ToolAnswer(FrozenModel):
    """What one tool call printed and exited with."""

    exit_code: int
    stdout: str = ""
    stderr: str = ""

    # A copy of first_thing_said in kit/helm_kit/preflight.py; change both.
    @property
    def detail(self) -> str:
        """The first line the tool said, for a sentence that quotes it."""
        said = [line.strip() for line in (self.stderr or self.stdout).splitlines()
                if line.strip() and not line.startswith(COMPOSE_NOTICE_PREFIX)]
        return said[0] if said else f"exit {self.exit_code}"


def run_tool(argv: Sequence[str], environ: Mapping[str, str], cwd: Path | None = None) -> ToolAnswer:
    """One call as an argument list, never through a shell; a tool that cannot start answers like a missing command."""
    try:
        done = subprocess.run(list(argv), cwd=cwd, env=dict(environ), capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=TOOL_SECONDS, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        return ToolAnswer(exit_code=NOT_STARTED_EXIT, stderr=str(error))
    return ToolAnswer(exit_code=done.returncode, stdout=done.stdout, stderr=done.stderr)


class DockerModel(BaseModel):
    """Docker's JSON holds far more than is read here; what is not named is ignored."""

    model_config = ConfigDict(frozen=True, extra="ignore")


class DockerInfo(DockerModel):
    server_version: str = Field(alias="ServerVersion", min_length=1)  # empty is a daemon that did not answer
    operating_system: str = Field(alias="OperatingSystem")
    os_type: str = Field(alias="OSType")
    security_options: list[str] | None = Field(None, alias="SecurityOptions")


def engine_problems(info: DockerInfo) -> list[str]:
    problems = [OWNERSHIP_BROKEN.format(option=option) for option in info.security_options or [] if option in OWNERSHIP_OPTIONS]
    if info.os_type == LINUX and info.operating_system != DOCKER_DESKTOP:
        major = info.server_version.split(".")[0]
        if not major.isdigit():
            problems.append(UNCHECKABLE_ENGINE.format(version=info.server_version))
        elif int(major) < FIRST_SAFE_ENGINE:
            problems.append(OLD_ENGINE.format(version=info.server_version))
    return problems


def cli_problem(environ: Mapping[str, str]) -> str | None:
    """Why the docker CLI or its compose plugin cannot run, which needs no daemon; None when both answer."""
    if shutil.which("docker", path=environ.get("PATH")) is None:
        return DOCKER_MISSING
    composed = run_tool(["docker", "compose", "version"], environ)
    return None if composed.exit_code == 0 else COMPOSE_MISSING.format(detail=composed.detail)


def docker_problems(environ: Mapping[str, str]) -> list[str]:
    """Why docker cannot start the stack, stopping at the first thing that is not there; empty when it can."""
    if (problem := cli_problem(environ)) is not None:
        return [problem]
    answered = run_tool(["docker", "info", "--format", "{{json .}}"], environ)
    if answered.exit_code != 0:
        return [DAEMON_DOWN.format(detail=answered.detail)]
    try:
        info = DockerInfo.model_validate_json(answered.stdout)
    except ValidationError:
        return [DAEMON_DOWN.format(detail=NO_READABLE_ANSWER)]  # docker exited 0, so its stdout is no sentence to quote
    return engine_problems(info)


class Publisher(DockerModel):
    url: str = Field("", alias="URL")  # the host address the port is published on
    published_port: int = Field(0, ge=0, le=MAX_PORT, alias="PublishedPort")  # 0 is a port that is not published


class StackContainer(DockerModel):
    service: str = Field(alias="Service")
    publishers: list[Publisher] | None = Field(None, alias="Publishers")


def stack_containers(name: str, environ: Mapping[str, str]) -> list[StackContainer]:
    """The running containers of one compose project, by its name alone (`-p NAME ps` needs no compose file); none when
    docker gives no readable answer, so the caller's own refusal of an unusable docker speaks instead."""
    asked = run_tool(["docker", "compose", "-p", name, "ps", "--format", "json"], environ)
    if asked.exit_code != 0:
        return []
    containers: list[StackContainer] = []
    try:
        for line in filter(str.strip, asked.stdout.splitlines()):
            document = json.loads(line)  # one object per line from Compose 2.21 on, one array before it
            containers += [StackContainer.model_validate(item) for item in (document if isinstance(document, list) else [document])]
    except ValueError:  # a line that is no JSON, or a container that is no object: both are ValueErrors
        return []
    return containers


def published_web_port(containers: list[StackContainer]) -> int | None:
    """The host port Docker published for the front end on 127.0.0.1, the only address the compose file publishes on; None when
    no web container publishes one there."""
    ports = [publisher.published_port for container in containers if container.service == WEB_SERVICE
             for publisher in container.publishers or [] if publisher.published_port and publisher.url == LOOPBACK_HOST]
    return ports[0] if ports else None
