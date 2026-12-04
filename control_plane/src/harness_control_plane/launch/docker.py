"""The tools the Control Plane's launch asks, docker above all, run as argument lists and read through models."""

from __future__ import annotations

import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

from harness_control_plane.models import FrozenModel

TOOL_SECONDS = 30
NOT_STARTED_EXIT = 127
COMPOSE_NOTICE_PREFIX = "time="  # compose's `time=… level=warning` lines, never the error itself


class ToolAnswer(FrozenModel):
    """What one tool call printed and exited with."""

    exit_code: int
    stdout: str = ""
    stderr: str = ""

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
