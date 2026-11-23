"""Hand-off rule: pure functions that decide, from a session transcript, whether the session may stop.

At the project's soft limit (600K context tokens by default) a session finishes its task, writes or updates its handoff, and tells its lead or Helm. At 800K
it updates the handoff and hands off at once; a handoff counts at 800K only when written after the current crossing
(the start of the latest run at or over 800K, since a compaction drops the context). A handoff counts only when the
transcript shows a Write, Edit or MultiEdit that did not fail, of <project>/tmp/**/HANDOFF*.md; a bash-written file is
not seen. The only file read is `load_entries`, which refuses anything but a regular file. Runs on Python 3.9+.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from typing import NamedTuple

from helm_common import content_blocks, read_regular_bytes
from project_settings import DEFAULT_SOFT_LIMIT_TOKENS, load_project_settings, shown_with_tilde

SOFT_LIMIT_TOKENS = DEFAULT_SOFT_LIMIT_TOKENS
HARD_LIMIT_TOKENS = 800_000
RECENT_HANDOFF_WINDOW = timedelta(minutes=60)
HANDOFF_WRITE_TOOLS = frozenset({"Write", "Edit", "MultiEdit"})
HANDOFF_BASENAME = re.compile(r"handoff(?:[-_].*)?\.md", re.IGNORECASE)
RULE_NAME = "the hand-off rule"
HANDOFF_FILE_TEMPLATE = "<ticket|slug>/HANDOFF-<slug>-<YYYY-MM-DD>.md"
HANDOFF_FOLDER = "tmp"


@dataclass(frozen=True)
class UsagePoint:
    timestamp: str
    tokens: int


class WriteTarget(NamedTuple):
    timestamp: str
    path: str


def handoff_root() -> str:
    return str(load_project_settings().root / HANDOFF_FOLDER) + os.sep


def handoff_path_template() -> str:
    """The handoff path as people read it: the home folder shown as ~."""
    root = load_project_settings().root / HANDOFF_FOLDER
    return shown_with_tilde(root, Path.home()) + os.sep + HANDOFF_FILE_TEMPLATE


def entry_context_tokens(entry: dict) -> int:
    message = entry.get("message")
    usage = message.get("usage") if isinstance(message, dict) else None
    if not isinstance(usage, dict):
        return 0
    counters = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    return sum(int(usage.get(counter) or 0) for counter in counters)


def main_thread_usage(entries: Iterable[dict]) -> Iterator[UsagePoint]:
    """Context size at each main-thread assistant line; zero-usage lines (API-error stubs) are skipped."""
    for entry in entries:
        if entry.get("type") == "assistant" and not entry.get("isSidechain"):
            tokens = entry_context_tokens(entry)
            if tokens > 0:
                yield UsagePoint(str(entry.get("timestamp") or ""), tokens)


def context_tokens(entries: Iterable[dict]) -> int:
    """Context size at the last main-thread usage point; 0 when there is none."""
    size = 0
    for point in main_thread_usage(entries):
        size = point.tokens
    return size


def current_crossing(entries: Iterable[dict], threshold: int) -> str | None:
    """Timestamp where the latest run of points at or over `threshold` began; None when the latest point is under it."""
    crossing = None
    for point in main_thread_usage(entries):
        if point.tokens < threshold:
            crossing = None
        elif crossing is None:
            crossing = point.timestamp
    return crossing


def is_handoff_path(file_path: object) -> bool:
    if not isinstance(file_path, str) or not os.path.isabs(file_path):
        return False
    normalised = os.path.normpath(file_path)
    return normalised.startswith(handoff_root()) and HANDOFF_BASENAME.fullmatch(os.path.basename(normalised)) is not None


def failed_tool_ids(entries: Iterable[dict]) -> set[str]:
    return {
        str(block.get("tool_use_id"))
        for entry in entries
        if entry.get("type") == "user"
        for block in content_blocks(entry)
        if block.get("type") == "tool_result" and block.get("is_error") is True
    }


def write_tool_targets(entries: Iterable[dict]) -> Iterator[WriteTarget]:
    """Each Write/Edit/MultiEdit call whose result was not an error, in transcript order."""
    entry_list = list(entries)
    failed = failed_tool_ids(entry_list)
    for entry in entry_list:
        if entry.get("type") != "assistant":
            continue
        for block in content_blocks(entry):
            if block.get("type") != "tool_use" or block.get("name") not in HANDOFF_WRITE_TOOLS:
                continue
            if str(block.get("id")) in failed:
                continue
            tool_input = block.get("input")
            file_path = tool_input.get("file_path") if isinstance(tool_input, dict) else None
            if isinstance(file_path, str):
                yield WriteTarget(str(entry.get("timestamp") or ""), file_path)


def handoff_writes(entries: Iterable[dict]) -> Iterator[WriteTarget]:
    return (target for target in write_tool_targets(entries) if is_handoff_path(target.path))


class Action(Enum):
    ALLOW = "allow"
    SOFT_BLOCK = "soft_block"
    HARD_BLOCK = "hard_block"


@dataclass(frozen=True)
class Decision:
    action: Action
    context_tokens: int
    reason: str = ""


SOFT_REASON = (
    "Context is {tokens:,} tokens, past the {limit:,} soft limit ({rule}). Finish your current task, then write or "
    "update your handoff with the Write or Edit tool at {path}, with this session's full id in its first line. Cover "
    "the critical path, findings, pivots, critical conversations, open threads and next steps. Then tell your lead or "
    "Helm and stop."
)
HARD_REASON = (
    "Context is {tokens:,} tokens, past the {limit:,} hard limit ({rule}). Update your handoff now with the Write or "
    "Edit tool at {path}, with this session's full id in its first line, then tell your lead or Helm and hand off. "
    "Do not start new work."
)


def parse_utc(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def handoff_times(entries: Iterable[dict]) -> list[datetime]:
    times = (parse_utc(target.timestamp) for target in handoff_writes(entries))
    return [moment for moment in times if moment is not None]


def has_recent_handoff(entries: Iterable[dict], now: datetime) -> bool:
    return any(now - RECENT_HANDOFF_WINDOW <= moment <= now for moment in handoff_times(entries))


def decide(
    entries: Iterable[dict], now: datetime, stop_hook_active: bool, soft_limit_tokens: int = SOFT_LIMIT_TOKENS
) -> Decision:
    entry_list = list(entries)
    tokens = context_tokens(entry_list)
    if stop_hook_active or tokens < soft_limit_tokens:
        return Decision(Action.ALLOW, tokens)
    if tokens >= HARD_LIMIT_TOKENS:
        crossing = parse_utc(current_crossing(entry_list, HARD_LIMIT_TOKENS))
        if crossing is not None and any(moment > crossing for moment in handoff_times(entry_list)):
            return Decision(Action.ALLOW, tokens)
        reason = HARD_REASON.format(tokens=tokens, limit=HARD_LIMIT_TOKENS, rule=RULE_NAME, path=handoff_path_template())
        return Decision(Action.HARD_BLOCK, tokens, reason)
    if has_recent_handoff(entry_list, now):
        return Decision(Action.ALLOW, tokens)
    reason = SOFT_REASON.format(tokens=tokens, limit=soft_limit_tokens, rule=RULE_NAME, path=handoff_path_template())
    return Decision(Action.SOFT_BLOCK, tokens, reason)


def load_entries(transcript_path: Path) -> list[dict]:
    """Every parseable JSON object line of a regular transcript file.

    OSError for anything but a regular file (a FIFO never hangs); ValueError when the file has text but no JSON line.
    """
    lines = [line for line in read_regular_bytes(transcript_path).decode("utf-8", errors="replace").splitlines() if line.strip()]
    entries = []
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict):
            entries.append(entry)
    if lines and not entries:
        raise ValueError("transcript has no parseable JSON line")
    return entries
