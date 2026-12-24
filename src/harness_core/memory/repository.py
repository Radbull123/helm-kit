"""The memory folder: how its files are found, read, locked, replaced and committed. A write that skips this file skips the lock and
the commit. `Roadmap` waits here until the roadmap has its own package."""

from __future__ import annotations

import fcntl
import json
import os
import re
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager, suppress
from contextvars import ContextVar
from functools import cached_property
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, InstanceOf

from harness_core.memory.frontmatter import parse_frontmatter
from harness_core.memory.git import (
    PORCELAIN_STATUS_WIDTH,
    agent_author_environment,
    current_branch,
    git_timeout_seconds,
    memory_repo_root,
    pane_commits,
    pre_commit_hook_rejects,
    run_git,
    stageable_paths,
    unstage,
)
from harness_core.memory.models import (
    CommitOutOfTime,
    CommitRefused,
    FileChange,
    GitFailure,
    GitNotFound,
    GitTimeout,
    PaneCommit,
    RecordFile,
)
from harness_core.project import MEMORY_ENV_NAMES, MEMORY_FOLDER_NAME, WORKSPACE_ROOT
from harness_core.text import as_list, refuse

STANDARD_FILE_NAME = "STANDARD.md"
UNKNOWN_STANDARD_LABEL = f"STANDARD version unknown: no schema_version MAJOR.MINOR could be read from {MEMORY_FOLDER_NAME}/{STANDARD_FILE_NAME}"
# The STANDARD version whose migration retired the old forms; the version a memory follows now is Memory.standard_label's.
MIGRATION_STANDARD_VERSION = "1.0"
LOCK_FILE_NAME = ".lock"
ROADMAP_FILE_NAME = "roadmap.json"
# Taken off the plan by the owner's decision: on no board, counted toward no iteration.
RETIRED_STATUS = "retired"
FEATURE_STATUSES = ("pending", "in_progress", "blocked", "done", RETIRED_STATUS)
OPEN_FEATURE_STATUSES = ("pending", "in_progress", "blocked")
# People's decisions first, then the agent desks (STANDARD §6.1 INDEX order).
DECISION_PREFIX_ORDER = ("D-T", "D-P", "D-CTO", "D-CEO")
RECORD_NUMBER_WIDTH = 4
DECISION_ID_PATTERN = re.compile(r"(D-(?:T|P|CTO|CEO))-([0-9]+)")
ESCALATION_ID_PATTERN = re.compile(r"E-[0-9]{4,}")
QUESTION_ID_PATTERN = re.compile(r"Q-([a-z0-9][a-z0-9-]*)-([0-9]+)")
# Fixture records own these numbers for every id kind: the CLI never assigns one, and doctor flags any it finds.
FIXTURE_NUMBERS = range(9000, 10000)
PROPOSED_FIELD = "proposed_acceptance"
INLINE_LIST_MAX_WIDTH = 100
MEMORY_BRANCH = "main"
HOOK_RULE_ID = re.compile(r"RuleID:\s+(\S+)")
COMMIT_DEADLINE_MARGIN_SECONDS = 5


def parse_record_text(path: Path, text: str) -> RecordFile:
    if not text.startswith("---\n"):
        raise ValueError(f"{path.name} has no frontmatter")
    header, separator, body = text[len("---\n"):].partition("\n---\n")
    if not separator:
        header, separator, body = text[len("---\n"):].partition("---\n")
    if not separator:
        raise ValueError(f"{path.name} has no closing frontmatter line")
    return RecordFile(path=path, fields=parse_frontmatter(header), body=body)


def read_record(path: Path) -> RecordFile:
    return parse_record_text(path, path.read_text())


def record_number(record_id: str) -> int:
    match = re.search(r"([0-9]+)$", record_id)
    return int(match.group(1)) if match else 0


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
            if disk_text(path) != text:  # a file whose own write failed still holds its text, and its folder may take no write
                replace_file_text(path, text)
        if isinstance(failure, Exception):
            raise refuse(f"{failure}; the write was rolled back and nothing was changed") from None
        raise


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
        raise CommitOutOfTime("the write ran out of time before its commit; nothing was written; send the turn again")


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
    return [match.group(1) for item in acceptance or [] if (match := re.match(r"([^\s:]+):", item))]


def proposed_items(feature: dict, question_id: str | None = None) -> list[str]:
    """The items that wait on a feature: all of them, or those one question proposes."""
    return [entry["item"] for entry in feature.get(PROPOSED_FIELD) or [] if question_id in (None, entry["question"])]


class Roadmap(BaseModel):
    """A module's roadmap.json. A write changes `data` in place, so the model keeps the very dict it is given."""

    model_config = ConfigDict(extra="forbid", strict=True)

    path: Path
    data: InstanceOf[dict]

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

    def item(self, kind: Literal["feature", "iteration"], item_id: str) -> dict | None:
        """A feature or an iteration by id."""
        return self.feature(item_id) if kind == "feature" else self.iteration(item_id)

    def checklist_ids(self) -> set[str]:
        """Every checklist id the module holds, a waiting item's too: an id is unique in the module (STANDARD §4)."""
        return {item_id for holder in [*self.iterations, *self.features] for item_id in acceptance_ids([*as_list(holder.get("acceptance")), *proposed_items(holder)])}

    def text(self) -> str:
        return format_json(self.data) + "\n"


def next_record_number(numbers: Iterator[int] | list[int]) -> int:
    """One past the highest number in use outside the fixture range; a number that would land in the range jumps past it."""
    following = max((number for number in numbers if number not in FIXTURE_NUMBERS), default=0) + 1
    return FIXTURE_NUMBERS.stop if following in FIXTURE_NUMBERS else following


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
        return self.root / "digest"

    def outbox_dir(self, team: str) -> Path:
        return self.root / "outbox" / team

    def module_dir(self, module: str) -> Path:
        return self.root / "modules" / module

    def relative(self, path: Path) -> str:
        return str(path.relative_to(self.root))

    def standard_label(self) -> str:
        """The version this memory's own STANDARD.md names; a view says it is unknown rather than fail or guess."""
        try:
            version = read_record(self.root / STANDARD_FILE_NAME).fields.get("schema_version")
        except (OSError, ValueError):
            return UNKNOWN_STANDARD_LABEL
        is_version = isinstance(version, str) and re.fullmatch(r"[0-9]+\.[0-9]+", version)
        return f"STANDARD v{version}" if is_version else UNKNOWN_STANDARD_LABEL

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
        return Roadmap(path=path, data=data)

    def records_in(self, folder: Path, prefix: str = "") -> list[RecordFile]:
        if not folder.is_dir():
            return []
        paths = [path for path in folder.glob(f"{prefix}*.md") if path.name != "INDEX.md"]
        return [self.record(path) for path in sorted(paths, key=lambda path: (path.name.rsplit("-", 1)[0], record_number(path.stem)))]

    def record(self, path: Path) -> RecordFile:
        """One unreadable record file names itself in a refusal, instead of ending every listing command in a traceback."""
        try:
            return read_record(path)
        except (ValueError, OSError) as failure:
            raise refuse(f"{self.relative(path)} cannot be read ({failure}); fix it by hand first") from None

    def record_now(self, listed_path: Path) -> RecordFile | None:
        """A listed record as it stands now, or None when it is gone. Only a question moves, from one of its folders to another."""
        folders = self.question_dirs if listed_path.parent in self.question_dirs else []
        for path in [listed_path, *(folder / listed_path.name for folder in folders)]:
            try:
                return read_record(path)
            except FileNotFoundError:
                if path.is_symlink():  # a link that leads nowhere is not gone
                    raise
        return None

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
                return self.record(path)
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

    def legacy_home(self, old_name: str) -> str | None:
        """The module an old task's records live in since the v1.0 migration."""
        for module in self.modules():
            with suppress(SystemExit):
                roadmap = self.roadmap(module)
                for iteration in roadmap.iterations:
                    if old_name in (iteration.get("legacy_ids") or []):
                        return module
                for item in [*roadmap.iterations, *roadmap.features]:
                    if any(str(legacy).startswith(f"{old_name}/") for legacy in item.get("legacy_ids") or []):
                        return module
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


def disk_text(path: Path) -> str | None:
    """The file as it is on disk right now, every byte of it, or None when there is none."""
    return read_exact_text(path) if path.exists() else None
