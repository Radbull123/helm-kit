"""The shapes of a record's history and of its chats; nothing here runs git or opens a file."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple, TypedDict

from harness_core.memory.models import FileChange, PaneStep

COMMENT_KIND = PaneStep.COMMENT.value
CHAT_KIND = "chat"
STATUS_KIND = "status"
OWNER_AUTHOR = "owner"
SESSION_AUTHOR = "session"


class Author(TypedDict):
    """`kind` alone tells the owner from a session; `label` is only the name a reader sees."""

    kind: str
    label: str


class Entry(TypedDict):
    """One line of a thread file."""

    id: str
    at: str
    author: Author
    entry_kind: str
    text: str


class ShownEntry(Entry):
    """An entry as a page gives it, with the memory path of the file that holds it."""

    source: str


class ThreadPage(TypedDict):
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
