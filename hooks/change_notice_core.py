"""Change-notice core: tells a session, in one line, that records landed on a task it read after it read them.

PostToolUse on Bash remembers each `harness status <name>` and the memory HEAD at that moment. PreToolUse (at
most every five minutes per session) and UserPromptSubmit (always) list newer record commits on that task or
module, skipping the session's own commits. For a module it also names each file added to its own outbox
(`outbox/<module>/`) once, and never a file in another team's outbox. "Added" is judged per commit in the window,
not against HEAD: a file added and removed within one window is still named, and a file moved inside the own
outbox is named again. A file that a merge commit itself adds is not named (a merged branch commit is). No CLI
path removes, moves or merges outbox files today. A dotfile in the outbox is skipped, and a file whose name is not
a record id is named as prose. The entry script change_notice.py answers idle and throttled calls without loading
this module, and turns any error raised here into a stderr note. Runs on Python 3.9+.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import shlex
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from project_settings import load_project_settings

STATE_FILE_ENV = "CHANGE_NOTICE_STATE"
STATE_FILE_NAME = "change-notice.json"
MIGRATED_MARKER = PurePosixPath("archive", ".migrated")
HARNESS_JOB_ENV = "HARNESS_JOB"
UNSPECIFIED_JOB = "unspecified"

TOOL_CALL_THROTTLE_SECONDS = 5 * 60
SESSION_RETENTION_SECONDS = 7 * 24 * 60 * 60
LOCK_TIMEOUT_SECONDS = 2.0
LOCK_RETRY_SECONDS = 0.02
GIT_TIMEOUT_SECONDS = 2
MAX_LISTED_RECORDS = 8

POST_TOOL_USE = "PostToolUse"
PRE_TOOL_USE = "PreToolUse"
USER_PROMPT_SUBMIT = "UserPromptSubmit"

WATCHED_NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
ENV_ASSIGNMENT_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=.*", re.DOTALL)
PYTHON_PROGRAM_PATTERN = re.compile(r"python(3(\.[0-9]+)?)?")
HARNESS_PROGRAMS = {"harness", "harness.py"}
STATUS_SUBCOMMAND = "status"
SHELL_COMMAND_SEPARATORS = re.compile(r"&&|\|\||[;|&\n()]")
JOB_SETTING_COMMANDS = {"export", "env"}
COMMIT_SHA_PATTERN = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
GIT_NOT_ANCESTOR_EXIT = 1
RECORD_ID_PATTERN = re.compile(r"[A-Z]+(-[A-Za-z0-9]+)*-[0-9]+")

OLD_TASKS_FOLDER = "tasks"
OLD_LEDGER_KINDS = {
    "decisions.jsonl": "decision",
    "questions.jsonl": "question",
    "steps.jsonl": "step",
    "actions.jsonl": "action",
    "evidence.jsonl": "evidence",
    "knowledge.jsonl": "knowledge",
}
DERIVED_RECORD_FILES = {"handoff.md"}
MODULES_FOLDER = "modules"
OUTBOX_FOLDER = "outbox"
SHARED_RECORD_FOLDERS = ("decisions", "inbox", "escalations", "warnings")
TOP_FOLDER_KINDS = {"decisions": "decision", "inbox": "question", "escalations": "escalation", "warnings": "warning"}
MODULE_FOLDER_KINDS = {"evidence": "evidence", "actions": "action", "domain": "knowledge"}
DIRECT_WRITE_KIND = "prose"
KINDS_LISTED_FIRST = ("decision", "question", "answered", "corrected", "escalated", "escalation", "warning")

FIELD_SEPARATOR = "\x1f"
COMMIT_SEPARATOR = "\x1e"
LIST_SEPARATOR = "\x1d"
COMMIT_LOG_FORMAT = (
    "%x1e%H%x1f"
    "%(trailers:key=Record,valueonly,separator=%x1d)%x1f"
    "%(trailers:key=Job,valueonly,separator=%x1d)%x1f"
    "%(trailers:key=Module,valueonly,separator=%x1d)%x1f"
    "%(trailers:key=Session,valueonly,separator=%x1d)%x1f"
)
COMMIT_LOG_FIELD_COUNT = 6


class StateError(Exception):
    """The state file exists but does not hold the shape this hook writes."""


class UnknownSeenCommit(RuntimeError):
    """The SHA a session saw is no longer a commit in the memory repo."""


@dataclass(frozen=True)
class RecordMention:
    record_id: str
    kind: str

    def label(self) -> str:
        return f"{self.record_id} ({self.kind})"


@dataclass(frozen=True)
class MemoryCommit:
    sha: str
    record_paths: list[str]
    job: str
    modules: list[str]
    session: str
    changed_paths: list[str]

    def written_by(self, session_id: str, jobs: set[str]) -> bool:
        """Stop-hook commits carry the session id; CLI commits carry only the job."""
        return self.session == session_id or self.job in jobs


@dataclass(frozen=True)
class CommandLine:
    """One simple shell command: its leading NAME=value assignments, then its words."""

    assignments: list[str]
    words: list[str]


@dataclass(frozen=True)
class LogRange:
    """Revision options and the range git log reads; the range always follows --end-of-options."""

    options: list[str]
    revisions: str


@dataclass(frozen=True)
class CheckOutcome:
    """Per watched name: the notice sentence to speak, and the HEAD its seen may move to."""

    sentences: dict[str, str]
    advanced_seen: dict[str, str]


@dataclass(frozen=True)
class WatchScope:
    """Where one watched task (old layout) or module (new layout) keeps its records."""

    name: str
    new_layout: bool

    def own_folders(self) -> tuple[str, ...]:
        if not self.new_layout:
            return (f"{OLD_TASKS_FOLDER}/{self.name}/",)
        return (f"{MODULES_FOLDER}/{self.name}/", f"{OUTBOX_FOLDER}/{self.name}/")

    def log_paths(self) -> list[str]:
        own_paths = [folder.rstrip("/") for folder in self.own_folders()]
        return [*own_paths, *SHARED_RECORD_FOLDERS] if self.new_layout else own_paths

    def owns(self, relative_path: str) -> bool:
        return relative_path.startswith(self.own_folders())

    def own_outbox(self) -> str | None:
        return f"{OUTBOX_FOLDER}/{self.name}/" if self.new_layout else None

    def foreign_outbox(self, relative_path: str) -> bool:
        """A path in some team's outbox that is not this module's own: never named to this watcher."""
        return relative_path.startswith(f"{OUTBOX_FOLDER}/") and not self.owns(relative_path)

    def concerns(self, commit: MemoryCommit) -> bool:
        """A shared folder (decisions/, inbox/) counts only when the commit's Module trailer names the module."""
        return any(self.owns(path) for path in commit.changed_paths) or self.name in commit.modules


@dataclass
class Watcher:
    """One session's (or sub-agent's) watched names, the HEAD it last saw for each, and its own jobs."""

    watched: dict[str, str] = field(default_factory=dict)
    jobs: list[str] = field(default_factory=list)
    last_check: float = 0.0
    touched: float = 0.0

    @classmethod
    def from_json(cls, entry: object) -> Watcher:
        if not isinstance(entry, dict):
            raise StateError("a session entry is not an object")
        watched = entry.get("watched", {})
        jobs = entry.get("jobs", [])
        last_check = entry.get("last_check", 0.0)
        touched = entry.get("touched", 0.0)
        if not isinstance(watched, dict) or not all(
            isinstance(name, str) and isinstance(sha, str) and COMMIT_SHA_PATTERN.fullmatch(sha)
            for name, sha in watched.items()
        ):
            raise StateError("'watched' is not a map of names to full commit SHAs")
        if not isinstance(jobs, list) or not all(isinstance(job, str) for job in jobs):
            raise StateError("'jobs' is not a list of strings")
        if not isinstance(last_check, (int, float)) or not isinstance(touched, (int, float)):
            raise StateError("'last_check' or 'touched' is not a number")
        return cls(dict(watched), list(jobs), float(last_check), float(touched))

    def to_json(self) -> dict:
        return {"watched": self.watched, "jobs": self.jobs, "last_check": self.last_check, "touched": self.touched}


@dataclass
class NoticeState:
    watchers: dict[str, Watcher] = field(default_factory=dict)

    @classmethod
    def from_json(cls, document: object) -> NoticeState:
        sessions = document.get("sessions") if isinstance(document, dict) else None
        if not isinstance(sessions, dict):
            raise StateError("no 'sessions' object")
        return cls({key: Watcher.from_json(entry) for key, entry in sessions.items()})

    def to_json(self, now: float) -> dict:
        kept = {
            key: watcher.to_json()
            for key, watcher in self.watchers.items()
            if now - watcher.touched < SESSION_RETENTION_SECONDS
        }
        return {"sessions": kept}


def note(message: str) -> None:
    print(f"change_notice: {message}", file=sys.stderr)


def state_file() -> Path:
    configured = os.environ.get(STATE_FILE_ENV)
    return Path(configured) if configured else load_project_settings().state_dir / STATE_FILE_NAME


def memory_root() -> Path:
    return Path(os.path.realpath(load_project_settings().memory_dir()))


def is_new_layout(root: Path) -> bool:
    return (root / MIGRATED_MARKER).is_file()


def load_state(path: Path) -> NoticeState:
    if not path.exists():
        return NoticeState()
    try:
        document = json.loads(path.read_text())
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise StateError(f"not JSON ({error})") from error
    return NoticeState.from_json(document)


def save_state(path: Path, state: NoticeState, now: float) -> None:
    """Write to a temporary file in the same folder, then rename it over the state file; callers hold the lock."""
    temporary_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary_path.write_text(json.dumps(state.to_json(now)))
    os.replace(temporary_path, path)


@contextmanager
def state_lock(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_name(path.name + ".lock"), "w") as lock_file:
        deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
        while True:
            try:
                fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise TimeoutError(f"state lock busy for {LOCK_TIMEOUT_SECONDS}s") from None
                time.sleep(LOCK_RETRY_SECONDS)
        try:
            yield
        finally:
            fcntl.flock(lock_file, fcntl.LOCK_UN)


def watcher_key(payload: dict) -> str | None:
    """A sub-agent's tool calls carry its agent_id; it watches and writes apart from its parent session."""
    session_id = str(payload.get("session_id") or "")
    if not session_id:
        return None
    agent_id = str(payload.get("agent_id") or "")
    return f"{session_id}#{agent_id}" if agent_id else session_id


def run_git(root: Path, *arguments: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(root), *arguments], capture_output=True, text=True, timeout=GIT_TIMEOUT_SECONDS
    )
    if completed.returncode != 0:
        raise RuntimeError(f"git {arguments[0]} failed: {completed.stderr.strip()}")
    return completed.stdout


def memory_head(root: Path) -> str:
    return run_git(root, "rev-parse", "HEAD").strip()


# ---------------------------------------------------------------- reading Bash commands


def assignment_prefix_length(words: list[str]) -> int:
    length = 0
    while length < len(words) and ENV_ASSIGNMENT_PATTERN.fullmatch(words[length]):
        length += 1
    return length


def command_lines(command: str) -> list[CommandLine]:
    lines = []
    for segment in SHELL_COMMAND_SEPARATORS.split(command):
        try:
            words = shlex.split(segment, comments=True)
        except ValueError:
            continue
        prefix_length = assignment_prefix_length(words)
        lines.append(CommandLine(words[:prefix_length], words[prefix_length:]))
    return lines


def program_words(line: CommandLine) -> list[str]:
    """The words from the program on, with a python launcher and its options dropped."""
    words = list(line.words)
    if words and PYTHON_PROGRAM_PATTERN.fullmatch(PurePosixPath(words[0]).name):
        words.pop(0)
        while words and words[0].startswith("-"):
            words.pop(0)
    return words


def status_names(command: str) -> list[str]:
    """Names from every `harness status <name>` the command runs, in any form the CLI is called."""
    names = []
    for line in command_lines(command):
        words = program_words(line)
        if len(words) < 2 or PurePosixPath(words[0]).name not in HARNESS_PROGRAMS or words[1] != STATUS_SUBCOMMAND:
            continue
        operands = [word for word in words[2:] if not word.startswith("-")]
        if operands and WATCHED_NAME_PATTERN.fullmatch(operands[0]):
            names.append(operands[0])
    return names


def session_jobs(command: str) -> list[str]:
    """HARNESS_JOB values set as a prefix or through `export` or `env`; never one named in an argument."""
    jobs = []
    for line in command_lines(command):
        assignments = list(line.assignments)
        if not assignments and line.words and line.words[0] in JOB_SETTING_COMMANDS:
            arguments = line.words[1:]
            assignments = arguments[: assignment_prefix_length(arguments)]
        for assignment in assignments:
            variable, _, value = assignment.partition("=")
            if variable == HARNESS_JOB_ENV and value and value != UNSPECIFIED_JOB:
                jobs.append(value)
    return jobs


def own_jobs(watcher: Watcher) -> set[str]:
    jobs = set(watcher.jobs)
    environment_job = os.environ.get(HARNESS_JOB_ENV)
    if environment_job:
        jobs.add(environment_job)
    jobs.discard(UNSPECIFIED_JOB)
    return jobs


def remember_status_reads(payload: dict, now: float) -> None:
    if payload.get("tool_name") != "Bash":
        return
    key = watcher_key(payload)
    tool_input = payload.get("tool_input")
    command = str(tool_input.get("command") or "") if isinstance(tool_input, dict) else ""
    names = status_names(command)
    jobs = session_jobs(command)
    if not key or not (names or jobs):
        return
    path = state_file()
    with state_lock(path):
        try:
            state = load_state(path)
        except StateError as error:
            note(f"state file {path} unreadable ({error}); starting a new one")
            state = NoticeState()
        watcher = state.watchers.setdefault(key, Watcher())
        if names:
            head = memory_head(memory_root())
            watcher.watched.update({name: head for name in names})
        watcher.jobs.extend(job for job in jobs if job not in watcher.jobs)
        watcher.touched = now
        save_state(path, state, now)


# ---------------------------------------------------------------- reading memory commits


def parse_commit_log(log_text: str) -> list[MemoryCommit]:
    commits = []
    for chunk in log_text.split(COMMIT_SEPARATOR):
        fields = chunk.split(FIELD_SEPARATOR)
        if len(fields) != COMMIT_LOG_FIELD_COUNT:
            continue
        sha, records, job, modules, session, names = fields
        commits.append(
            MemoryCommit(
                sha=sha,
                record_paths=[record.strip() for record in records.split(LIST_SEPARATOR) if record.strip()],
                job=job.strip(),
                modules=[
                    module.strip() for module in modules.replace(LIST_SEPARATOR, ",").split(",") if module.strip()
                ],
                session=session.strip(),
                changed_paths=[line for line in names.splitlines() if line.strip()],
            )
        )
    return list(reversed(commits))


def mention_for_path(relative_path: str, record_id: str | None) -> RecordMention | None:
    path = PurePosixPath(relative_path)
    file_name = path.name
    if file_name.casefold() in DERIVED_RECORD_FILES:
        return None
    dotted_parts = file_name.split(".")
    stem_id = dotted_parts[0]
    if record_id is None:
        record_id = stem_id if RECORD_ID_PATTERN.fullmatch(stem_id) else file_name
    parts = path.parts
    if file_name in OLD_LEDGER_KINDS:
        kind = OLD_LEDGER_KINDS[file_name]
    elif parts[0] == OUTBOX_FOLDER and len(dotted_parts) > 2:
        kind = dotted_parts[1]
    elif parts[0] in TOP_FOLDER_KINDS:
        kind = TOP_FOLDER_KINDS[parts[0]]
    elif parts[0] == MODULES_FOLDER and len(parts) > 3 and parts[2] in MODULE_FOLDER_KINDS:
        kind = MODULE_FOLDER_KINDS[parts[2]]
    else:
        kind = stem_id
    return RecordMention(record_id, kind)


def commit_mentions(commit: MemoryCommit, scope: WatchScope, added_outbox_paths: list[str]) -> list[RecordMention]:
    """Record trailers name the records; a commit without one (a Stop-hook prose commit) names its files.

    Each file the commit added to the module's own outbox is named by its id and kind, whatever the trailers say;
    another team's outbox file is never named, even when the commit's Module trailer names this module.
    """
    mentions = []
    for record in commit.record_paths:
        record_path, _, record_rest = record.partition(" ")
        if scope.foreign_outbox(record_path):
            continue
        record_id = record_rest.split()[0] if record_rest.split() else None
        mention = mention_for_path(record_path, record_id)
        if mention:
            mentions.append(mention)
    if not commit.record_paths:
        for changed_path in filter(scope.owns, commit.changed_paths):
            file_name = PurePosixPath(changed_path).name
            if changed_path.startswith(f"{OUTBOX_FOLDER}/") or file_name.casefold() in DERIVED_RECORD_FILES:
                continue
            mentions.append(RecordMention(file_name, DIRECT_WRITE_KIND))
    for added_path in added_outbox_paths:
        file_name = PurePosixPath(added_path).name
        if file_name.startswith("."):
            continue
        if RECORD_ID_PATTERN.fullmatch(file_name.split(".")[0]):
            mention = mention_for_path(added_path, None)
        else:
            mention = RecordMention(file_name, DIRECT_WRITE_KIND)
        if mention:
            mentions.append(mention)
    return mentions


def log_range(root: Path, seen: str, head: str) -> LogRange:
    """After rewritten history (an amend, a reset) seen is off HEAD's line: list only commits whose patch is new."""
    ancestry = subprocess.run(
        ["git", "-C", str(root), "merge-base", "--is-ancestor", "--end-of-options", seen, head],
        capture_output=True,
        text=True,
        timeout=GIT_TIMEOUT_SECONDS,
    )
    if ancestry.returncode == 0:
        return LogRange([], f"{seen}..{head}")
    if ancestry.returncode == GIT_NOT_ANCESTOR_EXIT:
        return LogRange(["--cherry-pick", "--right-only"], f"{seen}...{head}")
    raise UnknownSeenCommit(ancestry.stderr.strip() or f"merge-base exited {ancestry.returncode}")


def read_commits(root: Path, revision_range: LogRange, scope: WatchScope) -> list[MemoryCommit]:
    log_text = run_git(
        root,
        "log",
        "--no-color",
        f"--format={COMMIT_LOG_FORMAT}",
        "--name-only",
        *revision_range.options,
        "--end-of-options",
        revision_range.revisions,
        "--",
        *scope.log_paths(),
    )
    return parse_commit_log(log_text)


def added_outbox_files(root: Path, revision_range: LogRange, scope: WatchScope) -> dict[str, list[str]]:
    """Per commit SHA, the files it added under the module's own outbox; a removed or edited file is not new."""
    own_outbox = scope.own_outbox()
    if own_outbox is None:
        return {}
    log_text = run_git(
        root,
        "log",
        "--no-color",
        "--no-renames",
        "--diff-filter=A",
        "--format=%x1e%H",
        "--name-only",
        *revision_range.options,
        "--end-of-options",
        revision_range.revisions,
        "--",
        own_outbox.rstrip("/"),
    )
    added: dict[str, list[str]] = {}
    for chunk in log_text.split(COMMIT_SEPARATOR):
        lines = [line for line in chunk.splitlines() if line.strip()]
        if lines:
            added[lines[0].strip()] = lines[1:]
    return added


def new_mentions(root: Path, name: str, seen: str, head: str, session_id: str, jobs: set[str]) -> list[RecordMention]:
    scope = WatchScope(name, is_new_layout(root))
    revision_range = log_range(root, seen, head)
    added_outbox = added_outbox_files(root, revision_range, scope)
    mentions: list[RecordMention] = []
    for commit in read_commits(root, revision_range, scope):
        if commit.written_by(session_id, jobs) or not scope.concerns(commit):
            continue
        commit_list = commit_mentions(commit, scope, added_outbox.get(commit.sha, []))
        mentions.extend(mention for mention in commit_list if mention not in mentions)
    return mentions


def listing_rank(mention: RecordMention) -> int:
    if mention.kind in KINDS_LISTED_FIRST:
        return KINDS_LISTED_FIRST.index(mention.kind)
    return len(KINDS_LISTED_FIRST)


def notice_sentence(name: str, mentions: list[RecordMention]) -> str:
    """Decisions and questions lead when the list is cut; within a kind the oldest record comes first."""
    ranked = sorted(mentions, key=listing_rank)
    labels = [mention.label() for mention in ranked[:MAX_LISTED_RECORDS]]
    hidden_count = len(mentions) - len(labels)
    listed = ", ".join(labels) + (f" and {hidden_count} more" if hidden_count else "")
    return f"New in {name} since you read it: {listed} — run harness status {name} before your next step."


# ---------------------------------------------------------------- checking


def check_is_due(watcher: Watcher | None, now: float, throttled: bool) -> bool:
    """Tool calls check at most every TOOL_CALL_THROTTLE_SECONDS; a user prompt always checks."""
    if not watcher or not watcher.watched:
        return False
    return not throttled or now - watcher.last_check >= TOOL_CALL_THROTTLE_SECONDS


def read_changes(watched: dict[str, str], session_id: str, jobs: set[str]) -> CheckOutcome:
    """Runs without the state lock. A seen SHA git no longer knows restarts from HEAD; a timeout retries next check."""
    root = memory_root()
    head = memory_head(root)
    sentences = {}
    advanced_seen = {}
    for name, seen in watched.items():
        if seen == head:
            continue
        try:
            mentions = new_mentions(root, name, seen, head, session_id, jobs)
        except UnknownSeenCommit as error:
            note(f"{name}: seen commit {seen[:12]} is gone ({error}); watching from {head[:12]} on")
            mentions = []
        except (RuntimeError, subprocess.TimeoutExpired) as error:
            note(f"{name}: cannot read changes since {seen[:12]} ({type(error).__name__}: {error}); will retry")
            continue
        if mentions:
            sentences[name] = notice_sentence(name, mentions)
        advanced_seen[name] = head
    return CheckOutcome(sentences, advanced_seen)


def check_for_changes(payload: dict, now: float, throttled: bool) -> str | None:
    """Stamps last_check before the git work; afterwards speaks only for names whose seen it still owns.

    If another check or a `harness status` read moved seen meanwhile, that one owns the news, so this one stays quiet.
    """
    key = watcher_key(payload)
    path = state_file()
    if not key or not path.exists():
        return None
    with state_lock(path):
        state = load_state(path)
        watcher = state.watchers.get(key)
        if not check_is_due(watcher, now, throttled):
            return None
        watcher.last_check = now
        watcher.touched = now
        save_state(path, state, now)
        started_from = dict(watcher.watched)
        jobs = own_jobs(watcher)
    outcome = read_changes(started_from, str(payload.get("session_id")), jobs)
    with state_lock(path):
        state = load_state(path)
        watcher = state.watchers.get(key)
        spoken = []
        if watcher:
            for name, head in outcome.advanced_seen.items():
                if watcher.watched.get(name) != started_from[name]:
                    continue
                watcher.watched[name] = head
                if name in outcome.sentences:
                    spoken.append(outcome.sentences[name])
            save_state(path, state, now)
    return " ".join(spoken) or None


def emit_context(event_name: str, context: str) -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event_name, "additionalContext": context}}))


def handle(payload: dict, now: float) -> None:
    event_name = payload.get("hook_event_name")
    if event_name == POST_TOOL_USE:
        remember_status_reads(payload, now)
    elif event_name in (PRE_TOOL_USE, USER_PROMPT_SUBMIT):
        context = check_for_changes(payload, now, throttled=event_name == PRE_TOOL_USE)
        if context:
            emit_context(event_name, context)
