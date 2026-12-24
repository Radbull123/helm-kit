"""The shapes of a record's history and of its chats; nothing here runs git or opens a file."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Literal, NamedTuple

from pydantic import BaseModel, ConfigDict

from harness_core.memory.models import FileChange, PaneStep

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
    """What a thread file holds is read strictly; a field a later harness adds is left out, not refused."""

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


class ShownEntry(Entry):
    """An entry as a page gives it, with the memory path of the file that holds it."""

    source: str


class ThreadPage(ThreadModel):
    """Entries oldest first; `older` is what `before` takes for the page before this one, None on the oldest."""

    record_id: str
    total: int
    entries: list[ShownEntry]
    older: str | None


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
