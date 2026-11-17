"""Change-notice hook entry: answers idle and throttled calls with json, os, re, stat, sys and time alone.

Only a call that may have work (a Bash command naming harness or HARNESS_JOB, or a due check for a session that
watches something) loads change_notice_core.py from this folder. Any error ends with exit 0, no stdout and a
stderr note, so the hook never blocks a session. A missing or unloadable change_notice_core.py is the exception:
it prints a systemMessage warning once per session, so the notice is never silently off. Runs on Python 3.9+.
"""

from __future__ import annotations

import json
import os
import re
import stat
import sys
import time

STATE_FILE_ENV = "CHANGE_NOTICE_STATE"
STATE_FILE_NAME = "change-notice.json"
PROJECT_DIR_ENV = "CLAUDE_PROJECT_DIR"
PROJECT_FILE_PARTS = (".harness", "project.json")
DEFAULT_STATE_DIR = ".harness/state"
PROJECT_FILE_BYTE_LIMIT = 64 * 1024
WORKSPACE_LEVELS_UP = 2  # <workspace>/harness/hooks/change_notice.py
HARNESS_JOB_ENV = "HARNESS_JOB"
TOOL_CALL_THROTTLE_SECONDS = 5 * 60
HARNESS_WORD = "harness"

CORE_FILE_NAME = "change_notice_core.py"
MISSING_HOOKS_FOLDER = "missing-hooks"
UNSAFE_MARKER_CHARACTERS = re.compile(r"[^A-Za-z0-9_-]")

POST_TOOL_USE = "PostToolUse"
PRE_TOOL_USE = "PreToolUse"
USER_PROMPT_SUBMIT = "UserPromptSubmit"


def watcher_key(payload: dict) -> str | None:
    """A sub-agent's tool calls carry its agent_id; it watches and writes apart from its parent session."""
    session_id = str(payload.get("session_id") or "")
    if not session_id:
        return None
    agent_id = str(payload.get("agent_id") or "")
    return f"{session_id}#{agent_id}" if agent_id else session_id


def bash_may_matter(payload: dict) -> bool:
    tool_input = payload.get("tool_input")
    command = str(tool_input.get("command") or "") if isinstance(tool_input, dict) else ""
    return payload.get("tool_name") == "Bash" and (HARNESS_WORD in command or f"{HARNESS_JOB_ENV}=" in command)


def is_home_or_above(folder: str, home: str) -> bool:
    """The same rule as project_settings.is_home_or_above: normalised, without letter case."""
    folder_key = os.path.normpath(folder).casefold()
    home_key = os.path.normpath(home).casefold()
    return home_key == folder_key or home_key.startswith(folder_key.rstrip(os.sep) + os.sep)


def state_file_path() -> str:
    """The same file project_settings names, found with os.path alone to keep this entry fast."""
    configured = os.environ.get(STATE_FILE_ENV)
    if configured:
        return configured
    home = os.path.expanduser("~")
    project_dir = os.environ.get(PROJECT_DIR_ENV) or ""
    folder = os.path.normpath(project_dir) if os.path.isabs(project_dir) else ""
    while folder and not is_home_or_above(folder, home):
        if os.path.lexists(os.path.join(folder, *PROJECT_FILE_PARTS)):
            return project_state_file(folder)
        parent = os.path.dirname(folder)
        folder = "" if parent == folder else parent
    return project_state_file(own_workspace_root())


def own_workspace_root() -> str:
    """The folder that holds this copy of harness/, found from this file's resolved path."""
    workspace = os.path.realpath(__file__)
    for _ in range(WORKSPACE_LEVELS_UP + 1):
        workspace = os.path.dirname(workspace)
    return workspace


def read_regular_file(path: str) -> bytes:
    """Opened without blocking and read only when regular, so a FIFO planted at the project file never hangs the hook."""
    descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise OSError(f"{path} is not a regular file")
        return os.read(descriptor, PROJECT_FILE_BYTE_LIMIT)
    finally:
        os.close(descriptor)


def project_state_file(project_root: str) -> str:
    """The state folder the project file names; the core reports a broken file, so a bad one gets the default here."""
    try:
        state_dir = json.loads(read_regular_file(os.path.join(project_root, *PROJECT_FILE_PARTS))).get("state_dir", DEFAULT_STATE_DIR)
    except (OSError, ValueError, AttributeError):
        state_dir = DEFAULT_STATE_DIR
    if not isinstance(state_dir, str):
        state_dir = DEFAULT_STATE_DIR
    return os.path.join(project_root, *state_dir.split("/"), STATE_FILE_NAME)


def check_may_matter(payload: dict, now: float, throttled: bool) -> bool:
    """False only when the state file says for sure there is nothing to do; anything odd goes to the core."""
    key = watcher_key(payload)
    if not key:
        return False
    try:
        with open(state_file_path()) as state_handle:
            document = json.load(state_handle)
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        return True
    sessions = document.get("sessions") if isinstance(document, dict) else None
    if not isinstance(sessions, dict):
        return True
    watcher = sessions.get(key)
    if watcher is None:
        return False
    if not isinstance(watcher, dict):
        return True
    if not watcher.get("watched"):
        return False
    last_check = watcher.get("last_check")
    recently_checked = isinstance(last_check, (int, float)) and now - last_check < TOOL_CALL_THROTTLE_SECONDS
    return not (throttled and recently_checked)


def warn_once_per_session(payload: dict, message: str) -> None:
    """Same marker scheme as the settings.json missing-file guard; any doubt means warn again rather than stay quiet."""
    session_id = UNSAFE_MARKER_CHARACTERS.sub("", str(payload.get("session_id") or ""))
    state_dir = os.path.dirname(state_file_path())
    marker_folder = os.path.join(state_dir, MISSING_HOOKS_FOLDER)
    if session_id:
        marker = os.path.join(marker_folder, f"{CORE_FILE_NAME}.{session_id}")
        try:
            os.makedirs(marker_folder, exist_ok=True)
            os.mkdir(marker)
        except FileExistsError:
            if os.path.isdir(marker):
                return
        except OSError:
            pass
    print(json.dumps({"systemMessage": message}))


def core_needed(payload: dict, now: float) -> bool:
    event_name = payload.get("hook_event_name")
    if event_name == POST_TOOL_USE:
        return bash_may_matter(payload)
    if event_name in (PRE_TOOL_USE, USER_PROMPT_SUBMIT):
        return check_may_matter(payload, now, throttled=event_name == PRE_TOOL_USE)
    return False


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            raise ValueError("hook payload is not a JSON object")
        hooks_dir = os.path.dirname(os.path.realpath(__file__))
        core_path = os.path.join(hooks_dir, CORE_FILE_NAME)
        if not os.path.isfile(core_path):
            warn_once_per_session(
                payload, f"WARNING: hook helper missing, change notice skipped: {core_path}. Restore it."
            )
            return 0
        now = time.time()
        if core_needed(payload, now):
            sys.path.insert(0, hooks_dir)
            try:
                import change_notice_core  # deferred: its imports cost ~25 ms that idle and throttled calls skip
            except Exception as error:  # noqa: BLE001 - a broken helper warns, it never blocks
                warn_once_per_session(
                    payload,
                    f"WARNING: hook helper failed to load, change notice skipped: {core_path} "
                    f"({type(error).__name__}: {error}). Fix or restore it.",
                )
                return 0
            change_notice_core.handle(payload, now)
    except Exception as error:  # noqa: BLE001 - a notice hook must never block the session
        print(f"change_notice: {type(error).__name__}: {error}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
