"""The Control Plane's two containers as `docker compose` sees them: the host folders they may see, and the one compose call
for this project. `harness web` and `harness web check` both start from here."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from pathlib import Path
from typing import Self

from harness_control_plane.launch.ports import API_PORT_VARIABLE, WEB_PORT_VARIABLE, LaunchPorts
from harness_control_plane.layout import HarnessLayout
from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.keys import ENV_FILE_NAME
from harness_control_plane.settings import WebSettings

STACK_PREFIX = "helm-cp-"
STACK_DIGITS = 12
CALLS_PARENT = Path("control-pane") / "owner-calls"
COMPOSE_FILE = "compose.yaml"
OWNER_KEY_OVERLAY = "compose.owner-key.yaml"


def stack_name(project: Path, memory: Path) -> str:
    """One compose project per project folder and memory folder, so a pane over a copy of the memory runs beside the other."""
    return STACK_PREFIX + hashlib.sha256(f"{project}\0{memory}".encode()).hexdigest()[:STACK_DIGITS]


class ProjectMounts(FrozenModel):
    """The host folders the containers may see, each resolved and mounted at the same path."""

    project: Path
    harness: Path
    memory: Path
    state: Path
    env_file: Path | None = None

    @classmethod
    def of(cls, settings: WebSettings, layout: HarnessLayout) -> Self:
        project = layout.project_root.resolve()
        env_file = project / ENV_FILE_NAME
        return cls(project=project, harness=layout.root.resolve(), memory=settings.memory_root.resolve(),
                   state=settings.project.state_dir.resolve(), env_file=env_file if env_file.is_file() else None)

    @property
    def stack(self) -> str:
        return stack_name(self.project, self.memory)

    @property
    def calls_folder(self) -> Path:
        return self.state / CALLS_PARENT / self.stack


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
                WEB_PORT_VARIABLE: str(self.ports.web_port), API_PORT_VARIABLE: str(self.ports.api_port)}

    def words(self, *verb: str) -> list[str]:
        """One word per path, a space in it or not; the owner-key file only when the project has a .env."""
        files = [COMPOSE_FILE, *([OWNER_KEY_OVERLAY] if self.mounts.env_file is not None else [])]
        return ["docker", "compose", "--project-directory", str(self.compose_folder),
                *(word for file in files for word in ("-f", str(self.compose_folder / file))), *verb]
