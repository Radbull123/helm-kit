"""The files of `conversations/<record id>/`: reading a page of a record's history, planning a new line of it, and what git holds of its chats."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from functools import cached_property, partial
from pathlib import Path

from harness_core.conversations.models import (
    CHAT_KIND,
    OWNER_AUTHOR,
    STATUS_KIND,
    Author,
    ConversationState,
    Entry,
    PlannedLine,
    ShownEntry,
    Standing,
    ThreadPage,
    Turn,
)
from harness_core.conversations.rules import (
    CONVERSATIONS_FOLDER,
    PAGE_SIZE,
    TURN_MARKER,
    conversation_lines,
    entries_of,
    new_entry,
    page_count,
    record_modules,
    writing_author,
)
from harness_core.conversations.turn import turn_after
from harness_core.memory.commit_message import STATUS_MOVE
from harness_core.memory.git import blobs_of, memory_repo_root, run_git, run_git_bytes, uncommitted_paths
from harness_core.memory.models import FileChange, GitFailure, GitNotFound, GitTimeout, RecordFile
from harness_core.memory.repository import (
    DECISION_ID_PATTERN,
    ESCALATION_ID_PATTERN,
    FEATURE_STATUSES,
    OPEN_FEATURE_STATUSES,
    PROPOSED_FIELD,
    QUESTION_ID_PATTERN,
    ROADMAP_FILE_NAME,
    Memory,
    disk_text,
    parse_record_text,
)
from harness_core.project import OWNER_NAME
from harness_core.records.models import (
    AUTHORIZATION_KIND,
    DECISION_STATUSES,
    ESCALATION_STATUSES,
    LEAD_ANSWER_FIELD,
    OPEN_ESCALATION_STATUS,
    OPEN_QUESTION_STATUSES,
    OWNER_ONLY_TAG,
    TASTE_TAG,
)
from harness_core.records.repository import answered_note
from harness_core.records.rules import HELM_MODULE, normalised_tags, question_team
from harness_core.text import as_list, refuse

# What `conversations/<record id>/` holds of one record: the owner's chats, one file each, and `thread.jsonl`, its comments, the sessions' lines and its status changes.
# It says which records may have a history, builds the change that adds an entry, reads a page of all of it and whose turn a record is; who commits is the caller's.

CONVERSATION_FILE_NAME = re.compile(r"(([0-9]{4})([0-9]{2})([0-9]{2})T([0-9]{2})([0-9]{2})([0-9]{2})Z)\.md")  # a chat, named by the second it started in
CHAT_ID_FORM = r"chat:\1"
CHAT_START_FORM = r"\2-\3-\4T\5:\6:\7Z"
THREAD_FILE_NAME = "thread.jsonl"
MODULE_RECORD_ID = re.compile(r"(EV|A)-([a-z0-9][a-z0-9-]*)-[0-9]+")
MODULE_RECORD_FOLDERS = {"EV": "evidence", "A": "actions"}
NO_RECORD = "no record {record_id} in the memory; a history belongs to a question, escalation, decision, feature, evidence record or action"
UNREADABLE_RECORD = "{record_id} cannot be read ({failure}); fix it by hand first"
UNREADABLE_HISTORY_ROADMAP = "{path} cannot be read ({problem}); make it readable by the user the harness runs as"
NO_PAGE = "{record_id}'s history has {pages} page(s); --page {number} is not one of them"
NO_ENTRY = "no entry {before} in {record_id}'s history; read it again from its newest page"
# The control plane shows these two to the owner as they are, so they carry no path outside the memory and no words of git's own.
GIT_CANNOT_READ_THREADS = "git could not read the records' histories; try again in a minute, and run harness doctor if it stays"
UNREADABLE_FOLDER = "the folder {path} cannot be read ({problem}), so nobody can say what waits in it; make it readable by the user the harness runs as"
OTHER_ID = "the file of {record_id} says that its id is {other}; make the two agree"
UNKNOWN_STATE = "{record_id} is {status}, a state this harness does not know"
OWNER_TAGS = {"owner", OWNER_ONLY_TAG, TASTE_TAG}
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
        ShownEntry(id=stamp.expand(CHAT_ID_FORM), at=stamp.expand(CHAT_START_FORM), author=Author(kind=OWNER_AUTHOR, label=OWNER_NAME), entry_kind=CHAT_KIND, text="", source=memory.relative(file))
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


def written_at(record: RecordFile | None) -> str:
    return str(record.fields.get("recorded_at") or "") if record is not None else ""


def stands(whose: str, record_id: str, state: object, problems: Sequence[str] = (), **moment: object) -> Standing:
    """`moment` is what Standing says of the thread; unless it names others, only the record's own lines count."""
    turn = Turn(whose=whose, record=record_id, state=None if state is None else str(state), problem="; ".join(problems) or None)
    return Standing(**{"turn": turn, "threads": (record_id,), **moment})


def are_objects(held: object) -> bool:
    return isinstance(held, list) and all(isinstance(item, dict) for item in held)


class StandingReader:
    """Reads what each record's own state says of its turn. The escalations and the roadmaps are read once for a whole list."""

    def __init__(self, memory: Memory) -> None:
        self.memory = memory
        self.unread_escalations: list[str] = []
        self.unread_roadmaps: dict[str, str] = {}  # by the file's path inside the memory, since nobody can tell its features' ids

    def read[Found](self, find: Callable[[], Found], problems: list[str], name: str) -> Found | None:
        """What `find` gives; when it cannot be read, None and one more problem that names it, by its path inside the memory."""
        try:
            return find()
        except SystemExit as refusal:
            problem = str(refusal).removeprefix("refused: ")
        except (OSError, ValueError) as failure:
            problem = UNREADABLE_RECORD.format(record_id=name, failure=failure)
        problems.append(problem.replace(f"{self.memory.root}/", ""))
        return None

    def listed(self, folder: Path, pattern: str) -> list[Path]:
        """What a folder holds, none when there is no such folder. One that cannot be listed refuses the whole answer: a record that
        waits in it could not even be named."""
        try:
            return sorted(path for path in folder.iterdir() if path.match(pattern))
        except (FileNotFoundError, NotADirectoryError):
            return []
        except OSError as failure:
            raise refuse(UNREADABLE_FOLDER.format(path=self.memory.relative(folder), problem=failure.strerror)) from None

    def in_modules(self, folder: str, pattern: str) -> list[Path]:
        return [path for module_dir in self.listed(self.memory.root / "modules", "*") for path in self.listed(module_dir / folder, pattern)]

    @cached_property
    def open_escalations(self) -> dict[str, RecordFile]:
        """The escalations that are not closed, each by its question."""
        paths = self.listed(self.memory.escalations_dir, "E-*.md")
        read = [self.read(partial(self.memory.record, path), self.unread_escalations, path.name) for path in paths]
        return {str(escalation.fields.get("question")): escalation for escalation in read if escalation is not None and escalation.fields.get("status") != "closed"}

    @cached_property
    def features(self) -> dict[str, dict]:
        found: dict[str, dict] = {}
        for path in self.in_modules("", ROADMAP_FILE_NAME):
            problems: list[str] = []
            held = self.read(partial(self.features_of, path.parent.name), problems, self.memory.relative(path)) or []
            found |= {str(feature.get("id")): feature for feature in held}
            self.unread_roadmaps |= {self.memory.relative(path): problem for problem in problems}
        return found

    def features_of(self, module: str) -> list[dict]:
        """Valid JSON may still hold anything, so what the turn reads of it is checked here, once."""
        features = self.memory.roadmap(module).features
        if not (are_objects(features) and all(are_objects(feature.get(PROPOSED_FIELD) or []) for feature in features)):
            raise ValueError(f"its features, or the {PROPOSED_FIELD} of one, are not a list of objects")
        return features

    def module_record(self, record_id: str) -> RecordFile | None:
        prefix, module = MODULE_RECORD_ID.fullmatch(record_id).groups()
        path = self.memory.module_dir(module) / MODULE_RECORD_FOLDERS[prefix] / f"{record_id}.md"
        return self.memory.record(path) if path.is_file() else None

    def every_id(self, held: Iterable[str]) -> list[str]:
        """What stands for each record of the memory: the id its file name gives, a feature's id, and the path of a roadmap that cannot
        be read. An action is one only when it is among `held`, the ids that have a thread: nothing else can give it a turn."""
        folders = [*((folder, "Q-*.md") for folder in self.memory.question_dirs), (self.memory.escalations_dir, "E-*.md"), (self.memory.decisions_dir, "D-*.md")]
        without_file = [*self.features, *self.unread_roadmaps, *(record_id for record_id in held if record_id.startswith("A-"))]
        paths = [path for folder, pattern in folders for path in self.listed(folder, pattern)] + self.in_modules(MODULE_RECORD_FOLDERS["EV"], "EV-*.md")
        return without_file + [path.stem for path in paths]

    def of(self, record_id: str) -> Standing:
        """A record that memory does not hold, or that cannot be read, is nobody's, and git is not asked for its thread."""
        problems: list[str] = []
        unknown = NO_RECORD.format(record_id=record_id)
        for id_pattern, find, standing_of in (
            (QUESTION_ID_PATTERN, self.memory.question, self.of_question),
            (ESCALATION_ID_PATTERN, self.memory.escalation, self.of_escalation),
            (DECISION_ID_PATTERN, self.memory.decision, self.of_decision),
            (MODULE_RECORD_ID, self.module_record, lambda module_record_id, _: stands("nobody", module_record_id, None)),
        ):
            if id_pattern.fullmatch(record_id):
                record = self.read(partial(find, record_id), problems, record_id)
                if record is not None and record.record_id == record_id:
                    return standing_of(record_id, record)
                return stands("nobody", record_id, None, problems or [OTHER_ID.format(record_id=record_id, other=record.record_id) if record else unknown], threads=())
        if record_id in self.features:
            return self.of_feature(record_id, self.features[record_id])
        unread = self.unread_roadmaps.get(record_id)
        return stands("nobody", record_id, None, [unread] if unread else [unknown, *self.unread_roadmaps.values()], threads=())

    def of_question(self, question_id: str, question: RecordFile) -> Standing:
        """An open question is the owner's while an escalation, or an answer that needs their ok, puts it to them, and when it was theirs from the start."""
        fields, status = question.fields, question.fields.get("status")
        if status == "answered":
            return stands("nobody", question_id, status, since=written_at(question))
        if status not in OPEN_QUESTION_STATUSES:
            return unknown_state(question_id, status)
        escalation, problems = self.open_escalations.get(question_id), [*self.unread_escalations]
        held_by = fields.get(LEAD_ANSWER_FIELD)
        decision = self.read(partial(self.memory.require_decision, str(held_by)), problems, f"decisions/{held_by}.md") if held_by and not escalation else None
        if put_by := escalation or decision:
            return stands("owner", put_by.path.stem, put_by.fields.get("status"), problems, threads=(question_id, put_by.path.stem), since=written_at(put_by), open_question=True)
        is_owners = held_by or fields.get("kind") == AUTHORIZATION_KIND or question_team(question_id) == HELM_MODULE or OWNER_TAGS & normalised_tags(fields)
        note = self.read(partial(answered_note, self.memory, question_id), problems, f"{question_id}.answered.md")
        reopened_after = str(note.fields.get("answered_at") or "") if note else ""  # a question reopened before a reopening had its line
        return stands("owner" if is_owners else "agent", question_id, status, problems, since=reopened_after, since_last_move=True, open_question=True)

    def of_escalation(self, escalation_id: str, escalation: RecordFile) -> Standing:
        status, question_id, problems = escalation.fields.get("status"), str(escalation.fields.get("question")), []
        if status == OPEN_ESCALATION_STATUS:
            return stands("owner", escalation_id, status, threads=(escalation_id, question_id) if question_team(question_id) else (escalation_id,), since=written_at(escalation))
        if status not in ESCALATION_STATUSES:
            return unknown_state(escalation_id, status)
        closed_by = escalation.fields.get("decision")
        decision = self.read(partial(self.memory.require_decision, str(closed_by)), problems, f"decisions/{closed_by}.md")
        return stands("nobody", escalation_id, status, problems, since=written_at(decision))

    def of_decision(self, decision_id: str, decision: RecordFile) -> Standing:
        status, question_id, problems = decision.fields.get("status"), str(decision.fields.get("question")), []
        if status == "pending-review":
            question = self.read(partial(self.memory.question, question_id), problems, question_id) if question_team(question_id) else None
            holds = question is not None and question.fields.get(LEAD_ANSWER_FIELD) == decision_id
            return stands("owner", decision_id, status, problems, threads=(decision_id, question_id) if holds else (decision_id,), since=written_at(decision))
        if status not in DECISION_STATUSES:
            return unknown_state(decision_id, status)
        replaced_by = as_list(decision.fields.get("superseded_by"))[-1:]
        successor = self.read(partial(self.memory.require_decision, replaced_by[0]), problems, f"decisions/{replaced_by[0]}.md") if replaced_by else None
        return stands("nobody", decision_id, status, problems, since=written_at(successor), since_last_move=not replaced_by)

    def of_feature(self, feature_id: str, feature: dict) -> Standing:
        status, problems = feature.get("status"), []
        proposed_by = sorted({str(waiting.get("question")) for waiting in feature.get(PROPOSED_FIELD) or []})
        if proposed_by:
            read = [self.read(partial(self.memory.require_question, question_id), problems, question_id) for question_id in proposed_by]
            newest = max(filter(None, read), key=written_at, default=None)
            record_id, state = (newest.path.stem, newest.fields.get("status")) if newest else (feature_id, status)
            return stands("owner", record_id, state, problems, threads=(feature_id,), since=written_at(newest))
        if status not in FEATURE_STATUSES:
            return unknown_state(feature_id, status)
        is_open = status in OPEN_FEATURE_STATUSES
        return stands("agent" if is_open else "nobody", feature_id, status, since_last_move=not is_open)


def unknown_state(record_id: str, status: object) -> Standing:
    return stands("nobody", record_id, status, [UNKNOWN_STATE.format(record_id=record_id, status=status)], threads=())


def whose_turns(memory: Memory, record_ids: Iterable[str]) -> dict[str, Turn]:
    """Whose turn each record is. Every id asked for is answered, one that cannot be read with a `problem`. The states come from the
    records on disk and the words from their threads in `HEAD`, with no history and in the same few git calls however many records, so a
    list costs little more than one record. When git fails, or a folder cannot be listed, the whole list is refused with `SystemExit`."""
    return turns_from(memory, record_ids)


def waiting_turns(memory: Memory) -> dict[str, Turn]:
    """The records of the whole memory whose turn is the owner's, and those with a `problem`, each with the turn `whose_turns` gives it.
    One that is left out is an agent's or nobody's, and certain. An action without a thread in `HEAD` is not opened, so a damaged one is not told."""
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
    require_record(memory, record_id)
    with read_failures_refused(memory, record_id):
        repo_root = memory_repo_root(memory.root)
        entries = history(memory, repo_root, record_id)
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
