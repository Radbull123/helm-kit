"""The git calls every read and write of the memory goes through, so the time limit and the author of a commit are set in one place."""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
from contextlib import suppress
from pathlib import Path

from harness_core.memory.commit_message import (
    AUTHOR_TRAILER_KEY,
    CHANNEL_TRAILER_KEY,
    PANE_CHANNEL,
    REC_TAG_TRAILER_KEY,
    RECORD_TRAILER_KEY,
    STATUS_TRAILER_KEY,
    VERDICT_TRAILER_KEY,
)
from harness_core.memory.models import GitFailure, GitNotFound, GitTimeout, PaneCommit
from harness_core.project import HARNESS_ROOT, OWNER_VARIABLES
from harness_core.text import comma_list

GIT_TIMEOUT_SECONDS = 30.0
GIT_TIMEOUT_ENV = "HARNESS_GIT_TIMEOUT_SECONDS"
TERMINATE_GRACE_SECONDS = 5.0
GIT_IDENTITY_KEYS = ("user.name", "user.email")
AGENT_AUTHOR_NAME_ENV = "HARNESS_GIT_AUTHOR_NAME"
AGENT_AUTHOR_EMAIL_ENV = "HARNESS_GIT_AUTHOR_EMAIL"
DEFAULT_AGENT_AUTHOR_NAME = "Helm agents"
DEFAULT_AGENT_AUTHOR_EMAIL = "helm-agents@noreply.invalid"
# git log --format=%x1e%b puts this separator before each commit body.
LOG_RECORD_SEPARATOR = "\x1e"
# Each entry of git status --porcelain -z is "XY <path>".
PORCELAIN_STATUS_WIDTH = 3
# Hooks such as gitleaks colour their output; warnings should be plain text.
TERMINAL_COLOUR_CODE = re.compile(r"\x1b\[[0-9;]*m")
TRAILER_FIELD_SEPARATOR = "\x1f"
COMMIT_TRAILER_KEYS = (CHANNEL_TRAILER_KEY, REC_TAG_TRAILER_KEY, RECORD_TRAILER_KEY, STATUS_TRAILER_KEY, VERDICT_TRAILER_KEY, AUTHOR_TRAILER_KEY)
SHORT_SHA_LENGTH = 9  # of a commit, where a person reads it
WITH_FILES = ("--raw", "--no-abbrev", "--no-renames")  # for `pane_commits`: each commit also says what files it left


def git_timeout_seconds() -> float:
    try:
        return float(os.environ.get(GIT_TIMEOUT_ENV) or GIT_TIMEOUT_SECONDS)
    except ValueError:
        return GIT_TIMEOUT_SECONDS


def stop_process_group(process: subprocess.Popen[bytes]) -> None:
    """SIGTERM lets git remove its index.lock; hooks it started go down with the group."""
    with suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGTERM)
    try:
        process.communicate(timeout=TERMINATE_GRACE_SECONDS)
    except subprocess.TimeoutExpired:
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        process.communicate()


def git_config_value(repo_root: Path, key: str) -> str | None:
    try:
        return run_git(repo_root, "config", "--get", key).strip() or None
    except GitTimeout:
        raise
    except GitFailure:
        return None


def agent_author_environment(repo_root: Path | None = None) -> dict[str, str]:
    """A CLI write is authored by the agent identity; the committer stays the repo's own user.name and user.email.

    An override that names the repo's own identity would undo that, so it is ignored with a warning.
    """
    name = (os.environ.get(AGENT_AUTHOR_NAME_ENV) or "").strip() or DEFAULT_AGENT_AUTHOR_NAME
    email = (os.environ.get(AGENT_AUTHOR_EMAIL_ENV) or "").strip() or DEFAULT_AGENT_AUTHOR_EMAIL
    if repo_root is not None and (name, email) != (DEFAULT_AGENT_AUTHOR_NAME, DEFAULT_AGENT_AUTHOR_EMAIL):
        repo_name, repo_email = (git_config_value(repo_root, key) or "" for key in GIT_IDENTITY_KEYS)
        if (repo_name and name.casefold() == repo_name.casefold()) or (repo_email and email.casefold() == repo_email.casefold()):
            print(f"harness: warning: {AGENT_AUTHOR_NAME_ENV}/{AGENT_AUTHOR_EMAIL_ENV} names the repo's own identity; the agent author is used instead", file=sys.stderr)
            name, email = DEFAULT_AGENT_AUTHOR_NAME, DEFAULT_AGENT_AUTHOR_EMAIL
    return {**os.environ, "GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email}


def run_git(repo_dir: Path, *arguments: str, stdin_text: str | None = None, environment: dict[str, str] | None = None) -> str:
    """git's reply as text, every line end read as a file on disk is."""
    reply = run_git_bytes(repo_dir, *arguments, stdin=None if stdin_text is None else stdin_text.encode(), environment=environment)
    return reply.decode().replace("\r\n", "\n").replace("\r", "\n")


def run_git_bytes(repo_dir: Path, *arguments: str, stdin: bytes | None = None, environment: dict[str, str] | None = None) -> bytes:
    """git gets the given environment, or this process's own, without the two owner variables, which it does not use."""
    timeout_seconds = git_timeout_seconds()
    source = os.environ if environment is None else environment
    git_environment = {name: value for name, value in source.items() if name not in OWNER_VARIABLES}
    try:
        process = subprocess.Popen(["git", "-C", str(repo_dir), *arguments], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True, env=git_environment)
    except FileNotFoundError:
        raise GitNotFound("git is not installed or not on PATH") from None
    try:
        stdout, stderr = process.communicate(stdin, timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        stop_process_group(process)
        raise GitTimeout(f"git {arguments[0]} timed out after {timeout_seconds:g}s") from None
    if process.returncode != 0:
        output_lines = TERMINAL_COLOUR_CODE.sub("", (stderr.strip() or stdout.strip()).decode(errors="replace")).splitlines()
        raise GitFailure(output_lines[-1] if output_lines else f"git {arguments[0]} exited with {process.returncode}", "\n".join(output_lines))
    return stdout


def memory_repo_root(folder: Path) -> Path:
    """The git repo that holds this folder (the project memory in the real layout)."""
    resolved_folder = folder.resolve()
    try:
        repo_root = Path(run_git(resolved_folder, "rev-parse", "--show-toplevel").strip()).resolve()
    except GitTimeout:
        raise
    except GitFailure:
        raise GitFailure(f"{resolved_folder} is not in a git repository") from None
    if HARNESS_ROOT.is_relative_to(repo_root):
        raise GitFailure(f"{repo_root} contains the harness itself, so it is not a separate memory repo")
    return repo_root


def text_in_head(repo_root: Path, path: Path) -> str:
    return run_git(repo_root, "show", f"HEAD:{path.resolve().relative_to(repo_root)}")


def committed_text(repo_root: Path, path: Path) -> str | None:
    """`path` as `HEAD` holds it, or None when `HEAD` has no such file."""
    try:
        return run_git(repo_root, "show", f"HEAD:{path.resolve().relative_to(repo_root)}")
    except GitTimeout:
        raise
    except GitFailure:
        return None


def current_branch(repo_root: Path) -> str | None:
    try:
        return run_git(repo_root, "symbolic-ref", "--quiet", "--short", "HEAD").strip()
    except GitTimeout:
        raise
    except GitFailure:
        return None


def pre_commit_hook_rejects(repo_root: Path) -> bool:
    """Re-run the pre-commit hook (honouring core.hooksPath) to tell a hook rejection from other git failures."""
    try:
        run_git(repo_root, "hook", "run", "--ignore-missing", "pre-commit")
    except GitTimeout:
        return False
    except GitFailure:
        return True
    return False


def unstage(repo_root: Path, relative_paths: list[str]) -> None:
    """Best effort, so a later manual commit cannot sweep up a record that failed to commit here."""
    with suppress(GitFailure):
        run_git(repo_root, "reset", "--quiet", "--", *relative_paths)


def stageable_paths(repo_root: Path, relative_paths: list[str]) -> list[str]:
    """Paths that exist, plus removed paths git still tracks (a question moved to the archive)."""
    removed = [path for path in relative_paths if not (repo_root / path).exists()]
    tracked_removed = set(run_git(repo_root, "ls-files", "--", *removed).split("\n")) if removed else set()
    return [path for path in relative_paths if path not in removed or path in tracked_removed]


def uncommitted_paths(repo_root: Path, pathspec: str | None = None, *, every_untracked_file: bool = False) -> list[str]:
    """What `git status` lists, relative to the repo root: everything, or what lies under `pathspec`. An untracked folder is listed
    as the folder, or with `every_untracked_file` as each file in it."""
    options = ["--untracked-files=all"] if every_untracked_file else []
    entries = iter(run_git(repo_root, "status", "--porcelain", "-z", *options, *(["--", pathspec] if pathspec else [])).split("\0"))
    paths: list[str] = []
    for entry in entries:
        if not entry:
            continue
        paths.append(entry[PORCELAIN_STATUS_WIDTH:])
        if entry[0] in "RC":
            next(entries, None)  # a rename or copy is followed by its original path
    return paths


def index_lock_path(repo_root: Path) -> Path:
    """Where git keeps this repo's index lock; git names it, because a worktree or a GIT_DIR moves it."""
    lock_path = Path(run_git(repo_root, "rev-parse", "--git-path", "index.lock").strip())
    return lock_path if lock_path.is_absolute() else repo_root / lock_path


def pane_commits(repo_root: Path, *log_arguments: str, every_channel: bool = False) -> list[PaneCommit]:
    """The commits `git log` selects with these arguments, oldest first, whose trailer block names the control plane's channel `control-pane`;
    with `every_channel`, every commit it selects, each saying whether it names that channel."""
    trailer_fields = [f"%(trailers:key={key},valueonly,separator=%x2C)" for key in COMMIT_TRAILER_KEYS]
    log_format = LOG_RECORD_SEPARATOR + TRAILER_FIELD_SEPARATOR.join(("%H", "%cI", "%s", *trailer_fields))
    output = run_git_bytes(repo_root, "log", "--reverse", "-z", f"--format={log_format}", *log_arguments).decode(errors="replace")  # a file name may be any bytes
    commits = []
    for entry in output.split(LOG_RECORD_SEPARATOR):
        described, _, listed = entry.partition("\0")
        cells = described.strip("\n").split(TRAILER_FIELD_SEPARATOR)
        if len(cells) != log_format.count(TRAILER_FIELD_SEPARATOR) + 1:
            continue
        sha, committed_at, subject, channel, tag, records, status_move, verdict, author = cells
        names_pane_channel = PANE_CHANNEL in comma_list(channel)
        if every_channel or names_pane_channel:
            commits.append(PaneCommit(
                sha=sha, committed_at=committed_at, subject=subject, rec_tag=tag.strip(), records=comma_list(records), names_pane_channel=names_pane_channel,
                status_move=status_move.strip(), verdict=verdict.strip(), written_by=author.partition(" (")[0].strip(), files=files_left(listed)))
    return commits


def files_left(listed: str) -> dict[str, str]:
    """The object of each file a commit left, from `git log --raw -z`: `:<modes> <object before> <object after> <letter>`, then the path."""
    entries = listed.strip("\n\0").split("\0")
    return {path: change.split()[3] for change, path in zip(entries[::2], entries[1::2], strict=False) if not change.endswith("D")}


def blobs_of(repo_root: Path, names: list[str]) -> list[bytes | None]:
    """The content of each named object in one git call, None where the commit held none. git counts sizes in bytes, so the
    reply is cut as bytes and never decoded whole: one file that is not UTF-8 must not cost the others."""
    if not names:
        return []
    reply = run_git_bytes(repo_root, "cat-file", "--batch", stdin="".join(f"{name}\n" for name in names).encode())
    blobs: list[bytes | None] = []
    position = 0
    for _ in names:
        header_end = reply.index(b"\n", position)
        header, position = reply[position:header_end], header_end + 1
        if header.endswith(b" missing"):
            blobs.append(None)
            continue
        size = int(header.split()[-1])
        blobs.append(reply[position:position + size])
        position += size + 1
    return blobs
