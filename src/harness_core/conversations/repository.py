"""The files of `conversations/<record id>/`: reading a page of a record's history, planning a new line of it, and what git holds of its chats."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from functools import partial
from pathlib import Path

from harness_core.conversations.models import (
    CHAT_KIND,
    OWNER_AUTHOR,
    STATUS_KIND,
    ConversationState,
    Entry,
    PlannedLine,
    ShownAuthor,
    ShownEntry,
    ThreadPage,
    Turn,
)
from harness_core.conversations.past import PastReader
from harness_core.conversations.rules import (
    CONVERSATIONS_FOLDER,
    GIT_CANNOT_READ_THREADS,
    MODULE_RECORD_FOLDERS,
    MODULE_RECORD_ID,
    NO_RECORD,
    PAGE_SIZE,
    TURN_MARKER,
    UNREADABLE_RECORD,
    conversation_lines,
    entries_of,
    new_entry,
    page_count,
    record_modules,
    writing_author,
)
from harness_core.conversations.standing import StandingReader
from harness_core.conversations.turn import turn_after
from harness_core.memory.commit_message import STATUS_MOVE
from harness_core.memory.git import blobs_of, memory_repo_root, run_git, run_git_bytes, uncommitted_paths
from harness_core.memory.models import FileChange, GitFailure, GitNotFound, GitTimeout, RecordFile
from harness_core.memory.repository import (
    DECISION_ID_PATTERN,
    ESCALATION_ID_PATTERN,
    QUESTION_ID_PATTERN,
    ROADMAP_FILE_NAME,
    Memory,
    disk_text,
    parse_record_text,
)
from harness_core.project import OWNER_NAME
from harness_core.text import refuse

# What `conversations/<record id>/` holds of one record: the owner's chats, one file each, and `thread.jsonl`, its comments, the sessions' lines and its status changes.
# It says which records may have a history, builds the change that adds an entry, reads a page of all of it and whose turn a record is; who commits is the caller's.

CONVERSATION_FILE_NAME = re.compile(r"(([0-9]{4})([0-9]{2})([0-9]{2})T([0-9]{2})([0-9]{2})([0-9]{2})Z)\.md")  # a chat, named by the second it started in
CHAT_ID_FORM = r"chat:\1"
CHAT_START_FORM = r"\2-\3-\4T\5:\6:\7Z"
THREAD_FILE_NAME = "thread.jsonl"
UNREADABLE_HISTORY_ROADMAP = "{path} cannot be read ({problem}); make it readable by the user the harness runs as"
NO_PAGE = "{record_id}'s history has {pages} page(s); --page {number} is not one of them"
NO_ENTRY = "no entry {before} in {record_id}'s history; read it again from its newest page"
GIT_CANNOT_READ = "git could not read {record_id}'s history: {failure}; try again once git answers"
UNREADABLE_THREAD = "{path} cannot be read ({problem}); make it readable, or restore the file from git history"


def conversation_folder(memory: Memory, record_id: str) -> Path:
    """Where a record's conversation files are on disk."""
    return memory.root / CONVERSATIONS_FOLDER / record_id


def conversation_folder_in_repo(memory: Memory, repo_root: Path, record_id: str) -> Path:
    """The same folder as git names it, relative to the repo root: what `HEAD` and `git status` are asked about."""
    return conversation_folder(memory, record_id).resolve().relative_to(repo_root)


def thread_file(memory: Memory, record_id: str) -> Path:
    return conversation_folder(memory, record_id) / THREAD_FILE_NAME


def record_files_in_head(memory: Memory, repo_root: Path, record_id: str) -> list[Path]:
    listed = run_git(repo_root, "ls-tree", "-z", "--name-only", "HEAD", f"{conversation_folder_in_repo(memory, repo_root, record_id)}/").split("\0")
    return sorted(conversation_folder(memory, record_id) / Path(name).name for name in listed if name)


def conversation_files_in_head(memory: Memory, repo_root: Path, record_id: str) -> list[Path]:
    """The record's chats as `HEAD` holds them, oldest first (their names are UTC stamps); the thread file beside them is none."""
    return [file for file in record_files_in_head(memory, repo_root, record_id) if CONVERSATION_FILE_NAME.fullmatch(file.name)]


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


@contextmanager
def read_failures_refused(memory: Memory, record_id: str) -> Iterator[None]:
    """Every way a read of the history fails, on disk or in `HEAD`, told as a refusal and never as a traceback."""
    try:
        yield
    except (GitFailure, GitNotFound) as failure:
        raise refuse(GIT_CANNOT_READ.format(record_id=record_id, failure=failure)) from None
    except (OSError, UnicodeDecodeError) as failure:
        problem = f"not UTF-8 text, {failure.reason}" if isinstance(failure, UnicodeDecodeError) else failure.strerror or failure
        raise refuse(UNREADABLE_THREAD.format(path=memory.relative(thread_file(memory, record_id)), problem=problem)) from None


def require_record(memory: Memory, record_id: str) -> list[str]:
    """The modules of a record that may have a history, or a refusal. Its id is matched before any path is made of it."""
    if match := MODULE_RECORD_ID.fullmatch(record_id):
        prefix, module = match.groups()
        if (memory.module_dir(module) / MODULE_RECORD_FOLDERS[prefix] / f"{record_id}.md").is_file():
            return [module]
    for id_pattern, find in ((QUESTION_ID_PATTERN, memory.question), (ESCALATION_ID_PATTERN, memory.escalation), (DECISION_ID_PATTERN, memory.decision)):
        if id_pattern.fullmatch(record_id):
            try:
                record = find(record_id)
            except (OSError, ValueError) as failure:
                raise refuse(UNREADABLE_RECORD.format(record_id=record_id, failure=failure)) from None
            if record is not None:
                return record_modules(record)
    for module in memory.modules():
        roadmap_file = memory.module_dir(module) / ROADMAP_FILE_NAME
        try:
            if roadmap_file.exists() and memory.roadmap(module).feature(record_id) is not None:
                return [module]
        except OSError as failure:
            raise refuse(UNREADABLE_HISTORY_ROADMAP.format(path=memory.relative(roadmap_file), problem=failure.strerror or failure)) from None
        except (AttributeError, TypeError):  # valid JSON may still hold anything
            raise refuse(UNREADABLE_RECORD.format(record_id=memory.relative(roadmap_file), failure="its features are not a list of objects")) from None
    raise refuse(NO_RECORD.format(record_id=record_id))


def with_entry(memory: Memory, record_id: str, entry: Entry) -> PlannedLine:
    """The thread as `HEAD` holds it plus one line: a line only the disk holds never reached its commit, and is dropped. The caller
    holds the memory lock, so no other CLI write lands between this read and its own. The disk is read first, so a writer that does
    not share the lock and lands between the two reads trips the guarded write, and its line is not written over."""
    path = thread_file(memory, record_id)
    with read_failures_refused(memory, record_id):
        on_disk = disk_text(path)
        repo_root = memory_repo_root(memory.root)
        committed = text_in_head(repo_root, path) if path in record_files_in_head(memory, repo_root, record_id) else ""
    return PlannedLine(FileChange(path=path, text=f"{committed}{json.dumps(entry.model_dump(), ensure_ascii=False)}\n"), on_disk)


def status_history(memory: Memory, record_id: str, from_status: str, to_status: str | None) -> list[PlannedLine]:
    """The line a status move adds to the record's history, none when it does not move; it goes into the commit that moves the
    status, so a move whose line cannot be written is refused with it. A feature's every move has one; so do a decision the owner
    confirms and a question that opens again, whose own fields do not say when."""
    if to_status is None or to_status == from_status:
        return []
    move = STATUS_MOVE.format(from_status=from_status, to_status=to_status)
    return [with_entry(memory, record_id, new_entry(STATUS_KIND, move, writing_author()))]


def entry_is_in_head(memory: Memory, record_id: str, entry_id: str) -> bool:
    """Only `HEAD` counts: an entry on disk and not committed was never written."""
    with read_failures_refused(memory, record_id):
        return any(entry.id == entry_id for entry in history(memory, memory_repo_root(memory.root), record_id))


def conversation_state(memory: Memory, repo_root: Path, record: RecordFile, record_text: str, files_in_head: list[Path]) -> ConversationState:
    """The one reading of a record's conversations against `HEAD`, so converse, converse-clear and doctor agree on what is a leftover."""
    record_id = record.record_id
    held = {memory.relative(file) for file in files_in_head}
    committed = conversation_lines(committed_text(repo_root, record.path) or "", record_id)
    own_lines = {path: line for path, line in conversation_lines(record_text, record_id).items() if line not in committed.values() and path not in held}
    residuals = sorted(path for path in committed if path not in held)
    folder = conversation_folder(memory, record_id)
    in_repo = conversation_folder_in_repo(memory, repo_root, record_id)
    changed = (folder / Path(path).relative_to(in_repo) for path in uncommitted_paths(repo_root, str(in_repo), every_untracked_file=True))
    leftovers = [file for file in changed if memory.relative(file) not in residuals and THREAD_FILE_NAME not in file.name]
    return ConversationState(leftovers, own_lines, residuals)


def turn_is_in_head(memory: Memory, repo_root: Path, record_id: str, turn_id: str) -> bool:
    """Only `HEAD` counts: a turn on disk and not committed is a leftover, never a turn written. `git grep -q` exits 1 and prints
    nothing for no match; anything it prints is an error."""
    folder = conversation_folder_in_repo(memory, repo_root, record_id)
    try:
        run_git(repo_root, "grep", "-F", "-q", "-e", TURN_MARKER.format(turn_id=turn_id), "HEAD", "--", f"{folder}/")
    except GitTimeout:
        raise
    except GitFailure as failure:
        if failure.output:
            raise
        return False
    return True


def history(memory: Memory, repo_root: Path, record_id: str) -> list[ShownEntry]:
    """Every entry `HEAD` holds, oldest first. A chat is one entry with no text yet: its title is read only for a page that shows it."""
    files = record_files_in_head(memory, repo_root, record_id)
    thread = thread_file(memory, record_id)
    chats = [
        ShownEntry(id=stamp.expand(CHAT_ID_FORM), at=stamp.expand(CHAT_START_FORM), author=ShownAuthor(kind=OWNER_AUTHOR, label=OWNER_NAME, agent=False), entry_kind=CHAT_KIND, text="", source=memory.relative(file))
        for file in files if (stamp := CONVERSATION_FILE_NAME.fullmatch(file.name))
    ]
    thread_entries = entries_of(text_in_head(repo_root, thread), memory.relative(thread)) if thread in files else []
    return sorted([*chats, *thread_entries], key=lambda entry: entry.at)


def with_title(memory: Memory, repo_root: Path, record_id: str, chat: ShownEntry) -> ShownEntry:
    path = memory.root / chat.source
    try:
        title = parse_record_text(path, text_in_head(repo_root, path)).fields.get("title")
    except ValueError:  # a chat nobody can parse is still one entry, under its record's name
        title = None
    return chat.model_copy(update={"text": str(title or record_id)})


def whose_turns(memory: Memory, record_ids: Iterable[str]) -> dict[str, Turn]:
    """Whose turn each record is. Every id asked for is answered, one that cannot be read with a `problem`. The states come from the
    records on disk and the words from their threads in `HEAD`, with no history and in the same few git calls however many records, so a
    list costs little more than one record. When git fails, or a folder cannot be listed, the whole list is refused with `SystemExit`."""
    return turns_from(memory, record_ids)


def waiting_turns(memory: Memory) -> dict[str, Turn]:
    """The records of the whole memory whose turn is the owner's, and those with a `problem`, each with the turn `whose_turns` gives it.
    One that is left out is an agent's or nobody's, and certain. Evidence or an action without a thread in `HEAD` is not opened, so a damaged one is
    not told."""
    return {record_id: turn for record_id, turn in turns_from(memory, None).items() if turn.whose == "owner" or turn.problem}


def threads_in_head(memory: Memory, repo_root: Path) -> dict[str, str]:
    """The git object of each thread `HEAD` holds, by its record's id. Most records have none, and git walks its trees anew for every
    name it is asked, so the threads are listed once and read by object. A file name may be any bytes."""
    folder = (memory.root / CONVERSATIONS_FOLDER).resolve().relative_to(repo_root).as_posix()
    held = {}
    for entry in run_git_bytes(repo_root, "ls-tree", "-r", "-z", "HEAD", f"{folder}/").decode(errors="replace").split("\0"):
        described, _, path = entry.partition("\t")
        if (named := path.removeprefix(f"{folder}/").split("/"))[1:] == [THREAD_FILE_NAME]:
            held[named[0]] = described.split()[-1]
    return held


def entries_in(blob: bytes | None, path: str) -> list[ShownEntry]:
    if blob is None:
        raise ValueError("HEAD names it and git does not have it")
    return entries_of(blob.decode(), path)


def turns_from(memory: Memory, record_ids: Iterable[str] | None) -> dict[str, Turn]:
    """The turns of these records, or of every record when no ids are given."""
    reader = StandingReader(memory)
    try:
        repo_root = memory_repo_root(memory.root)
        held = threads_in_head(memory, repo_root)
        standings = {record_id: reader.of(record_id) for record_id in (reader.every_id(held) if record_ids is None else record_ids)}
        thread_ids = [thread_id for thread_id in dict.fromkeys(thread_id for standing in standings.values() for thread_id in standing.threads) if thread_id in held]
        blobs = blobs_of(repo_root, [held[thread_id] for thread_id in thread_ids])
    except (GitFailure, GitNotFound) as failure:
        raise refuse(GIT_CANNOT_READ_THREADS) from failure
    threads, damage = {}, {}
    for thread_id, blob in zip(thread_ids, blobs, strict=True):
        path, damage[thread_id] = memory.relative(thread_file(memory, thread_id)), []
        threads[thread_id] = reader.read(partial(entries_in, blob, path), damage[thread_id], path) or []
    turns = {}
    for record_id, standing in standings.items():
        problems = [*filter(None, [standing.turn.problem]), *(problem for thread_id in standing.threads for problem in damage.get(thread_id, []))]
        turns[record_id] = turn_after(standing.model_copy(update={"turn": standing.turn.model_copy(update={"problem": "; ".join(problems) or None})}), threads)
    return turns


def thread_page(memory: Memory, record_id: str, before: str | None = None, limit: int = PAGE_SIZE, number: int = 1) -> dict[str, object]:
    """The newest `limit` entries of a record's history, or those before the entry `before` names; `number` counts pages back from
    there. The control plane calls it in process, so the page is plain values. It refuses with `SystemExit`, as every command does."""
    module = require_record(memory, record_id)[0]
    with read_failures_refused(memory, record_id):
        repo_root = memory_repo_root(memory.root)
        lines = history(memory, repo_root, record_id)
        past = PastReader(memory, repo_root, record_id, module, thread_file(memory, record_id), lines).entries()
        entries = sorted([*past, *lines], key=lambda entry: entry.at)  # at one second the past stands first
        end = len(entries) if before is None else next((index for index, entry in enumerate(entries) if entry.id == before), None)
        if end is None:
            raise refuse(NO_ENTRY.format(before=before, record_id=record_id))
        pages = page_count(end, limit)
        if not 1 <= number <= pages:
            raise refuse(NO_PAGE.format(record_id=record_id, pages=pages, number=number))
        end -= (number - 1) * limit
        start = max(end - limit, 0)
        shown = [with_title(memory, repo_root, record_id, entry) if entry.entry_kind == CHAT_KIND else entry for entry in entries[start:end]]
    return ThreadPage(record_id=record_id, total=len(entries), entries=shown, older=shown[0].id if start else None, turn=whose_turns(memory, [record_id])[record_id]).model_dump()
