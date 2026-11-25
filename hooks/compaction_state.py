"""What the three compaction hooks tell each other, and the log of compactions that went through without a handoff.

The PreCompact gate, the Stop hook and the SessionStart hook are separate processes, so the gate's "blocked" and
"allowed" must live in a file they all read: one record per session in <state>/compaction/<session id>.json, and one
append-only log, forced.jsonl, that `harness doctor` lists. A record is untrusted when read (an agent's Bash can write
where role_guard cannot read), so every number is checked and every failure reads as "no record". Runs on Python 3.9+.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from handoff_core import Verdict, parse_utc
from helm_common import SESSION_ID_PATTERN, read_regular_bytes
from project_settings import WINDOW_OFFSET_TOKENS

COMPACTION_FOLDER = "compaction"
FORCED_LOG_NAME = "forced.jsonl"
RECORD_BYTE_LIMIT = 4096
# Compaction took up to 183 s in this project's own transcripts, so a record stays usable for minutes, not seconds.
FRESH_FOR = timedelta(minutes=30)
# The reasons a line of the forced log may carry: the gate's two verdicts that let a compaction through against the rule,
# and a compaction that landed just under the soft limit, which a later Claude Code could make earlier than the kit expects.
CEILING_REASON = Verdict.CEILING.value
NO_NEW_USAGE_REASON = Verdict.NO_NEW_USAGE.value
NEAR_LIMIT_REASON = "near_limit"
FORCED_REASONS = (CEILING_REASON, NO_NEW_USAGE_REASON, NEAR_LIMIT_REASON)
# How far under the soft limit a compaction counts as near it; doctor lists those, so a changed offset shows.
NEAR_LIMIT_BAND_TOKENS = WINDOW_OFFSET_TOKENS
# Records and the log name session ids and token counts; they are for their owner only.
PRIVATE_FILE_MODE = 0o600


@dataclass(frozen=True)
class BlockedState:
    cycle: str
    last_at: str
    attempts: int
    usage_point: str


@dataclass(frozen=True)
class AllowedState:
    at: str
    outcome: str
    handoff: str


def utc_text(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def record_path(state_dir: Path, session_id: str) -> Path:
    if not SESSION_ID_PATTERN.fullmatch(session_id):
        raise ValueError("session id is not [A-Za-z0-9-]")
    return state_dir / COMPACTION_FOLDER / f"{session_id}.json"


def whole_number(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def read_record(state_dir: Path, session_id: str) -> dict | None:
    try:
        record_bytes = read_regular_bytes(record_path(state_dir, session_id), RECORD_BYTE_LIMIT, follow_links=False)
        document = json.loads(record_bytes.decode("utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    return document if isinstance(document, dict) and document.get("session_id") == session_id else None


def write_private_file(path: Path, text: str, write_flag: int) -> None:
    """Writes `text` to a file only its owner can read; `write_flag` says whether the file must be new (O_EXCL) or is
    appended to (O_APPEND). A link standing at `path` is refused, so a planted one cannot send the write elsewhere."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | write_flag, PRIVATE_FILE_MODE)
    try:
        os.write(descriptor, text.encode("utf-8"))
    finally:
        os.close(descriptor)


def write_record(state_dir: Path, session_id: str, document: dict) -> None:
    """Atomic, so a reader never sees half a record; OSError when the folder cannot be made or written."""
    path = record_path(state_dir, session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        write_private_file(temporary, json.dumps(document, indent=2) + "\n", os.O_EXCL)
        os.replace(temporary, path)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise


def record_document(session_id: str, cycle: str | None, blocked: dict | None, allowed: dict | None) -> dict:
    """The one shape of a session's record: its latest block on the crossing, its allow, and no resume yet."""
    return {"session_id": session_id, "cycle": cycle, "blocked": blocked, "allowed": allowed, "resumed_at": None}


def blocked_in(record: dict | None, cycle: str | None) -> dict:
    """The record's blocked part when it belongs to this crossing, else nothing: a new crossing starts afresh."""
    blocked = record.get("blocked") if record is not None and record.get("cycle") == cycle else None
    return blocked if isinstance(blocked, dict) else {}


def record_block(state_dir: Path, session_id: str, cycle: str, usage_point: str, tokens: int, now: datetime) -> None:
    """The gate blocked a compaction at this last usage point; it is written before the block is issued."""
    earlier = blocked_in(read_record(state_dir, session_id), cycle)
    blocked = {
        "first_at": earlier.get("first_at") or utc_text(now),
        "last_at": utc_text(now),
        "attempts": whole_number(earlier.get("attempts")) + 1,
        "tokens": tokens,
        "usage_point": usage_point,
    }
    write_record(state_dir, session_id, record_document(session_id, cycle, blocked, allowed=None))


def record_allow(
    state_dir: Path, session_id: str, cycle: str | None, outcome: str, handoff: str, tokens: int, now: datetime
) -> None:
    """The gate let a compaction through; SessionStart(compact) reads this to resume the loop, once."""
    earlier = blocked_in(read_record(state_dir, session_id), cycle)
    allowed = {"at": utc_text(now), "outcome": outcome, "tokens": tokens, "handoff": handoff}
    write_record(state_dir, session_id, record_document(session_id, cycle, earlier or None, allowed))


def last_block(state_dir: Path, session_id: str, cycle: str) -> BlockedState | None:
    """The gate's latest block on this crossing that no allow has followed."""
    record = read_record(state_dir, session_id)
    blocked = blocked_in(record, cycle)
    if not blocked or record.get("allowed") is not None:
        return None
    last_at, usage_point = blocked.get("last_at"), blocked.get("usage_point")
    if not isinstance(last_at, str) or not isinstance(usage_point, str):
        return None
    return BlockedState(cycle, last_at, whole_number(blocked.get("attempts")), usage_point)


def pending_block(state_dir: Path, session_id: str, cycle: str, now: datetime) -> BlockedState | None:
    """A block still waiting for its handoff: the latest on this crossing, refreshed within FRESH_FOR."""
    blocked = last_block(state_dir, session_id, cycle)
    last_at = parse_utc(blocked.last_at) if blocked is not None else None
    return blocked if last_at is not None and now - last_at <= FRESH_FOR else None


def take_resume(state_dir: Path, session_id: str, now: datetime) -> AllowedState | None:
    """The allowed compaction a session resumes from, handed out once and only within FRESH_FOR of the allow."""
    record = read_record(state_dir, session_id)
    allowed = record.get("allowed") if record is not None else None
    if not isinstance(allowed, dict) or record.get("resumed_at") is not None:
        return None
    at, outcome, handoff = allowed.get("at"), allowed.get("outcome"), allowed.get("handoff")
    allowed_at = parse_utc(at)
    if allowed_at is None or now - allowed_at > FRESH_FOR or not isinstance(outcome, str) or not isinstance(handoff, str):
        return None
    record["resumed_at"] = utc_text(now)
    try:
        write_record(state_dir, session_id, record)
    except OSError:
        return None
    return AllowedState(at, outcome, handoff)


def log_forced(state_dir: Path, session_id: str, tokens: int, ceiling: int, reason: str, now: datetime) -> None:
    """One line a compaction doctor should show: it went through without a handoff, or near the soft limit.

    ValueError for a reason this module does not name, so that no line `harness doctor` cannot read is ever written."""
    if reason not in FORCED_REASONS:
        raise ValueError(f"forced-log reason {reason!r} is none of {', '.join(FORCED_REASONS)}")
    path = state_dir / COMPACTION_FOLDER / FORCED_LOG_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"at": utc_text(now), "session_id": session_id, "tokens": tokens, "ceiling": ceiling, "reason": reason})
    write_private_file(path, line + "\n", os.O_APPEND)


def forced_since(state_dir: Path, since: datetime) -> list[dict]:
    """The log's lines from `since` on; a line that is not a JSON object with a time is skipped."""
    try:
        lines = read_regular_bytes(state_dir / COMPACTION_FOLDER / FORCED_LOG_NAME).decode("utf-8", errors="replace").splitlines()
    except OSError:
        return []
    found = []
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        logged_at = parse_utc(entry.get("at")) if isinstance(entry, dict) else None
        if logged_at is not None and logged_at >= since:
            found.append(entry)
    return found
