"""The memory repository, below every rule about what a record means: how its files are read, locked, replaced and committed with
git, the `Memory` folder layout, and the pane log, which is read from its commits and rendered here. A write that skips this layer
skips the lock and the commit."""

from __future__ import annotations

import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from harness_core.common import HARNESS_ROOT, MEMORY_ENV_NAMES, MEMORY_FOLDER_NAME, WORKSPACE_ROOT, as_list, comma_list, one_line, refuse

LOCK_FILE_NAME = ".lock"
# People's decisions first, then the agent desks (STANDARD §6.1 INDEX order).
DECISION_PREFIX_ORDER = ("D-T", "D-P", "D-CTO", "D-CEO")
RECORD_NUMBER_WIDTH = 4
DECISION_ID_PATTERN = re.compile(r"(D-(?:T|P|CTO|CEO))-([0-9]+)")
TARGET_TAG_PREFIX = "target:"

MAYBE_ANSWERED_TAG_PREFIX = "maybe-answered:"
RECORD_ID_TAG_PREFIXES = (MAYBE_ANSWERED_TAG_PREFIX, TARGET_TAG_PREFIX)
# Fixture records own these numbers for every id kind: the CLI never assigns one, and doctor flags any it finds.
FIXTURE_NUMBERS = range(9000, 10000)
TRAILING_NUMBER_PATTERN = re.compile(r"([0-9]+)$")
ACCEPTANCE_ID_PATTERN = re.compile(r"([^\s:]+):")
PLAIN_YAML_TEXT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/@+-]*")
YAML_RESERVED_WORDS = ("null", "true", "false", "yes", "no", "on", "off", "~")
INTEGER_TEXT = re.compile(r"-?[0-9]+")
# YAML 1.1 and 1.2 readers turn these into numbers, so such text is always quoted.
NUMBER_LIKE_TEXT = re.compile(r"[-+]?(\.[0-9]+|[0-9][0-9_]*(\.[0-9_]*)?)([eE][-+]?[0-9]+)?|0x[0-9A-Fa-f]+|0o[0-7]+|[0-9]+(:[0-9]+)+")
INLINE_LIST_MAX_WIDTH = 100
NONE_GIVEN = "none"

MEMORY_BRANCH = "main"
SUBJECT_MAX_LENGTH = 72
SUBJECT_ELLIPSIS = "…"
UNSPECIFIED_JOB = "unspecified"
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
SHORT_SHA_LENGTH = 9
# Hooks such as gitleaks colour their output; warnings should be plain text.
TERMINAL_COLOUR_CODE = re.compile(r"\x1b\[[0-9;]*m")
HOOK_RULE_ID = re.compile(r"RuleID:\s+(\S+)")
DIGEST_DIR_NAME = "digest"
REC_TAG_NONE = "rec:none"
REC_TAG_HEX_LENGTH = 8
REC_TAG_PATTERN = re.compile(rf"rec:[0-9a-f]{{{REC_TAG_HEX_LENGTH}}}")
ESCALATION_ID_PATTERN = re.compile(r"E-[0-9]{4,}")
PANE_CHANNEL = "control-pane"
CHANNEL_TRAILER_KEY = "Channel"
REC_TAG_TRAILER_KEY = "Rec-Tag"
TRAILER_FIELD_SEPARATOR = "\x1f"
RECORD_TRAILER_KEY = "Record"
STATUS_ACTION = "status"
STATUS_TRAILER_KEY = "Status"
CONVERSATION_KIND = "conversation"
COMMIT_DEADLINE_MARGIN_SECONDS = 5
COMMIT_OUT_OF_TIME = "the write ran out of time before its commit; nothing was written; send the turn again"
PANE_STEP_KINDS = {"claim": "claim", "answer": "partial", "verdict": "verdict", "decision": "decision", CONVERSATION_KIND: CONVERSATION_KIND, STATUS_ACTION: STATUS_ACTION}
PANE_COMMIT_LABEL = re.compile(rf"[^:]+: (\S+) ({'|'.join(PANE_STEP_KINDS)})\b")
PANE_LOG_FIELDS = ("sha", "committed_at", "subject", "channel", "rec_tag", "records", "status_move")


# ---------------------------------------------------------------- YAML frontmatter


def yaml_value(value: object) -> str:
    """One-line YAML for the values records hold; anything not plainly safe is written as a JSON (YAML double-quoted) string."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(yaml_value(item) for item in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{key}: {yaml_value(item)}" for key, item in value.items()) + "}"
    text = str(value)
    plain = PLAIN_YAML_TEXT.fullmatch(text) and not NUMBER_LIKE_TEXT.fullmatch(text)
    if plain and text.lower() not in YAML_RESERVED_WORDS and not text.endswith(":"):
        return text
    return json.dumps(text, ensure_ascii=False)


def split_flow_items(inner: str) -> list[str]:
    items: list[str] = []
    depth, in_quotes, current = 0, False, ""
    for index, character in enumerate(inner):
        if character == '"' and (index == 0 or inner[index - 1] != "\\"):
            in_quotes = not in_quotes
        if not in_quotes and character in "[{":
            depth += 1
        elif not in_quotes and character in "]}":
            depth -= 1
        if character == "," and depth == 0 and not in_quotes:
            items.append(current.strip())
            current = ""
            continue
        current += character
    items.append(current.strip())
    return items


def parse_yaml_value(raw_value: str) -> object:
    text = raw_value.strip()
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        return [parse_yaml_value(item) for item in split_flow_items(inner)] if inner else []
    if text.startswith("{") and text.endswith("}"):
        inner = text[1:-1].strip()
        return {key.strip(): parse_yaml_value(item) for key, _, item in (entry.partition(":") for entry in split_flow_items(inner))} if inner else {}
    if text.startswith('"'):
        return json.loads(text)
    if text.startswith("'") and text.endswith("'"):
        return text[1:-1].replace("''", "'")
    if text in ("", "null", "~"):
        return None
    if text in ("true", "false"):
        return text == "true"
    if INTEGER_TEXT.fullmatch(text):
        return int(text)
    return re.split(r"\s+#", text, maxsplit=1)[0]


def parse_frontmatter(header: str) -> dict:
    fields: dict = {}
    block_list_key: str | None = None
    for line in header.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if block_list_key and stripped.startswith("- "):
            fields[block_list_key].append(parse_yaml_value(stripped[2:]))
            continue
        key, _, value = line.partition(":")
        if line.startswith((" ", "\t")):
            continue
        block_list_key = key.strip() if not value.strip() else None
        fields[key.strip()] = [] if block_list_key else parse_yaml_value(value)
    return fields


@dataclass
class RecordFile:
    """A record file: frontmatter fields in file order, and the Markdown body after them."""

    path: Path
    fields: dict
    body: str

    @property
    def record_id(self) -> str:
        return self.fields.get("id") or self.path.name.removesuffix(".md")

    def section(self, heading: str) -> str:
        return section_text(self.body, heading)

    def render(self) -> str:
        return render_record(self.fields, self.body)


def render_record(fields: dict, body: str) -> str:
    """Every record the CLI writes passes here, so its tags are always stored in one form."""
    stored = {**fields, "tags": normalised_tag_list(fields["tags"])} if fields.get("tags") is not None else fields
    header = "".join(f"{key}: {yaml_value(value)}\n" for key, value in stored.items())
    return f"---\n{header}---\n{body}"


def parse_record_text(path: Path, text: str) -> RecordFile:
    if not text.startswith("---\n"):
        raise ValueError(f"{path.name} has no frontmatter")
    header, separator, body = text[len("---\n"):].partition("\n---\n")
    if not separator:
        header, separator, body = text[len("---\n"):].partition("---\n")
    if not separator:
        raise ValueError(f"{path.name} has no closing frontmatter line")
    return RecordFile(path, parse_frontmatter(header), body)


def read_record(path: Path) -> RecordFile:
    return parse_record_text(path, path.read_text())


def section_text(body: str, heading: str) -> str:
    match = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", body, re.DOTALL | re.MULTILINE)
    return match.group(1).strip() if match else ""


def replace_section(body: str, heading: str, new_text: str) -> str:
    pattern = re.compile(rf"(^## {re.escape(heading)}\n)(.*?)(?=^## |\Z)", re.DOTALL | re.MULTILINE)
    if pattern.search(body):
        return pattern.sub(lambda match: f"{match.group(1)}{new_text}\n\n" if match.end() < len(body) else f"{match.group(1)}{new_text}\n", body, count=1)
    return f"{body.rstrip()}\n\n## {heading}\n{new_text}\n"


def body_title(body: str) -> str:
    for line in body.splitlines():
        if line.startswith("# "):
            return line.partition(" · ")[2] or line[2:]
    return ""


def bullet_list(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items) if items else NONE_GIVEN


def record_number(record_id: str) -> int:
    match = TRAILING_NUMBER_PATTERN.search(record_id)
    return int(match.group(1)) if match else 0


def normalised_tag(tag: object) -> str:
    """A tag that names a record (maybe-answered:K-nnn, target:D-T-nnnn) keeps the id's case; only its prefix is folded."""
    trimmed = str(tag).strip()
    for prefix in RECORD_ID_TAG_PREFIXES:
        if trimmed.casefold().startswith(prefix):
            return prefix + trimmed[len(prefix):]
    return trimmed.casefold()


def normalised_tag_list(tags: object) -> list[str]:
    """The one form tags are stored in: trimmed, case-folded except a record id after a RECORD_ID_TAG_PREFIXES prefix, a list (a scalar becomes one item), duplicates dropped, first-seen order kept."""
    normalised = (normalised_tag(tag) for tag in as_list(tags))
    return list(dict.fromkeys(tag for tag in normalised if tag))


# ---------------------------------------------------------------- roadmap.json


def format_json(value: object, indent: int = 0, line_prefix_width: int = 0) -> str:
    """Two-space JSON like the roadmap template: a short list of scalars stays on its line."""
    pad = "  " * indent
    if isinstance(value, dict):
        if not value:
            return "{}"
        entries = []
        for key, item in value.items():
            key_text = f'{pad}  {json.dumps(key, ensure_ascii=False)}: '
            entries.append(key_text + format_json(item, indent + 1, len(key_text)))
        return "{\n" + ",\n".join(entries) + f"\n{pad}}}"
    if isinstance(value, list):
        if not value:
            return "[]"
        if all(not isinstance(item, (dict, list)) for item in value):
            inline = "[" + ", ".join(json.dumps(item, ensure_ascii=False) for item in value) + "]"
            if line_prefix_width + len(inline) <= INLINE_LIST_MAX_WIDTH:
                return inline
        item_pad = f"{pad}  "
        return "[\n" + ",\n".join(item_pad + format_json(item, indent + 1, len(item_pad)) for item in value) + f"\n{pad}]"
    return json.dumps(value, ensure_ascii=False)


def acceptance_ids(acceptance: list[str] | None) -> list[str]:
    return [match.group(1) for item in acceptance or [] if (match := ACCEPTANCE_ID_PATTERN.match(item))]


@dataclass
class Roadmap:
    path: Path
    data: dict

    @cached_property
    def commits_touching(self) -> list[PaneCommit]:
        """`git log` of this file, oldest first and from every channel, read once per roadmap; empty when git cannot say."""
        try:
            return pane_commits(self.path.parent, "--", self.path.name, every_channel=True)
        except (GitFailure, GitNotFound):
            return []

    @property
    def module(self) -> str:
        return self.path.parent.name

    @property
    def iterations(self) -> list[dict]:
        return self.data.get("iterations", [])

    @property
    def features(self) -> list[dict]:
        return self.data.get("features", [])

    def iteration(self, iteration_id: str) -> dict | None:
        return next((iteration for iteration in self.iterations if iteration.get("id") == iteration_id), None)

    def feature(self, feature_id: str) -> dict | None:
        return next((feature for feature in self.features if feature.get("id") == feature_id), None)

    def item_ids(self) -> set[str]:
        return {item.get("id") for item in [*self.iterations, *self.features]}

    def item(self, kind: str, item_id: str) -> dict | None:
        """A feature or an iteration by id; kind is "feature" or "iteration"."""
        return self.feature(item_id) if kind == "feature" else self.iteration(item_id)

    def text(self) -> str:
        return format_json(self.data) + "\n"


def next_record_number(numbers: Iterator[int] | list[int]) -> int:
    """One past the highest number in use outside the fixture range; a number that would land in the range jumps past it."""
    following = max((number for number in numbers if number not in FIXTURE_NUMBERS), default=0) + 1
    return FIXTURE_NUMBERS.stop if following in FIXTURE_NUMBERS else following


# ---------------------------------------------------------------- files and locks

_held_locks: set[Path] = set()


@contextmanager
def ledger_lock(folder: Path) -> Iterator[None]:
    """Serialise writers on one folder; re-entrant inside one process so a record write may commit under the same lock."""
    folder.mkdir(parents=True, exist_ok=True)
    lock_path = folder.resolve() / LOCK_FILE_NAME
    if lock_path in _held_locks:
        yield
        return
    with open(lock_path, "w") as lock_handle:
        fcntl.flock(lock_handle, fcntl.LOCK_EX)
        _held_locks.add(lock_path)
        try:
            yield
        finally:
            _held_locks.discard(lock_path)
            fcntl.flock(lock_handle, fcntl.LOCK_UN)


def read_exact_text(path: Path) -> str:
    """The file's text with its line ends as they are; `read_text` would turn every CR and CRLF into LF, and a rewrite would then change bytes it was only meant to keep."""
    with path.open(newline="") as handle:
        return handle.read()


def universal_newlines(text: str) -> str:
    """`text` as `read_text` returns it: every CRLF and lone CR is an LF."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def replace_file_text(path: Path, text: str) -> None:
    """Replace a file in one step, so a reader never sees half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(f".{path.name}.tmp")
    try:
        temporary_path.write_text(text)
        os.replace(temporary_path, path)
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise


@dataclass
class FileChange:
    """One file a record write creates, replaces or removes (text None)."""

    path: Path
    text: str | None
    new_record: bool = False


def apply_changes(changes: list[FileChange]) -> None:
    """All or nothing: every new path is checked first; on a failure, created files go and replaced files come back."""
    taken = [change.path for change in changes if change.new_record and change.path.exists()]
    if taken:
        raise refuse(f"{taken[0]} already exists; nothing was written")
    created: list[Path] = []
    replaced: dict[Path, str] = {}
    try:
        for change in changes:
            if change.path.exists() and change.path not in replaced:
                replaced[change.path] = read_exact_text(change.path)
            elif not change.path.exists():
                created.append(change.path)
            if change.text is None:
                change.path.unlink(missing_ok=True)
            elif change.new_record:
                change.path.parent.mkdir(parents=True, exist_ok=True)
                with open(change.path, "x") as record_handle:
                    record_handle.write(change.text)
            else:
                replace_file_text(change.path, change.text)
    except BaseException as failure:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        for path, text in replaced.items():
            replace_file_text(path, text)
        if isinstance(failure, Exception):
            raise refuse(f"{failure}; the write was rolled back and nothing was changed") from None
        raise


# ---------------------------------------------------------------- git (kept from v0)


class GitFailure(Exception):
    """A git step failed; the message is the reason shown to the person, and output is everything git and its hooks printed."""

    def __init__(self, message: str, output: str = "") -> None:
        super().__init__(message)
        self.output = output


class CommitRefused(GitFailure):
    """git refused the commit itself (a pre-commit hook, a missing identity); the record is on disk and untracked."""

    def __init__(self, message: str, *, hook_rejected: bool, hook_rule_ids: list[str], output: str = "") -> None:
        super().__init__(message, output)
        self.hook_rejected = hook_rejected
        self.hook_rule_ids = hook_rule_ids


class GitTimeout(GitFailure):
    pass


class CommitOutOfTime(GitTimeout):
    """A commit that could end after the caller's deadline is never started: the caller would answer, and the commit land after it."""


class GitNotFound(Exception):
    """git itself could not be run."""


def git_timeout_seconds() -> float:
    try:
        return float(os.environ.get(GIT_TIMEOUT_ENV) or GIT_TIMEOUT_SECONDS)
    except ValueError:
        return GIT_TIMEOUT_SECONDS


COMMIT_DEADLINE: ContextVar[int | None] = ContextVar("commit_deadline", default=None)


@contextmanager
def commit_deadline(deadline: int) -> Iterator[None]:
    """While set, `commit_files` starts no `git commit` that git's own timeout and a margin would carry past this unix second."""
    token = COMMIT_DEADLINE.set(deadline)
    try:
        yield
    finally:
        COMMIT_DEADLINE.reset(token)


def refuse_commit_past_deadline() -> None:
    """Refuses a commit that git's own timeout and the margin could carry past the signed deadline, so a turn the pane has given up on is never written."""
    deadline = COMMIT_DEADLINE.get()
    if deadline is not None and time.time() + git_timeout_seconds() + COMMIT_DEADLINE_MARGIN_SECONDS > deadline:
        raise CommitOutOfTime(COMMIT_OUT_OF_TIME)


def stop_process_group(process: subprocess.Popen[str]) -> None:
    """SIGTERM lets git remove its index.lock; hooks it started go down with the group."""
    with suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGTERM)
    try:
        process.communicate(timeout=TERMINATE_GRACE_SECONDS)
    except subprocess.TimeoutExpired:
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        process.communicate()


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
    timeout_seconds = git_timeout_seconds()
    try:
        process = subprocess.Popen(["git", "-C", str(repo_dir), *arguments], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True, env=environment)
    except FileNotFoundError:
        raise GitNotFound("git is not installed or not on PATH") from None
    try:
        stdout, stderr = process.communicate(stdin_text, timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        stop_process_group(process)
        raise GitTimeout(f"git {arguments[0]} timed out after {timeout_seconds:g}s") from None
    if process.returncode != 0:
        output_lines = TERMINAL_COLOUR_CODE.sub("", stderr.strip() or stdout.strip()).splitlines()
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


def existing_paths_text(written_paths: list[Path]) -> str:
    return ", ".join(str(path.resolve()) for path in written_paths if path.exists())


def commit_files(written_paths: list[Path], message: str) -> None:
    anchor = next((path for path in written_paths if path.exists()), written_paths[0])
    repo_root = memory_repo_root(anchor.parent)
    branch = current_branch(repo_root)
    if branch != MEMORY_BRANCH:
        raise GitFailure(f"{repo_root.name} is on {branch or 'a detached HEAD'}, not {MEMORY_BRANCH}")
    relative_paths = [str(path.resolve().relative_to(repo_root)) for path in written_paths]
    with ledger_lock(repo_root):
        relative_paths = stageable_paths(repo_root, relative_paths)
        if not relative_paths:
            return
        run_git(repo_root, "add", "--", *relative_paths)
        if not run_git(repo_root, "diff", "--cached", "--name-only", "--", *relative_paths).strip():
            return
        try:
            author_environment = agent_author_environment(repo_root)  # its git config calls take time, so they run before the deadline check
            refuse_commit_past_deadline()
            run_git(repo_root, "commit", "--quiet", "--file=-", "--", *relative_paths, stdin_text=message, environment=author_environment)
        except GitFailure as failure:
            if isinstance(failure, GitTimeout):
                unstage(repo_root, relative_paths)
                raise
            hook_rejected = pre_commit_hook_rejects(repo_root)
            unstage(repo_root, relative_paths)
            rule_ids = list(dict.fromkeys(HOOK_RULE_ID.findall(failure.output))) if hook_rejected else []
            if hook_rejected:
                reason = f"{failure}; the commit hook rejected it; the record may contain a secret: {existing_paths_text(written_paths)}"
            else:
                reason = str(failure)
            raise CommitRefused(reason, hook_rejected=hook_rejected, hook_rule_ids=rule_ids, output=failure.output) from None


def commit_refused_message(record_label: str, written_paths: list[Path], failure: CommitRefused) -> str:
    refused_by = "the pre-commit hook refused the commit" if failure.hook_rejected else "git refused the commit"
    rule_note = f" (hook rule id: {', '.join(failure.hook_rule_ids)})" if failure.hook_rule_ids else ""
    record_files = existing_paths_text(written_paths)
    next_step = "remove the flagged text from the file and commit it" if failure.hook_rejected else "fix the cause and commit the file"
    return (
        f"harness: error: record {record_label} is written at {record_files} but NOT committed: {refused_by}{rule_note}: {failure}. "
        f"Do not rerun this command (that makes a second record); {next_step}, or ask the lead."
    )


def commit_record(written_paths: list[Path], record_label: str, build_message: Callable[[], str]) -> str | None:
    """Commit what a write command wrote; nothing that goes wrong here may lose the record.

    A refused commit returns its message, so the command can exit non-zero; any other failure only warns.
    """
    try:
        commit_files(written_paths, build_message())
    except CommitRefused as failure:
        return commit_refused_message(record_label, written_paths, failure)
    except Exception as failure:
        print(f"harness: warning: record {record_label} written but not committed: {failure}", file=sys.stderr)
    return None


def compose_commit_message(owner: str, record_label: str, summary: str, reason: str, trailers: list[str | None]) -> str:
    subject = f"{owner}: {record_label} — {one_line(summary)}"
    if len(subject) > SUBJECT_MAX_LENGTH:
        subject = subject[: SUBJECT_MAX_LENGTH - len(SUBJECT_ELLIPSIS)].rstrip() + SUBJECT_ELLIPSIS
    trailer_block = "\n".join(one_line(trailer) for trailer in trailers if trailer)
    return f"{subject}\n\n{reason.strip()}\n\n{trailer_block}\n"


def job_trailer() -> str:
    return f"Job: {os.environ.get('HARNESS_JOB') or UNSPECIFIED_JOB}"


def git_config_value(repo_root: Path, key: str) -> str | None:
    try:
        return run_git(repo_root, "config", "--get", key).strip() or None
    except GitTimeout:
        raise
    except GitFailure:
        return None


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


# ---------------------------------------------------------------- the memory repo


@dataclass
class LegacyHome:
    """Where an old task's records live since the v1.0 migration."""

    module: str
    iteration: str | None


class Memory:
    """The project memory in the STANDARD v1.0 layout."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.commit_refusals: list[str] = []

    @classmethod
    def current(cls) -> Memory:
        override = next((os.environ[name] for name in MEMORY_ENV_NAMES if os.environ.get(name)), None)
        return cls(Path(override or WORKSPACE_ROOT / MEMORY_FOLDER_NAME))

    @property
    def decisions_dir(self) -> Path:
        return self.root / "decisions"

    @property
    def inbox_dir(self) -> Path:
        return self.root / "inbox" / "helm"

    @property
    def processing_dir(self) -> Path:
        return self.inbox_dir / "processing"

    @property
    def question_dirs(self) -> list[Path]:
        return [self.inbox_dir, self.processing_dir, self.inbox_dir / "archive"]

    @property
    def archive_dir(self) -> Path:
        return self.inbox_dir / "archive"

    @property
    def escalations_dir(self) -> Path:
        return self.root / "escalations"

    @property
    def digest_dir(self) -> Path:
        return self.root / DIGEST_DIR_NAME

    def outbox_dir(self, team: str) -> Path:
        return self.root / "outbox" / team

    def module_dir(self, module: str) -> Path:
        return self.root / "modules" / module

    def relative(self, path: Path) -> str:
        return str(path.relative_to(self.root))

    def lock(self) -> AbstractContextManager[None]:
        return ledger_lock(self.root)

    def modules(self) -> list[str]:
        modules_root = self.root / "modules"
        if not modules_root.is_dir():
            return []
        return sorted(path.name for path in modules_root.iterdir() if (path / "roadmap.json").exists() or (path / "dossier.md").exists())

    def roadmap(self, module: str) -> Roadmap:
        path = self.module_dir(module) / "roadmap.json"
        if not path.exists():
            raise refuse(f"module {module} has no roadmap.json")
        try:
            data = json.loads(path.read_text())
        except ValueError as failure:
            raise refuse(f"{self.relative(path)} is not valid JSON ({failure}); fix it by hand first") from None
        if not isinstance(data, dict):
            raise refuse(f"{self.relative(path)} is not a JSON object; fix it by hand first")
        return Roadmap(path, data)

    def records_in(self, folder: Path, prefix: str = "") -> list[RecordFile]:
        if not folder.is_dir():
            return []
        paths = [path for path in folder.glob(f"{prefix}*.md") if path.name != "INDEX.md"]
        return [self.record(path) for path in sorted(paths, key=lambda path: (path.name.rsplit("-", 1)[0], record_number(path.stem)))]

    def record(self, path: Path) -> RecordFile:
        """One unreadable record file names itself in a refusal, instead of ending every listing command in a traceback."""
        try:
            return read_record(path)
        except ValueError as failure:
            raise refuse(f"{self.relative(path)} cannot be read ({failure}); fix it by hand first") from None

    def next_id(self, prefix: str, folders: list[Path], width: int = RECORD_NUMBER_WIDTH) -> str:
        pattern = re.compile(rf"{re.escape(prefix)}-([0-9]+)\.md")
        numbers = [int(match.group(1)) for folder in folders if folder.is_dir() for path in folder.iterdir() if (match := pattern.fullmatch(path.name))]
        return f"{prefix}-{next_record_number(numbers):0{width}d}"

    def decision(self, decision_id: str) -> RecordFile | None:
        path = self.decisions_dir / f"{decision_id}.md"
        return read_record(path) if DECISION_ID_PATTERN.fullmatch(decision_id) and path.exists() else None

    def require_decision(self, decision_id: str) -> RecordFile:
        decision = self.decision(decision_id)
        if decision is None:
            raise refuse(f"unknown decision {decision_id}")
        return decision

    def decisions(self) -> list[RecordFile]:
        return sorted(self.records_in(self.decisions_dir, "D-"), key=lambda record: decision_sort_key(record.record_id))

    def question(self, question_id: str) -> RecordFile | None:
        for folder in self.question_dirs:
            path = folder / f"{question_id}.md"
            if path.exists():
                return read_record(path)
        return None

    def escalation(self, escalation_id: str) -> RecordFile | None:
        path = self.escalations_dir / f"{escalation_id}.md"
        return read_record(path) if ESCALATION_ID_PATTERN.fullmatch(escalation_id) and path.exists() else None

    def require_question(self, question_id: str) -> RecordFile:
        question = self.question(question_id)
        if question is None:
            raise refuse(f"unknown question {question_id}")
        return question

    def questions(self) -> list[RecordFile]:
        return [record for folder in self.question_dirs for record in self.records_in(folder, "Q-")]

    def module_records(self, module: str, kind: str) -> list[RecordFile]:
        return self.records_in(self.module_dir(module) / kind)

    def domain_files(self, module: str) -> list[Path]:
        domain = self.module_dir(module) / "domain"
        return sorted(path for path in domain.glob("*.md") if path.name != "INDEX.md") if domain.is_dir() else []

    def legacy_home(self, old_name: str) -> LegacyHome | None:
        for module in self.modules():
            with suppress(SystemExit):
                roadmap = self.roadmap(module)
                for iteration in roadmap.iterations:
                    if old_name in (iteration.get("legacy_ids") or []):
                        return LegacyHome(module, iteration.get("id"))
                for item in [*roadmap.iterations, *roadmap.features]:
                    if any(str(legacy).startswith(f"{old_name}/") for legacy in item.get("legacy_ids") or []):
                        return LegacyHome(module, item.get("iteration") or item.get("id"))
        return None

    def legacy_feature(self, module: str, legacy_id: str) -> str | None:
        with suppress(SystemExit):
            for feature in self.roadmap(module).features:
                if legacy_id in (feature.get("legacy_ids") or []):
                    return feature.get("id")
        return None

    def require_module(self, name: str) -> str:
        """A known module, or a refusal that lists the modules there are."""
        if name in self.modules():
            return name
        known = ", ".join(self.modules()) or "none"
        raise refuse(f"unknown module '{name}' (no modules/{name}/ in {self.root}); modules: {known}")


def decision_sort_key(decision_id: str) -> tuple[int, int]:
    match = DECISION_ID_PATTERN.fullmatch(decision_id)
    if not match:
        return (len(DECISION_PREFIX_ORDER), 0)
    return (DECISION_PREFIX_ORDER.index(match.group(1)), int(match.group(2)))


def uncommitted_states(memory: Memory, paths: list[Path]) -> dict[Path, str]:
    """The two-letter git status of each path that holds uncommitted changes, tracked or untracked; empty when git cannot tell."""
    try:
        repo_root = memory_repo_root(memory.root)
        by_relative = {str(path.resolve().relative_to(repo_root)): path for path in paths}
        entries = run_git(repo_root, "status", "--porcelain", "-z", "--untracked-files=all", "--", *by_relative).split("\0")
    except (GitFailure, GitNotFound, ValueError):
        return {}
    return {by_relative[entry[PORCELAIN_STATUS_WIDTH:]]: entry[:PORCELAIN_STATUS_WIDTH - 1] for entry in entries if entry[PORCELAIN_STATUS_WIDTH:] in by_relative}


# ---------------------------------------------------------------- harness pane-log


@dataclass(frozen=True)
class PaneCommit:
    """A commit `git log` selected, and whether its trailer block names the control plane's channel `control-pane`; a real pane write
    names it and also has a valid tag and a CLI subject."""

    sha: str
    committed_at: str
    subject: str
    rec_tag: str
    records: list[str]
    names_pane_channel: bool
    status_move: str  # the `Status` trailer, `<from> → <to>`, of a commit that moved a feature's status; empty for any other

    @property
    def is_pane_write(self) -> bool:
        return self.names_pane_channel and is_pane_commit(self.subject, self.rec_tag)


def is_pane_commit(subject: str, rec_tag: str) -> bool:
    """A CLI subject and a valid tag. `rec:none`, the tag of a record with no tagged section, is valid for a conversation turn and
    for a status write (which binds no text): an answer or a verdict refuses it, so any other subject that carries it is still
    flagged, and a status write carries no other tag."""
    label = PANE_COMMIT_LABEL.match(subject)
    if label is None:
        return False
    tag = rec_tag.strip()
    if label.group(2) == STATUS_ACTION:
        return tag == REC_TAG_NONE
    return bool(REC_TAG_PATTERN.fullmatch(tag)) or (tag == REC_TAG_NONE and label.group(2) == CONVERSATION_KIND)


def pane_log(memory: Memory, since: str) -> list[PaneCommit]:
    """Commits after `since` whose trailer block (git's own parsing, so not a line in the why) names the control plane's channel `control-pane`."""
    repo_root = memory_repo_root(memory.root)
    try:
        run_git(repo_root, "rev-parse", "--verify", "--quiet", f"{since}^{{commit}}")
    except GitFailure:
        raise refuse(f"unknown revision {since!r} in the memory repo") from None
    return pane_commits(repo_root, f"{since}..HEAD")


def pane_commits(repo_root: Path, *log_arguments: str, every_channel: bool = False) -> list[PaneCommit]:
    """The commits `git log` selects with these arguments, oldest first, whose trailer block names the control plane's channel `control-pane`;
    with `every_channel`, every commit it selects, each saying whether it names that channel."""
    trailer_fields = TRAILER_FIELD_SEPARATOR.join(f"%(trailers:key={key},valueonly,separator=%x2C)" for key in (CHANNEL_TRAILER_KEY, REC_TAG_TRAILER_KEY, RECORD_TRAILER_KEY, STATUS_TRAILER_KEY))
    log_format = TRAILER_FIELD_SEPARATOR.join(("%H", "%cI", "%s", trailer_fields)) + LOG_RECORD_SEPARATOR
    output = run_git(repo_root, "log", "--reverse", f"--format={log_format}", *log_arguments)
    commits = []
    for entry in output.split(LOG_RECORD_SEPARATOR):
        cells = entry.strip("\n").split(TRAILER_FIELD_SEPARATOR)
        if len(cells) != len(PANE_LOG_FIELDS):
            continue
        sha, committed_at, subject, channel, tag, records, status_move = cells
        names_pane_channel = PANE_CHANNEL in comma_list(channel)
        if every_channel or names_pane_channel:
            commits.append(PaneCommit(sha, committed_at, subject, tag.strip(), comma_list(records), names_pane_channel, status_move.strip()))
    return commits


def pane_commit_json(commit: PaneCommit) -> dict:
    return {"sha": commit.sha, "committed_at": commit.committed_at, "subject": commit.subject, "rec_tag": commit.rec_tag, "records": commit.records}


def render_pane_log(since: str, commits: list[PaneCommit], as_json: bool) -> str:
    """Real pane writes, then `flagged`: commits that claim the channel without a valid tag or a CLI subject."""
    written = [commit for commit in commits if commit.is_pane_write]
    flagged = [commit for commit in commits if not commit.is_pane_write]
    if as_json:
        return json.dumps({"since": since, "commits": [pane_commit_json(commit) for commit in written], "flagged": [pane_commit_json(commit) for commit in flagged]}, ensure_ascii=False)
    lines = [f"{commit.sha[:SHORT_SHA_LENGTH]} {commit.committed_at} {commit.rec_tag} {commit.subject}" for commit in written]
    return "\n".join([*lines, *(f"FLAGGED {commit.sha[:SHORT_SHA_LENGTH]} {commit.committed_at} {commit.subject}" for commit in flagged)])
