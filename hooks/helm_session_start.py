"""SessionStart hook, every session and every start source (startup, resume, clear, compact).

Tells the model, in the hook's additionalContext: the session's full id and start source (the Desk and the
progress-block headings need the full id), a short summary of
principles.md or "none yet", the open questions in inbox/helm/, and, for Helm's main thread only (its full session
id in the project's <state>/helm-session-id, no agent_id), a reminder to run the helm-ritual skill. The summaries
read regular files only (a FIFO or device planted at principles.md, an inbox file or the role file is skipped, so
it can never hang the session start). Never blocks; input it cannot read and broken project settings are reported in a
systemMessage the owner sees, because only the owner can fix them. Runs on Python 3.9+.
"""

from __future__ import annotations

import json
import os
import re
import stat
import sys
from pathlib import Path

HOOKS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(HOOKS_DIR))

from helm_common import (  # noqa: E402
    PROCESSING_FOLDER,
    helm_session_file,
    inbox_dir,
    is_helm_main_thread,
    memory_root,
    read_payload,
    read_record_file,
)
from project_settings import ProjectSettingsError  # noqa: E402

SETTINGS_BROKEN = "PROJECT SETTINGS BROKEN"
PRINCIPLE_LINE = re.compile(r"^\s*-\s+\S")
SUMMARY_PRINCIPLES = 3
SUMMARY_LINE_LENGTH = 140
OPEN_STATUSES = {"open", "partial"}
RITUAL_SEGMENTS = {"startup": "start", "resume": "resume", "clear": "start", "compact": "compaction"}


def regular_file(path: Path) -> bool:
    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except OSError:
        return False


def principles_summary(root: Path) -> str:
    path = root / "principles.md"
    if os.path.lexists(path) and not regular_file(path):
        return "principles.md: not a regular file; not read."
    record = read_record_file(path)
    if record is not None:
        text = record.body
    else:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:
            return "principles.md: none yet."
        except OSError as error:
            return f"principles.md: unreadable ({error})."
    principles = [line.strip()[2:].strip() for line in text.splitlines() if PRINCIPLE_LINE.match(line)]
    if not principles:
        return "principles.md: present, no principle lines yet."
    shown = "; ".join(line[:SUMMARY_LINE_LENGTH] for line in principles[:SUMMARY_PRINCIPLES])
    more = f" (+{len(principles) - SUMMARY_PRINCIPLES} more)" if len(principles) > SUMMARY_PRINCIPLES else ""
    return f"principles.md: {len(principles)} principles: {shown}{more}. Read the file before you rely on them."


def inbox_summary(root: Path) -> str:
    inbox = inbox_dir(root)
    open_count = partial_count = 0
    for path in sorted(inbox.glob("*.md")) if inbox.is_dir() else []:
        record = read_record_file(path) if regular_file(path) else None
        status = record.fields.get("status") if record else None
        if status in OPEN_STATUSES:
            open_count += 1
            partial_count += status == "partial"
    processing = inbox / PROCESSING_FOLDER
    claimed = len(list(processing.glob("*.md"))) if processing.is_dir() else 0
    return f"inbox/helm: {open_count} open questions ({partial_count} partial), {claimed} claimed in processing/."


def start_lines(payload: dict, environ: dict[str, str]) -> list[str]:
    session_id = str(payload.get("session_id") or "unknown")
    source = str(payload.get("source") or "unknown")
    lines = [
        f"Session {session_id} (start source: {source}). Write \"(session {session_id})\" in progress-block headings."
    ]
    try:
        root = memory_root(environ)
    except ProjectSettingsError as error:
        lines.append(f"{SETTINGS_BROKEN}: {error}. Memory summaries skipped; fix .harness/project.json.")
        root = None
    for summary in (principles_summary, inbox_summary) if root is not None else ():
        try:
            lines.append(summary(root))
        except Exception as error:  # noqa: BLE001 - a summary must never stop the start
            lines.append(f"{summary.__name__} failed: {type(error).__name__}: {error}")
    role_file = helm_session_file()
    if role_file is not None and regular_file(role_file) and is_helm_main_thread(payload, environ):
        segment = RITUAL_SEGMENTS.get(source, "start")
        lines.append(f"This is Helm's session: run the helm-ritual skill now (ritual segment: {segment}).")
    return lines


def main() -> int:
    environ = dict(os.environ)
    loud: list[str] = []
    context: list[str] = []
    try:
        payload = read_payload(sys.stdin)
    except Exception as error:  # noqa: BLE001
        payload = {}
        loud.append(f"SessionStart hook could not read its input ({type(error).__name__}).")
    lines = start_lines(payload, environ)
    context.extend(lines)
    context.extend(loud)
    visible = loud + [line for line in lines if line.startswith(SETTINGS_BROKEN)]
    output: dict = {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "\n".join(context)}}
    if visible:
        output["systemMessage"] = "\n".join(visible)
    print(json.dumps(output))
    return 0


if __name__ == "__main__":
    sys.exit(main())
