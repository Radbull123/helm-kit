"""SessionStart hook, every session and every start source (startup, resume, clear, compact).

Tells the model, in the hook's additionalContext: the session's full id and start source (the Desk and the
progress-block headings need the full id), the text every role shares (core/skills/how-we-work), a short summary of
principles.md or "none yet", the open questions in inbox/helm/, and, for Helm's main thread only (its full session
id in the project's <state>/helm-session-id, no agent_id), a reminder to run the helm-ritual skill. The summaries
read regular files only (a FIFO or device planted at principles.md, an inbox file or the role file is skipped, so
it can never hang the session start). Never blocks; input it cannot read and broken project settings are reported in a
systemMessage the owner sees, because only the owner can fix them. After an automatic compaction the gate let through
(source `compact`), it also tells the session, once and within compaction_state.FRESH_FOR, to continue its loop from its handoff and to keep it self-paced.
On a resume, a /clear and a compaction without those lines, it tells a main thread other than Helm's to run team-start again if it leads a module.
Runs on Python 3.9+.
"""

from __future__ import annotations

import json
import os
import re
import stat
import sys
from datetime import datetime, timezone
from pathlib import Path

HOOKS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(HOOKS_DIR))

from compaction_state import take_resume  # noqa: E402
from handoff_core import first_line, is_handoff_path  # noqa: E402
from helm_common import (  # noqa: E402
    PROCESSING_FOLDER,
    helm_session_file,
    inbox_dir,
    is_helm_main_thread,
    memory_root,
    read_payload,
    read_record_file,
)
from project_settings import ProjectSettingsError, load_project_settings  # noqa: E402

SETTINGS_BROKEN = "PROJECT SETTINGS BROKEN"
HOW_WE_WORK_FILE = HOOKS_DIR.parent / "core" / "skills" / "how-we-work" / "SKILL.md"
HOW_WE_WORK_MISSING = "HOW WE WORK MISSING"
PRINCIPLE_LINE = re.compile(r"^\s*-\s+\S")
SUMMARY_PRINCIPLES = 3
SUMMARY_LINE_LENGTH = 140
OPEN_STATUSES = {"open", "partial"}
RITUAL_SEGMENTS = {"startup": "start", "resume": "resume", "clear": "start", "compact": "compaction"}
COMPACT_SOURCE = "compact"
# The starts that reopen or cut a session's context. A fork is left out: it is a copy, and its original still leads.
REMINDED_SOURCES = {"resume", "clear", COMPACT_SOURCE}
LEAD_REMINDER = (
    "If you lead a module, you still do: before any other work, run the helm:team-start skill for that module, "
    "then the helm:ask-desk skill."
)
RESUME_MARKER = "Automatic compaction under the hand-off rule just ran; resume the loop you were in."
# Each start skill restricts what may be read before its report, so the skill comes first and the handoff after it.
HELM_OPENING = "Finish the start ritual's reads first."
LEAD_OPENING = "If you lead a module, first run the helm:team-start skill for that module in resume mode."
READ_THE_HANDOFF = "Then read your handoff {path} in full and continue the loop it names"
CONTINUE_THE_SUMMARY = "Then continue the loop the summary names"
FROM_THE_NEXT_STEP = " from the next step it names, without asking the owner."
KEEP_THE_LOOP = (
    "If you were in a loop, keep it self-paced: end this tick by scheduling its next wakeup with ScheduleWakeup, "
    "unless its skill's stop rule holds or the loop was stopped before the compaction."
)


def regular_file(path: Path) -> bool:
    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except OSError:
        return False


def how_we_work() -> str:
    """The text every role shares, without its front matter; one sentence with the fix when it cannot be read."""
    shared = read_record_file(HOW_WE_WORK_FILE)
    if shared is None:
        return f"{HOW_WE_WORK_MISSING}: {HOW_WE_WORK_FILE} cannot be read; restore it with: git -C {HOOKS_DIR.parent} checkout -f"
    return shared.body.strip()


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


def usable_handoff(path: str, session_id: str) -> bool:
    """A recorded handoff path is echoed only while it is still a handoff path whose first line holds the session id."""
    try:
        return bool(path) and is_handoff_path(path) and session_id in first_line(path)
    except (OSError, ValueError):
        return False


def resume_lines(session_id: str, environ: dict[str, str], opening: str) -> list[str]:
    """What a session does after the compaction the gate let through: its loop, once, from its handoff when it has one."""
    try:
        allowed = take_resume(load_project_settings(environ).state_dir, session_id, datetime.now(timezone.utc))
    except (ProjectSettingsError, ValueError):
        return []
    if allowed is None:
        return []
    handoff = READ_THE_HANDOFF.format(path=allowed.handoff) if usable_handoff(allowed.handoff, session_id) else CONTINUE_THE_SUMMARY
    return [RESUME_MARKER, f"{opening} {handoff}{FROM_THE_NEXT_STEP}", KEEP_THE_LOOP]


def start_lines(payload: dict, environ: dict[str, str]) -> list[str]:
    session_id = str(payload.get("session_id") or "unknown")
    source = str(payload.get("source") or "unknown")
    lines = [
        f"Session {session_id} (start source: {source}). Write \"(session {session_id})\" in progress-block headings.",
        how_we_work(),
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
    is_helm = role_file is not None and regular_file(role_file) and is_helm_main_thread(payload, environ)
    if is_helm:
        segment = RITUAL_SEGMENTS.get(source, "start")
        lines.append(f"This is Helm's session: run the helm-ritual skill now (ritual segment: {segment}).")
    is_main_thread = not payload.get("agent_id")
    resume = []
    if source == COMPACT_SOURCE and is_main_thread:
        resume = resume_lines(session_id, environ, HELM_OPENING if is_helm else LEAD_OPENING)
    if source in REMINDED_SOURCES and is_main_thread and not is_helm and not resume:
        lines.append(LEAD_REMINDER)
    return lines + resume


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
    visible = loud + [line for line in lines if line.startswith((SETTINGS_BROKEN, HOW_WE_WORK_MISSING))]
    output: dict = {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "\n".join(context)}}
    if visible:
        output["systemMessage"] = "\n".join(visible)
    print(json.dumps(output))
    return 0


if __name__ == "__main__":
    sys.exit(main())
