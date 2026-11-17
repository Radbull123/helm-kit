"""SessionEnd and PreCompact backstop for the hand-off rule: when the session has no handoff write in the last 60 minutes, writes
a mechanical snapshot to $HANDOFF_SNAPSHOT_DIR (default <state>/handoff-snapshots)/<session_id>.md,
overwriting: the newest progress block that names the session, that module's open features, the record ids seen in
the last 200 transcript entries, and the last 10 Write/Edit targets. A session id outside [A-Za-z0-9-] is refused.
Never blocks; an error is a stderr note. Runs on Python 3.9+.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

HOOKS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(HOOKS_DIR))

from handoff_core import (  # noqa: E402
    RECENT_HANDOFF_WINDOW,
    RULE_NAME,
    context_tokens,
    has_recent_handoff,
    load_entries,
    write_tool_targets,
)
from helm_common import memory_root, read_payload, read_regular_bytes  # noqa: E402
from project_settings import load_project_settings  # noqa: E402

SNAPSHOT_DIR_ENV = "HANDOFF_SNAPSHOT_DIR"
SNAPSHOT_FOLDER = "handoff-snapshots"
SESSION_ID_PATTERN = re.compile(r"[A-Za-z0-9-]+")
RECORD_ID_PATTERN = re.compile(
    r"\b(?:D-T-[0-9]{4}|D-CTO-[0-9]{4}|D-P-[0-9]{4}|K-[0-9]{3,4}"
    r"|(?:Q|EV|A)-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*-[0-9]{4})\b"
)
RECENT_ENTRY_COUNT = 200
RECORD_ID_LIMIT = 50
SECONDS_PER_MINUTE = 60
WRITE_TARGET_COUNT = 10
DONE_STATUS = "done"
PROGRESS_HEADING_PREFIX = "## "
DATE_PREFIX_LENGTH = 10


@dataclass(frozen=True)
class ProgressBlock:
    module: str
    path: Path
    heading: str


def snapshot_dir() -> Path:
    configured = os.environ.get(SNAPSHOT_DIR_ENV)
    return Path(configured) if configured else load_project_settings().state_dir / SNAPSHOT_FOLDER


def strings_in(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings_in(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings_in(item)


def record_ids(entries: Iterable[dict]) -> list[str]:
    """Record ids in order of first sight, deduped."""
    seen: dict[str, None] = {}
    for entry in entries:
        for text in strings_in(entry.get("message")):
            for found in RECORD_ID_PATTERN.finditer(text):
                seen.setdefault(found.group(0))
    return list(seen)


def write_targets(entries: Iterable[dict], count: int) -> list[str]:
    """The last `count` distinct Write/Edit/MultiEdit targets, oldest first."""
    targets: dict[str, None] = {}
    for _, file_path in write_tool_targets(entries):
        targets.pop(file_path, None)
        targets[file_path] = None
    return list(targets)[-count:]


def newest_progress_block(root: Path, session_id: str) -> ProgressBlock | None:
    found: list[ProgressBlock] = []
    for path in sorted(root.glob("modules/*/progress.md")):
        try:
            text = read_regular_bytes(path).decode("utf-8", errors="replace")
        except OSError:
            continue
        for block in re.split(rf"(?m)^(?={re.escape(PROGRESS_HEADING_PREFIX)})", text):
            if block.startswith(PROGRESS_HEADING_PREFIX) and session_id in block:
                found.append(ProgressBlock(path.parent.name, path, block.splitlines()[0]))
    found.sort(key=lambda block: block.heading[len(PROGRESS_HEADING_PREFIX):][:DATE_PREFIX_LENGTH])
    return found[-1] if found else None


def open_features(root: Path, module: str) -> list[str]:
    try:
        roadmap = json.loads(read_regular_bytes(root / "modules" / module / "roadmap.json"))
    except (OSError, ValueError):
        return []
    features = roadmap.get("features") if isinstance(roadmap, dict) else None
    return [
        f"{feature.get('id')} [{feature.get('status')}] {feature.get('title')}"
        for feature in features or []
        if isinstance(feature, dict) and feature.get("status") != DONE_STATUS
    ]


def build_snapshot(payload: dict, entries: list[dict], root: Path, now: datetime) -> str:
    session_id = str(payload["session_id"])
    recent = entries[-RECENT_ENTRY_COUNT:]
    window_minutes = int(RECENT_HANDOFF_WINDOW.total_seconds() // SECONDS_PER_MINUTE)
    lines = [
        f"# Mechanical hand-off snapshot, session {session_id}",
        "",
        f"- Event: {payload.get('hook_event_name') or 'unknown'}",
        f"- Written (UTC): {now.strftime('%Y-%m-%dT%H:%M:%SZ')}",
        f"- Context tokens: {context_tokens(entries):,}",
        f"- Transcript: {payload.get('transcript_path')}",
        f"- No handoff file was written in the last {window_minutes} minutes; this snapshot is not a handoff ({RULE_NAME}).",
        "",
    ]
    block = newest_progress_block(root, session_id)
    if block:
        lines += ["## Newest progress block", f"- {block.path}", f"- {block.heading}", "", f"## Open features of module {block.module}"]
        lines += [f"- {feature}" for feature in open_features(root, block.module)] or ["- none"]
    else:
        lines += ["## Newest progress block", "- none names this session"]
    lines += ["", f"## Record ids in the last {RECENT_ENTRY_COUNT} entries (latest {RECORD_ID_LIMIT})"]
    lines += [f"- {record_id}" for record_id in record_ids(recent)[-RECORD_ID_LIMIT:]] or ["- none"]
    lines += ["", f"## Last {WRITE_TARGET_COUNT} Write/Edit targets"]
    lines += [f"- {target}" for target in write_targets(entries, WRITE_TARGET_COUNT)] or ["- none"]
    return "\n".join(lines) + "\n"


def write_snapshot(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_text(text)
        os.replace(temporary, path)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise


def main() -> int:
    try:
        payload = read_payload(sys.stdin)
        session_id = str(payload.get("session_id") or "")
        if not SESSION_ID_PATTERN.fullmatch(session_id):
            raise ValueError("session id is not [A-Za-z0-9-]")
        entries = load_entries(Path(str(payload.get("transcript_path") or "")))
        now = datetime.now(timezone.utc)
        if has_recent_handoff(entries, now):
            return 0
        text = build_snapshot(payload, entries, memory_root(dict(os.environ)), now)
        write_snapshot(snapshot_dir() / f"{session_id}.md", text)
    except Exception as error:  # noqa: BLE001 - a session end or compaction must never be blocked by this hook
        print(f"handoff snapshot: {type(error).__name__}: {error}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
