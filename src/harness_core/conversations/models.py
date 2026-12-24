"""The shapes of a record's history and of its chats; nothing here runs git or opens a file."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Literal, NamedTuple

from pydantic import BaseModel, ConfigDict

from harness_core.memory.models import FileChange, PaneCommit, PaneStep, RecordFile

COMMENT_KIND = PaneStep.COMMENT.value
CHAT_KIND = "chat"
STATUS_KIND = "status"
OWNER_AUTHOR = "owner"
SESSION_AUTHOR = "session"


class SessionKind(StrEnum):
    """What a session says its line is; a line that names no kind is a reply. The owner's own lines are comments."""

    REPLY = "reply"
    QUESTION = "question"
    RESULT = "result"
    ERROR = "error"
    STEP = "step"


class ThreadModel(BaseModel):
    """Read strictly, but a field that a later harness adds to a line is left out, not refused."""

    model_config = ConfigDict(frozen=True, extra="ignore", strict=True)


class Author(ThreadModel):
    """`kind` alone tells the owner from a session; `label` is only the name a reader sees."""

    kind: Literal["owner", "session"]
    label: str


class Entry(ThreadModel):
    """One line of a thread file. A kind this harness does not know is kept as it is written."""

    id: str
    at: str
    author: Author
    entry_kind: str
    text: str


class ShownAuthor(Author):
    """`agent` says whether an agent's session wrote the words. It is worked out at each read and stands in no line, so one that a line
    claims is not believed, and neither is a label. Where the source cannot tell, it is true."""

    agent: bool


class PickedOption(ThreadModel):
    """The lettered option an answer chose, and that option's own words."""

    letter: str
    text: str


class ShownEntry(Entry):
    """An entry as a page gives it: `source` is the memory path of the file that holds its words, or `commit <sha>` when only a commit
    says it. The other fields are None where the kind has none."""

    author: ShownAuthor
    source: str
    picked: PickedOption | None = None
    decision: str | None = None  # what an answer wrote, or what replaced a rejected or narrowed decision
    verdict: Literal["confirm", "reject", "clarify"] | None = None
    before: str | None = None
    after: str | None = None


class Version(BaseModel):
    """A record as one commit left it, None when that cannot be read, and the state it was in before."""

    model_config = ConfigDict(frozen=True, strict=True)

    commit: PaneCommit
    record: RecordFile | None
    before: str | None


class Turn(ThreadModel):
    """Whose turn a record is, and why: the thread line `entry` of `record` that passed it, or the `state` that `record` is in. A
    `problem` says what could not be read; with it, `nobody` means "cannot tell" and never "settled"."""

    whose: Literal["owner", "agent", "nobody"]
    record: str
    entry: str | None = None
    state: str | None = None
    problem: str | None = None


class Standing(ThreadModel):
    """What the records themselves say of a turn, before any line of a thread is read."""

    turn: Turn
    threads: tuple[str, ...]  # the records whose lines count: a question shares them with what puts it to the owner
    since: str = ""  # when the wait or the close began; older lines pass nothing
    since_last_move: bool = False  # the record's own last status line, when it has one, dates that moment instead
    open_question: bool = False


class ThreadPage(ThreadModel):
    """Entries oldest first; `older` is what `before` takes for the page before this one, None on the oldest."""

    record_id: str
    total: int
    entries: list[ShownEntry]
    older: str | None
    turn: Turn


class PlannedLine(NamedTuple):
    """The change that adds a line, and the thread as the disk held it before `HEAD` was read: a guarded write plans from it."""

    change: FileChange
    on_disk: str | None


@dataclass(frozen=True)
class ConversationState:
    """What a record's conversations hold that `HEAD` does not: the leftover of a write killed before its commit; and what `HEAD`
    names that it does not hold, a residual, which never blocks a turn."""

    files: list[Path]  # every path git status lists under conversations/<id>/, except a residual's file and the thread's, which its next write rebuilds
    own_lines: dict[str, str]  # the file each names -> lines of the record's Conversations section, uncommitted, naming a file HEAD does not hold
    residuals: list[str]  # files a line already in HEAD names and HEAD does not hold

    @property
    def unfinished(self) -> bool:
        return bool(self.files or self.own_lines)
