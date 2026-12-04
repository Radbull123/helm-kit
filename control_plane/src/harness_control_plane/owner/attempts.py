"""Appends one JSON line per unlock or write attempt, and per owner read refused for host, fetch site or session; it never holds the key, a code, the cookie, a token, the proof or the owner's words."""

from __future__ import annotations

import threading
from datetime import UTC, datetime
from pathlib import Path

from harness_control_plane.models import FrozenModel

ATTEMPTS_FILE = Path(".claude") / "state" / "control-pane" / "attempts.jsonl"
UTC_SECOND = "%Y-%m-%dT%H:%M:%SZ"


class Attempt(FrozenModel):
    at: str
    route: str
    result: str
    kind: str = ""
    id: str = ""
    rec_tag: str = ""
    commits: list[str] = []


def utc_text(moment: float) -> str:
    return datetime.fromtimestamp(moment, UTC).strftime(UTC_SECOND)


class AttemptLog:
    def __init__(self, workspace_root: Path) -> None:
        self.path = workspace_root / ATTEMPTS_FILE
        self.lock = threading.Lock()

    def append(self, attempt: Attempt) -> None:
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as log_file:
                log_file.write(attempt.model_dump_json() + "\n")
