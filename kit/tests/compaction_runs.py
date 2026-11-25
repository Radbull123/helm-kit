"""One session's transcript and handoff files, and the compaction hooks run on them as Claude Code runs them.

The hooks are separate processes that read the transcript and the files, so a test grows a real transcript with
timestamps relative to now and starts the real hooks on it; it never sets a clock.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path

from kit.tests.hook_runs import HookOutcome, HookRun, run_blocking_hook, run_hook

SESSION_ID = "6f1d2c3b-8a47-4e9d-b0c5-1a2b3c4d5e6f"
GATE_HOOK = "compaction_gate.py"
STOP_HOOK = "handoff_stop.py"
SESSION_START_HOOK = "helm_session_start.py"
HANDOFF_FILE = Path("tmp") / "REL-1" / "HANDOFF-loop-2026-01-01.md"
STATE_FOLDER = Path(".harness") / "state" / "compaction"
FORCED_LOG = "forced.jsonl"
LOWERED_NUMBERS = {"soft_limit_tokens": 150_000, "compaction_point_tokens": 170_000, "ceiling_tokens": 210_000}


def utc_text(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def now() -> datetime:
    return datetime.now(timezone.utc)


class Conversation:
    """A session in `project`: the test adds usage points and handoff writes in the order they happened, and runs a hook."""

    def __init__(self, project: Path, environ: Mapping[str, str], session_id: str = SESSION_ID) -> None:
        self.project = project
        self.environ = environ
        self.session_id = session_id
        self.transcript = project / "transcript.jsonl"
        self.entries: list[dict] = []
        self._save()

    def context(self, tokens: int, minutes_ago: float = 0.0) -> datetime:
        """The model answered with `tokens` of context `minutes_ago` minutes ago; returns when, to the millisecond the transcript keeps."""
        at = now() - timedelta(minutes=minutes_ago)
        at = at.replace(microsecond=at.microsecond // 1000 * 1000)
        self.entries.append({"type": "assistant", "timestamp": utc_text(at), "message": {"usage": {"input_tokens": tokens}, "content": []}})
        self._save()
        return at

    def handoff(self, modified: datetime, first_line: str | None = None, later_lines: str = "the critical path") -> Path:
        """The session wrote its handoff with the Write tool at `modified`; the first line holds its id unless told otherwise."""
        path = self.project / HANDOFF_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text((first_line if first_line is not None else f"Handoff of session {self.session_id}") + f"\n{later_lines}\n")
        os.utime(path, (modified.timestamp(), modified.timestamp()))
        write = {"type": "tool_use", "id": f"write-{len(self.entries)}", "name": "Write", "input": {"file_path": str(path)}}
        self.entries.append({"type": "assistant", "timestamp": utc_text(modified), "message": {"content": [write]}})
        self._save()
        return path

    def payload(self, event: str, **fields: object) -> dict:
        return {"session_id": self.session_id, "transcript_path": str(self.transcript), "cwd": str(self.project), "hook_event_name": event, **fields}

    def compact(self, trigger: str = "auto", **fields: object) -> HookRun:
        return run_blocking_hook(self.project, GATE_HOOK, self.payload("PreCompact", trigger=trigger, **fields), self.environ)

    def stop(self, stop_hook_active: bool = False, **fields: object) -> HookOutcome:
        return run_hook(self.project, STOP_HOOK, self.payload("Stop", stop_hook_active=stop_hook_active, **fields), self.environ)

    def resume(self, source: str = "compact", **fields: object) -> HookOutcome:
        return run_hook(self.project, SESSION_START_HOOK, self.payload("SessionStart", source=source, **fields), self.environ)

    def record_file(self) -> Path:
        return self.project / STATE_FOLDER / f"{self.session_id}.json"

    def state(self) -> dict | None:
        return json.loads(self.record_file().read_text()) if self.record_file().is_file() else None

    def edit_state(self, edit: Callable[[dict], None]) -> None:
        record = self.state()
        edit(record)
        self.record_file().write_text(json.dumps(record, indent=2) + "\n")

    def forced(self) -> list[dict]:
        log = self.project / STATE_FOLDER / FORCED_LOG
        return [json.loads(line) for line in log.read_text().splitlines()] if log.is_file() else []

    def _save(self) -> None:
        self.transcript.write_text("".join(json.dumps(entry) + "\n" for entry in self.entries))
