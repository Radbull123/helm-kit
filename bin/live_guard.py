"""Live-memory guard shared by the scripts that must not change the live memory: print the live memory HEAD and
dirty count before and after, and call the run INVALID when they differ or when git itself was denied.

HELM_LIVE_MEMORY names another repo (tests point it at a fixed folder so a concurrent commit cannot flake them).
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from project_profiles import project_locations  # noqa: E402

EXIT_INVALID = 3
DENIAL = re.compile(r"Permission denied|Operation not permitted|command not found|denied by", re.IGNORECASE)
DENIED_EXIT_CODES = {126, 127}


def live_memory() -> Path:
    configured = os.environ.get("HELM_LIVE_MEMORY")
    return Path(configured) if configured else project_locations(Path.home()).memory_dir


def live_state() -> tuple[str, bool]:
    """('HEAD <sha> dirty <n>', denied). A missing repo reads 'absent'; a denied git call sets denied."""
    repo = live_memory()
    if not (repo / ".git").exists():
        return f"absent ({repo})", False
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True)
    status = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], capture_output=True, text=True)
    denied = any(run.returncode in DENIED_EXIT_CODES or DENIAL.search(run.stderr) for run in (head, status))
    return f"HEAD {head.stdout.strip()} dirty {len(status.stdout.splitlines())}", denied


class LiveGuard:
    """with LiveGuard() as guard: … ; guard.invalid tells whether the run must be called INVALID."""

    def __init__(self, printer=print) -> None:
        self.printer = printer
        self.label = f"LIVE {project_locations(Path.home()).memory_dir.name}"
        self.before = self.after = ""
        self.denied = False

    def __enter__(self) -> LiveGuard:
        self.before, denied = live_state()
        self.denied |= denied
        self.printer(f"{self.label} BEFORE: {self.before}")
        return self

    def __exit__(self, *_: object) -> None:
        self.after, denied = live_state()
        self.denied |= denied
        self.printer(f"{self.label} AFTER:  {self.after}")

    @property
    def invalid(self) -> str | None:
        if self.denied:
            return "a git command on the live memory repo was denied"
        if self.before != self.after:
            return "the live memory repo changed during the run"
        return None
