"""What an entry of a history may say, who it says wrote it and how a page of it reads; and the one line a record keeps of each chat.
It works on text; only `writing_author` reads a file, the one that names Helm's session, through `is_helm_session`."""

from __future__ import annotations

import json
import math
import os
import re

from harness_core.conversations.models import CHAT_KIND, COMMENT_KIND, OWNER_AUTHOR, SESSION_AUTHOR, Author, Entry, ShownEntry, ThreadPage
from harness_core.memory.frontmatter import replace_section, section_text
from harness_core.memory.models import RecordFile
from harness_core.project import OWNER_NAME, SESSION_ID_ENV, is_helm_session
from harness_core.records.models import OWNER_CHANNEL
from harness_core.records.rules import HELM_MODULE, default_author
from harness_core.text import as_list, one_line, refuse, utc_now

CONVERSATIONS_FOLDER = "conversations"
CONVERSATIONS_SECTION = "Conversations"
CONVERSATION_LINE = "- {day} · {path} · {title}"
CONVERSATION_LINE_PATTERN = re.compile(rf"^- \S+ · ({CONVERSATIONS_FOLDER}/\S+\.md) · ")  # one line, in the shape CONVERSATION_LINE writes it
TURN_MARKER = "<!-- turn {turn_id} -->"
ROLE_ENV = "HARNESS_ROLE"
TEAM_ROLE_PREFIX = "team:"
SHORT_SESSION_ID_LENGTH = 8
ENTRY_ID_BYTES = 16
MAX_COMMENT_CHARACTERS = 2000
PAGE_SIZE = 20
EMPTY_COMMENT = "the comment is empty; give its words in --text"
LONG_COMMENT = "the comment is {length} characters; at most {limit}: shorten it or split it into two comments"
DAMAGED_THREAD = "{path} holds a line that is not an entry; restore the file from git history"
NO_HISTORY = "{record_id} has no history yet"


def writing_author() -> Author:
    """Who a history entry says wrote it: the owner only inside the owner channel, whose proof was checked; any other call is a
    session, named by its role and the start of its session id."""
    if OWNER_CHANNEL.get() is not None:
        return Author(kind=OWNER_AUTHOR, label=OWNER_NAME)
    session_id, role = os.environ.get(SESSION_ID_ENV, ""), os.environ.get(ROLE_ENV, "")
    if is_helm_session(session_id):
        session_name = HELM_MODULE
    elif role.startswith(TEAM_ROLE_PREFIX):
        session_name = role.removeprefix(TEAM_ROLE_PREFIX)
    else:
        session_name = default_author()
    return Author(kind=SESSION_AUTHOR, label=one_line(f"{session_name} · {session_id[:SHORT_SESSION_ID_LENGTH]}" if session_id else session_name))


def new_entry(entry_kind: str, text: str, author: Author, entry_id: str | None = None) -> Entry:
    return Entry(id=entry_id or os.urandom(ENTRY_ID_BYTES).hex(), at=utc_now(), author=author, entry_kind=entry_kind, text=text)


def comment_text(words: str) -> str:
    """The words as they are kept: only the blank space around them is dropped."""
    text = words.strip()
    if not text:
        raise refuse(EMPTY_COMMENT)
    if len(text) > MAX_COMMENT_CHARACTERS:
        raise refuse(LONG_COMMENT.format(length=len(text), limit=MAX_COMMENT_CHARACTERS))
    return text


def entries_of(text: str, source: str) -> list[ShownEntry]:
    """The entries of a thread's text. It is split at LF alone: `splitlines` would also break a line at U+2028, which JSON keeps as it is."""
    try:
        return [ShownEntry(**{name: line[name] for name in Entry.__annotations__}, source=source) for line in map(json.loads, filter(None, text.split("\n")))]
    except (ValueError, TypeError, KeyError):
        raise refuse(DAMAGED_THREAD.format(path=source)) from None


def page_count(entry_count: int, limit: int) -> int:
    """How many pages hold this many entries; no entries still make one, empty, page."""
    return max(1, math.ceil(entry_count / limit))


def render_entry(entry: ShownEntry) -> str:
    """An entry's own line, the author's kind before the label, which is only a name; a comment's words come under it, every line of
    them indented, so none can pass for an entry."""
    entry_line = f"{entry['at']} · {entry['author']['kind']} {entry['author']['label']} · {entry['entry_kind']}"
    if entry["entry_kind"] == COMMENT_KIND:
        return "\n".join([entry_line, *(f"    {line}" for line in entry["text"].splitlines())])
    return f"{entry_line} · {entry['text']}" + (f" ({entry['source']})" if entry["entry_kind"] == CHAT_KIND else "")


def render_thread(page: ThreadPage, number: int) -> str:
    record_id, total = page["record_id"], page["total"]
    if not total:
        return NO_HISTORY.format(record_id=record_id)
    heading = f"{record_id} · {total} {'entry' if total == 1 else 'entries'} · page {number} of {page_count(total, PAGE_SIZE)}, oldest first"
    older = [f"older entries: harness thread show {record_id} --page {number + 1}"] if page["older"] else []
    return "\n".join([heading, *map(render_entry, page["entries"]), *older])


def record_modules(record: RecordFile) -> list[str]:
    """The modules a question, escalation or decision belongs to: a question names its own in `from`."""
    return as_list(record.fields.get("modules")) or [str(record.fields.get("from") or HELM_MODULE)]


def with_conversation_line(text: str, line: str) -> str:
    """`text` with `line` ending its `## Conversations` section, which is made at the end of the body when it has none.

    No other section's text changes, so the rec tag of the section the owner decides on is the same afterwards."""
    return replace_section(text, CONVERSATIONS_SECTION, f"{section_text(text, CONVERSATIONS_SECTION)}\n{line}".strip())


def conversation_lines(text: str, record_id: str) -> dict[str, str]:
    """The record's Conversations lines that name one of its conversation files, each under the path it names. The section is found
    as `with_conversation_line` finds it, so a heading the writer does not take for the section is not read as one here either."""
    prefix = f"{CONVERSATIONS_FOLDER}/{record_id}/"
    named = (CONVERSATION_LINE_PATTERN.match(line) for line in section_text(text, CONVERSATIONS_SECTION).splitlines())
    return {found.group(1): found.string for found in named if found and found.group(1).startswith(prefix)}


def record_with_lines(committed: str | None, lines: list[str]) -> str | None:
    """What the record would read like with only these Conversations lines added to what `HEAD` holds."""
    text = committed
    for line in lines:
        text = None if text is None else with_conversation_line(text, line)
    return text
