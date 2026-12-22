#!/usr/bin/env python3
"""Stop hook: prose this session wrote under the memory's modules/<m>/ needs a new progress block (STANDARD 6.11).

A block is this session's when its heading holds the session's full id, whatever tool wrote it, or when a Write or
Edit call of the session holds that heading. With the block in place it commits each such module's progress.md and the
prose files this session wrote, found from the Write, Edit, MultiEdit and NotebookEdit calls in the session transcript
and its sub-agent transcripts. The repo's
pre-commit hook (gitleaks) runs as usual. It blocks a stop at most once per stop chain: when
stop_hook_active is set, a problem goes out as a systemMessage and never blocks again.
Sub-agents: <session>/subagents/agent-*.meta.json gains "finished": true when a sub-agent ends. This is
an undocumented Claude Code file; a sub-agent without that flag whose transcript changed in the last
30 minutes counts as running, and its writes wait for a later stop (a systemMessage names it).
Attribution caveat: a commit takes each file's whole current content, so hunks another session added
to a file this session also wrote are committed under this session's name. The same holds for a
half-done hunk that a still-running sub-agent left in a file the lead also wrote.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import NoReturn

from memory_paths import (
    MODULES_FOLDER,
    PROGRESS_FILE_NAME,
    cli_owner,
    memory_root,
    module_file,
    read_hook_payload,
    relative_to_memory,
    resolve_path,
)
from memory_shell import environment_assignments, shell_segments
from project_settings import ProjectSettingsError, load_project_settings

WRITING_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
PROGRESS_HEADER = re.compile(r"^## \d{4}-\d{2}-\d{2} · .+ · .+$", re.MULTILINE)
HARNESS_JOB_VARIABLE = "HARNESS_JOB"
HARNESS_JOB_VALUE = re.compile(r"[A-Za-z0-9._:/@+-]+")
SUBAGENT_TRANSCRIPTS_GLOB = "subagents/*.jsonl"
SUBAGENT_META_SUFFIX = ".meta.json"
SUBAGENT_IDLE_SECONDS = 30 * 60
RENAME_OR_COPY_CODES = {"R", "C"}
MEMORY_BRANCH = "main"
LOCK_FILE_NAME = ".lock"
LOCK_WAIT_SECONDS = 20.0
LOCK_POLL_SECONDS = 0.2
GIT_TIMEOUT_SECONDS = 30
FAILURE_TAIL_LINES = 15
SUBJECT_MAX_LENGTH = 72
SUBJECT_ELLIPSIS = "…"
SESSION_LABEL_LENGTH = 8
UNSPECIFIED_JOB = "unspecified"
DEFAULT_AGENT = "claude-code"
GIT_DATE_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
AGENT_AUTHOR_NAME_ENV = "HARNESS_GIT_AUTHOR_NAME"
AGENT_AUTHOR_EMAIL_ENV = "HARNESS_GIT_AUTHOR_EMAIL"
DEFAULT_AGENT_AUTHOR_NAME = "Helm agents"
DEFAULT_AGENT_AUTHOR_EMAIL = "helm-agents@noreply.invalid"


@dataclass
class SessionActivity:
    """What this session (and its sub-agents) wrote, read from the transcripts."""

    written_texts: dict[Path, list[str]] = field(default_factory=dict)
    started_at: str | None = None
    job: str | None = None
    running_subagent_writes: dict[str, list[Path]] = field(default_factory=dict)


@dataclass(frozen=True)
class AttemptedWrite:
    """A writing tool call whose result has not been seen yet."""

    target: Path
    text: str


MessageBuilder = Callable[[list[str]], str]


class CommitFailure(Exception):
    """git refused to commit the session's prose; the message says why."""


def allow_finish(notices: list[str] | None = None) -> NoReturn:
    if notices:
        print(json.dumps({"systemMessage": "\n".join(notices)}))
    sys.exit(0)


def refuse_stop(reason: str, stop_hook_active: bool, notices: list[str]) -> NoReturn:
    """Block once; inside a stop chain that a Stop hook already blocked, only report, so the session can end."""
    if not stop_hook_active:
        print("\n".join([reason, *notices]), file=sys.stderr)
        sys.exit(2)
    allow_finish([f"{reason} The prose is not committed; it stays in the working tree for the next stop.", *notices])


def transcript_entries(transcript_file: Path) -> Iterator[dict]:
    try:
        with transcript_file.open() as transcript:
            for line in transcript:
                try:
                    entry = json.loads(line)
                except (json.JSONDecodeError, ValueError):
                    continue
                if isinstance(entry, dict):
                    yield entry
    except OSError:
        return


def content_blocks(entry: dict) -> list[dict]:
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return [block for block in content if isinstance(block, dict)] if isinstance(content, list) else []


def written_text(tool_name: str, tool_input: dict) -> str:
    if tool_name == "Write":
        return str(tool_input.get("content") or "")
    if tool_name == "NotebookEdit":
        return str(tool_input.get("new_source") or "")
    edits = tool_input.get("edits") or [tool_input]
    return "\n".join(str(edit.get("new_string") or "") for edit in edits if isinstance(edit, dict))


def harness_job_assignments(command: str) -> list[str]:
    """HARNESS_JOB values the command sets: leading NAME=value words, or export/env arguments, never other text."""
    job_values = []
    for segment in shell_segments(command):
        for assignment in environment_assignments(segment.words):
            variable, _, value = assignment.partition("=")
            if variable == HARNESS_JOB_VARIABLE and HARNESS_JOB_VALUE.fullmatch(value):
                job_values.append(value)
    return job_values


def note_tool_use(
    block: dict, entry_dir: str, activity: SessionActivity, pending_writes: dict[str, AttemptedWrite]
) -> None:
    tool_name = str(block.get("name"))
    tool_input = block.get("input") if isinstance(block.get("input"), dict) else {}
    if tool_name == "Bash":
        job_assignments = harness_job_assignments(str(tool_input.get("command") or ""))
        activity.job = job_assignments[-1] if job_assignments else activity.job
    raw_path = tool_input.get("file_path") or tool_input.get("notebook_path")
    if tool_name in WRITING_TOOLS and raw_path:
        pending_writes[str(block.get("id"))] = AttemptedWrite(
            resolve_path(str(raw_path), entry_dir), written_text(tool_name, tool_input)
        )


def note_tool_result(block: dict, activity: SessionActivity, pending_writes: dict[str, AttemptedWrite]) -> None:
    attempted_write = pending_writes.pop(str(block.get("tool_use_id")), None)
    if attempted_write and not block.get("is_error"):
        activity.written_texts.setdefault(attempted_write.target, []).append(attempted_write.text)


def record_transcript(transcript_file: Path, fallback_dir: str, activity: SessionActivity) -> None:
    """Only a write whose tool_result is not an error counts: a refused or failed call wrote nothing."""
    pending_writes: dict[str, AttemptedWrite] = {}
    for entry in transcript_entries(transcript_file):
        if activity.started_at is None and entry.get("timestamp"):
            activity.started_at = str(entry["timestamp"])
        for block in content_blocks(entry):
            if block.get("type") == "tool_use":
                note_tool_use(block, str(entry.get("cwd") or fallback_dir), activity, pending_writes)
            elif block.get("type") == "tool_result":
                note_tool_result(block, activity, pending_writes)


def subagent_finished(subagent_transcript: Path) -> bool:
    """Finished when its meta file says so, when it has no meta file, or when its transcript sat idle 30 minutes."""
    meta_path = subagent_transcript.with_name(subagent_transcript.stem + SUBAGENT_META_SUFFIX)
    if not meta_path.is_file():
        return True
    try:
        if json.loads(meta_path.read_text()).get("finished") is True:
            return True
        return time.time() - subagent_transcript.stat().st_mtime > SUBAGENT_IDLE_SECONDS
    except (OSError, json.JSONDecodeError, ValueError, AttributeError):
        return True


def read_session_activity(transcript_path: Path, session_id: str, fallback_dir: str) -> SessionActivity:
    activity = SessionActivity()
    record_transcript(transcript_path, fallback_dir, activity)
    main_started_at = activity.started_at
    main_job = activity.job
    for subagent_transcript in sorted((transcript_path.parent / session_id).glob(SUBAGENT_TRANSCRIPTS_GLOB)):
        if subagent_finished(subagent_transcript):
            record_transcript(subagent_transcript, fallback_dir, activity)
            continue
        running_activity = SessionActivity()
        record_transcript(subagent_transcript, fallback_dir, running_activity)
        activity.running_subagent_writes[subagent_transcript.stem] = list(running_activity.written_texts)
    activity.started_at = main_started_at or activity.started_at
    activity.job = main_job or activity.job
    return activity


def repo_identity(root: Path) -> tuple[str, str]:
    values = []
    for key in ("user.name", "user.email"):
        try:
            values.append(run_git(root, "config", "--get", key).strip())
        except (CommitFailure, subprocess.TimeoutExpired):
            values.append("")
    return values[0], values[1]


def agent_author_environment(root: Path | None = None) -> dict[str, str]:
    """The hook's commit is authored by the agent identity (the harness CLI uses the same one); the committer stays the repo's user.

    An override that names the repo's own identity would undo that, so it is ignored with a warning.
    """
    name = (os.environ.get(AGENT_AUTHOR_NAME_ENV) or "").strip() or DEFAULT_AGENT_AUTHOR_NAME
    email = (os.environ.get(AGENT_AUTHOR_EMAIL_ENV) or "").strip() or DEFAULT_AGENT_AUTHOR_EMAIL
    if root is not None and (name, email) != (DEFAULT_AGENT_AUTHOR_NAME, DEFAULT_AGENT_AUTHOR_EMAIL):
        repo_name, repo_email = repo_identity(root)
        if (repo_name and name.casefold() == repo_name.casefold()) or (
            repo_email and email.casefold() == repo_email.casefold()
        ):
            print(
                f"memory_stop: {AGENT_AUTHOR_NAME_ENV}/{AGENT_AUTHOR_EMAIL_ENV} names the repo's own identity; "
                "the agent author is used instead",
                file=sys.stderr,
            )
            name, email = DEFAULT_AGENT_AUTHOR_NAME, DEFAULT_AGENT_AUTHOR_EMAIL
    return {**os.environ, "GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email}


def run_git(
    root: Path, *arguments: str, stdin_text: str | None = None, environment: dict[str, str] | None = None
) -> str:
    completed = subprocess.run(
        ["git", "-C", str(root), *arguments],
        input=stdin_text,
        capture_output=True,
        text=True,
        timeout=GIT_TIMEOUT_SECONDS,
        check=False,
        env=environment,
    )
    if completed.returncode != 0:
        output_lines = (completed.stderr.strip() or completed.stdout.strip()).splitlines()
        raise CommitFailure(
            "\n".join(output_lines[-FAILURE_TAIL_LINES:]) or f"git {arguments[0]} exited {completed.returncode}"
        )
    return completed.stdout


def git_date(transcript_timestamp: str) -> str | None:
    try:
        return datetime.fromisoformat(transcript_timestamp.replace("Z", "+00:00")).strftime(GIT_DATE_FORMAT)
    except ValueError:
        return None


def text_at_session_start(root: Path, relative_path: PurePosixPath, started_at: str | None) -> str:
    """The file as committed when the session began; HEAD when the start time is unknown."""
    try:
        revision = "HEAD"
        start_date = git_date(started_at) if started_at else None
        if start_date:
            revision = run_git(root, "rev-list", "-1", f"--before={start_date}", "HEAD").strip()
        return run_git(root, "show", f"{revision}:{relative_path}") if revision else ""
    except (CommitFailure, subprocess.TimeoutExpired):
        return ""


def has_new_progress_block(root: Path, module: str, activity: SessionActivity, session_id: str) -> bool:
    """A header of this session's that occurs more often now than when the session started (same-day repeats count).

    It is this session's when it holds the session id, which is all a shell's write leaves, or when a Write or Edit call
    of the session holds it, since not every header names the id.
    """
    relative_path = PurePosixPath(MODULES_FOLDER, module, PROGRESS_FILE_NAME)
    progress_path = root / relative_path
    if not progress_path.is_file():
        return False
    session_text = "\n".join(activity.written_texts.get(progress_path, []))
    start_counts = Counter(PROGRESS_HEADER.findall(text_at_session_start(root, relative_path, activity.started_at)))
    current_counts = Counter(PROGRESS_HEADER.findall(progress_path.read_text()))
    own_headers = {header for header in current_counts if session_id in header} | set(PROGRESS_HEADER.findall(session_text))
    return any(current_counts[header] > start_counts[header] for header in own_headers)


def session_prose_paths(root: Path, activity: SessionActivity) -> list[PurePosixPath]:
    prose_paths = []
    for target in activity.written_texts:
        relative_path = relative_to_memory(target, root)
        if relative_path is not None and relative_path.parts and cli_owner(relative_path, root) is None:
            prose_paths.append(relative_path)
    return sorted(prose_paths)


def modules_needing_block(prose_paths: list[PurePosixPath]) -> list[str]:
    located_files = [module_file(prose_path) for prose_path in prose_paths]
    return sorted({located.module for located in located_files if located and located.inner_key != PROGRESS_FILE_NAME})


@contextmanager
def repo_lock(root: Path) -> Iterator[None]:
    """The same lock file the harness CLI holds while it commits, so the two never share the index at once."""
    deadline = time.monotonic() + LOCK_WAIT_SECONDS
    with open(root / LOCK_FILE_NAME, "a") as lock_handle:
        while True:
            try:
                fcntl.flock(lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise CommitFailure(f"the memory repo lock stayed busy for {LOCK_WAIT_SECONDS:g}s") from None
                time.sleep(LOCK_POLL_SECONDS)
        try:
            yield
        finally:
            fcntl.flock(lock_handle, fcntl.LOCK_UN)


def porcelain_paths(status_output: str) -> list[str]:
    """Paths from `git status --porcelain=v1 -z`; the old path that follows a rename or copy entry is skipped."""
    paths: set[str] = set()
    skip_old_path = False
    for status_entry in status_output.split("\0"):
        if skip_old_path:
            skip_old_path = False
            continue
        if len(status_entry) <= 3:
            continue
        paths.add(status_entry[3:])
        skip_old_path = bool(RENAME_OR_COPY_CODES & set(status_entry[:2]))
    return sorted(paths)


def changed_paths(root: Path, candidate_paths: list[PurePosixPath]) -> list[str]:
    """Candidates that differ from HEAD and are not ignored."""
    return porcelain_paths(
        run_git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--", *map(str, candidate_paths))
    )


def commit_prose(root: Path, prose_paths: list[PurePosixPath], build_message: MessageBuilder) -> list[str]:
    """Stage and commit exactly the session's changed prose files; returns what was committed."""
    with repo_lock(root):
        branch = run_git(root, "symbolic-ref", "--quiet", "--short", "HEAD").strip()
        if branch != MEMORY_BRANCH:
            raise CommitFailure(f"{root} is on {branch}, not {MEMORY_BRANCH}")
        to_commit = changed_paths(root, prose_paths)
        if not to_commit:
            return []
        run_git(root, "add", "--", *to_commit)
        try:
            run_git(
                root,
                "commit",
                "--quiet",
                "--file=-",
                "--",
                *to_commit,
                stdin_text=build_message(to_commit),
                environment=agent_author_environment(root),
            )
        except (CommitFailure, subprocess.TimeoutExpired) as failure:
            run_git(root, "reset", "--quiet", "--", *to_commit)
            raise CommitFailure(
                f"the commit was refused, most likely by the pre-commit (gitleaks) hook:\n{failure}"
            ) from None
        return to_commit


def commit_message_builder(session_id: str, modules: list[str], job: str) -> MessageBuilder:
    def build_message(committed_paths: list[str]) -> str:
        owners = ", ".join(modules) or "memory"
        subject = f"{owners}: prose — {len(committed_paths)} file(s) from session {session_id[:SESSION_LABEL_LENGTH]}"
        if len(subject) > SUBJECT_MAX_LENGTH:
            subject = subject[: SUBJECT_MAX_LENGTH - len(SUBJECT_ELLIPSIS)].rstrip() + SUBJECT_ELLIPSIS
        block_note = (
            "the session's progress block in each module's progress.md records the change"
            if modules
            else "no module prose changed, so no progress block is needed"
        )
        why = (
            f"Stop-hook commit of the prose this session wrote directly (STANDARD §3 direct-write path); {block_note}."
        )
        trailers = [
            f"Files: {', '.join(committed_paths)}",
            f"Session: {session_id}",
            f"By: {os.environ.get('HARNESS_AGENT') or DEFAULT_AGENT}",
            f"Job: {job}",
        ]
        return f"{subject}\n\n{why}\n\n" + "\n".join(trailers) + "\n"

    return build_message


def memory_folder_name() -> str:
    """The memory folder's name as people know it (its folder name); text only, never a path."""
    try:
        return load_project_settings().memory_folder
    except ProjectSettingsError:
        return "the project memory"


def missing_block_reason(missing_modules: list[str], prose_paths: list[PurePosixPath], session_id: str) -> str:
    located_files = [located for located in map(module_file, prose_paths) if located]
    module_lines = []
    for module in missing_modules:
        module_files = [str(located.inner_path) for located in located_files if located.module == module]
        module_lines.append(f"- modules/{module}/progress.md (this session wrote {', '.join(module_files)})")
    return (
        f"memory_stop: this session wrote prose under {memory_folder_name()}/modules/ but added no progress block for it. "
        "Append one block per module, in the STANDARD §6.11 form, with your session id in the heading "
        f"('## YYYY-MM-DD · <session name> · <agent> (session {session_id})' and its nine lines), then stop again; "
        "the Stop hook then commits the prose. Nothing was committed.\n" + "\n".join(module_lines)
    )


def running_subagent_notices(root: Path, activity: SessionActivity) -> list[str]:
    notices = []
    for agent_name, written_paths in sorted(activity.running_subagent_writes.items()):
        memory_files = [
            str(relative_path) for path in written_paths if (relative_path := relative_to_memory(path, root))
        ]
        if memory_files:
            notices.append(
                f"memory_stop: sub-agent {agent_name} is still running and wrote "
                f"{', '.join(memory_files)} in {memory_folder_name()}; "
                "those files are checked and committed at a stop after it finishes."
            )
    return notices


def main() -> None:
    payload = read_hook_payload()
    if payload is None or not payload.get("transcript_path"):
        allow_finish()
    stop_hook_active = bool(payload.get("stop_hook_active"))
    try:
        root = memory_root()
    except ProjectSettingsError as error:
        refuse_stop(f"memory_stop: this project's helm-kit settings are broken ({error}); prose not checked.",
                    stop_hook_active, [])
    if not (root / ".git").exists():
        allow_finish()
    session_id = str(payload.get("session_id") or Path(str(payload["transcript_path"])).stem)
    activity = read_session_activity(
        Path(str(payload["transcript_path"])), session_id, str(payload.get("cwd") or os.getcwd())
    )
    notices = running_subagent_notices(root, activity)
    prose_paths = session_prose_paths(root, activity)
    if not prose_paths:
        allow_finish(notices)

    modules = modules_needing_block(prose_paths)
    missing_modules = [module for module in modules if not has_new_progress_block(root, module, activity, session_id)]
    if missing_modules:
        refuse_stop(missing_block_reason(missing_modules, prose_paths, session_id), stop_hook_active, notices)

    job = os.environ.get("HARNESS_JOB") or activity.job or UNSPECIFIED_JOB
    block_paths = [PurePosixPath(MODULES_FOLDER, module, PROGRESS_FILE_NAME) for module in modules]
    try:
        commit_prose(root, sorted({*prose_paths, *block_paths}), commit_message_builder(session_id, modules, job))
    except (CommitFailure, subprocess.TimeoutExpired) as failure:
        refuse_stop(
            f"memory_stop: could not commit this session's prose in {root}: {failure}", stop_hook_active, notices
        )
    allow_finish(notices)


if __name__ == "__main__":
    try:
        main()
    except Exception as unexpected:
        print(f"memory_stop: internal error, prose not checked or committed: {unexpected!r}", file=sys.stderr)
