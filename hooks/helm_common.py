"""Shared helpers for the Helm hooks (SessionStart, PreCompact, Stop): who Helm is, where memory lives, and how to
read a session transcript and a record file. Runs on Python 3.9+.

Helm's main thread is the session whose FULL session id is the whole content of the project's <state>/helm-session-id
(which that session writes with a file tool once the owner approves the prompt, again after each /clear) and whose hook
input carries no agent_id. A sub-agent of Helm carries an agent_id and is never Helm. A missing, unreadable or non-matching file means
the session is not Helm: no ritual reminder, no PreCompact list, no Stop check (fail safe). HARNESS_ROLE plays no part.
The role file and record files are read only when they are regular files, opened without blocking, so a FIFO or
device planted in their place can never hang a hook.
"""

from __future__ import annotations

import json
import os
import re
import stat
from collections.abc import Iterator
from pathlib import Path

from project_settings import ProjectSettingsError, load_project_settings
from record_text import RecordText, RecordTextError, cli_text, parse_record_text

INBOX_FOLDER = ("inbox", "helm")
PROCESSING_FOLDER = "processing"
ARCHIVE_FOLDER = "archive"
# A session id names a file in the state folder, so nothing but these characters may reach a path.
SESSION_ID_PATTERN = re.compile(r"[A-Za-z0-9-]+")


def read_regular_bytes(path: Path, limit: int | None = None, follow_links: bool = True) -> bytes:
    """The bytes of a regular file, only the first `limit` of them when a limit is given; OSError for anything else
    (a FIFO opens without blocking and is refused, and so is a link when `follow_links` is false)."""
    descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK | (0 if follow_links else os.O_NOFOLLOW))
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise OSError(f"{path} is not a regular file")
        if limit is not None:
            return os.read(descriptor, limit)
        chunks = []
        while True:
            chunk = os.read(descriptor, 1 << 16)
            if not chunk:
                return b"".join(chunks)
            chunks.append(chunk)
    finally:
        os.close(descriptor)


def helm_session_file() -> Path | None:
    """The project's role file; None when the project file is broken, so nobody is Helm (fail safe)."""
    try:
        return load_project_settings().helm_session_file
    except ProjectSettingsError:
        return None


def helm_session_id() -> str | None:
    role_file = helm_session_file()
    if role_file is None:
        return None
    try:
        recorded = read_regular_bytes(role_file).decode("utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return recorded or None


def is_helm_main_thread(payload: dict, environ: dict[str, str] | None = None) -> bool:
    """`environ` is unused; kept so callers need not change. Only the role file and the payload decide."""
    session_id = str(payload.get("session_id") or "")
    recorded = helm_session_id()
    return bool(session_id) and recorded == session_id and not payload.get("agent_id")


def memory_root(environ: dict[str, str] | None = None) -> Path:
    environment = os.environ if environ is None else environ
    return load_project_settings(environment).memory_dir(environment)


def inbox_dir(root: Path) -> Path:
    return root.joinpath(*INBOX_FOLDER)


def read_record_file(path: Path) -> RecordText | None:
    """A record as the CLI reads it, or None when the file is missing or not a record."""
    try:
        return parse_record_text(cli_text(read_regular_bytes(path)))
    except (OSError, RecordTextError):
        return None


def read_payload(stream) -> dict:
    payload = json.load(stream)
    if not isinstance(payload, dict):
        raise ValueError("hook payload is not a JSON object")
    return payload


def transcript_entries(transcript_file: Path) -> Iterator[dict]:
    try:
        with transcript_file.open(encoding="utf-8", errors="replace") as transcript:
            for line in transcript:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict):
                    yield entry
    except OSError:
        return


def content_blocks(entry: dict) -> list[dict]:
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return [block for block in content if isinstance(block, dict)] if isinstance(content, list) else []


def tool_result_text(block: dict) -> str:
    content = block.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(part.get("text") or "") for part in content if isinstance(part, dict))
    return ""
