"""The pane's side of a conversation's text: one turn block as memory keeps it, scrubbed before anything is cut, the title a new
conversation takes from the owner's first words, and the newest conversation as memory's HEAD holds it, read back as messages. The
CLI treats a block as opaque UTF-8; its shape is the RFC's."""

from __future__ import annotations

import re
from pathlib import Path

from harness_control_plane.memory.created import run_git
from harness_control_plane.memory.redact import scrub
from harness_control_plane.models import FrozenModel
from harness_control_plane.services.chat_port import ChatMessage, ChatOutcome, Conversation, TurnInput
from harness_control_plane.services.memory_port import Record

BLOCK_LIMIT_BYTES = 65_536
CONVERSATION_LIMIT_BYTES = 262_144
REPLY_CUT_MARK = "[reply cut]"
TITLE_MAX_CHARACTERS = 120
ANSWERED = "answered"
CONVERSATIONS_FOLDER = "conversations"
CONVERSATION_FILE_NAME = re.compile(r"[0-9]{8}T[0-9]{6}Z\.md")  # the folder also holds the record's thread, which is no conversation
# The line that opens each side's part in block_text, with the turn's mark above it; a file written by hand has no mark and no ending.
PART_HEAD = re.compile(r"^(?:<!-- turn .* -->\n)?\*\*(Owner|Session)\*\* · \d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ(?: · [a-z]+)?\n\n",
                       re.MULTILINE)


class TurnRecord(FrozenModel):
    """One turn as it ended: the owner's words and when he sent them, and the session's ending and when it came."""

    turn_id: str
    owner_text: str
    asked_at: str
    ended_at: str
    outcome: ChatOutcome


def block_text(turn: TurnRecord, session_text: str) -> str:
    return (f"<!-- turn {turn.turn_id} -->\n**Owner** · {turn.asked_at}\n\n{scrub(turn.owner_text)}\n\n"
            f"**Session** · {turn.ended_at} · {turn.outcome.status}\n\n{session_text}\n\n")


def render_block(turn: TurnRecord) -> bytes:
    """The session's part is its answer, or the sentence of a turn that did not end in one. It is scrubbed before it is measured,
    so a cut can never leave half of a secret; a part too long for the block keeps what fits, on a character boundary, and is marked."""
    said = scrub(turn.outcome.text if turn.outcome.status == ANSWERED else turn.outcome.reason)
    whole = block_text(turn, said).encode("utf-8")
    if len(whole) <= BLOCK_LIMIT_BYTES:
        return whole
    room = BLOCK_LIMIT_BYTES - len(block_text(turn, f"\n{REPLY_CUT_MARK}").encode("utf-8"))
    kept = said.encode("utf-8")[:room].decode("utf-8", errors="ignore")
    return block_text(turn, f"{kept}\n{REPLY_CUT_MARK}").encode("utf-8")


def title_of(owner_text: str) -> str:
    """The record line, the front matter and the commit subject all carry it, so it is scrubbed, then cut, and kept to one line."""
    return scrub(owner_text.strip().splitlines()[0])[:TITLE_MAX_CHARACTERS].rstrip()


def record_text(record: Record) -> str:
    """The record as the session reads it: its heading, then each of its own sections as its file writes them."""
    sections = "".join(f"\n## {section.name}\n{section.text}\n" if section.name else f"\n{section.text}\n" for section in record.sections)
    return f"# {record.id} · {record.title}\n{sections}"


def turn_input(turn_id: str, record: Record, conversation_text: str, owner_text: str) -> TurnInput:
    """What the session reads for one turn, every text scrubbed: the record and the conversation so far as memory holds it, which a
    host write may have added to, again, and the owner's words for the first time."""
    return TurnInput(turn_id=turn_id, record_text=scrub(record_text(record)), conversation_text=scrub(conversation_text),
                     owner_text=scrub(owner_text))


def messages_of(text: str) -> list[ChatMessage]:
    """Each side's words in order. What stands above the first part is the file's own front matter and title, so it is dropped."""
    _file_head, *parts = PART_HEAD.split(text)  # then, for each part, its author and its words
    return [ChatMessage(author=author.lower(), text=words.strip()) for author, words in zip(parts[::2], parts[1::2], strict=True)]


def newest_conversation(memory_root: Path, record_id: str, timeout_seconds: float) -> Conversation | None:
    """The record's newest conversation file as HEAD holds it, never the working tree's: a file a killed write left uncommitted is
    neither shown nor appended to, and its name, a UTC stamp, orders the files."""
    listed = run_git(memory_root, timeout_seconds, "ls-tree", "--name-only", "HEAD", f"{CONVERSATIONS_FOLDER}/{record_id}/")
    paths = sorted(path for path in (listed or "").splitlines() if CONVERSATION_FILE_NAME.fullmatch(Path(path).name))
    text = run_git(memory_root, timeout_seconds, "show", f"HEAD:{paths[-1]}") if paths else None
    return None if text is None else Conversation(path=paths[-1], text=text, size_bytes=len(text.encode("utf-8")), messages=messages_of(text))
