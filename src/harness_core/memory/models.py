"""What the memory holds and what can go wrong with it, apart from how it is stored: nothing here runs git or opens a file."""

from __future__ import annotations

import re
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, InstanceOf

from harness_core.memory.frontmatter import render_record, section_text

REC_TAG_NONE = "rec:none"
REC_TAG_HEX_LENGTH = 8
REC_TAG_PATTERN = re.compile(rf"rec:[0-9a-f]{{{REC_TAG_HEX_LENGTH}}}")


class PaneStep(StrEnum):
    """What a commit of the control plane wrote: the word its subject carries after the record id."""

    CLAIM = "claim"
    ANSWER = "answer"
    VERDICT = "verdict"
    DECISION = "decision"
    CONVERSATION = "conversation"
    STATUS = "status"
    COMMENT = "comment"
    CHECKLIST = "checklist"


PANE_COMMIT_LABEL = re.compile(rf"[^:]+: (\S+) ({'|'.join(PaneStep)})\b")


class RecordFile(BaseModel):
    """A record file: frontmatter fields in file order, and the Markdown body after them. A write changes `fields` in place, so the model
    keeps the very dict it is given, and its values as the file holds them."""

    model_config = ConfigDict(extra="forbid", strict=True)

    path: Path
    fields: InstanceOf[dict]
    body: str

    @property
    def record_id(self) -> str:
        return self.fields.get("id") or self.path.name.removesuffix(".md")

    def section(self, heading: str) -> str:
        return section_text(self.body, heading)

    def render(self) -> str:
        return render_record(self.fields, self.body)


class FileChange(BaseModel):
    """One file a record write creates, replaces or removes (text None)."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    path: Path
    text: str | None
    new_record: bool = False


class ProposedItem(BaseModel):
    """A checklist item that waits for the owner's answer, and the question that asks."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    item: str
    question: str


class PaneCommit(BaseModel):
    """A commit `git log` selected, and whether its trailer block names the control plane's channel `control-pane`; a real pane write
    names it and also has a valid tag and a CLI subject."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    sha: str
    committed_at: str
    subject: str
    rec_tag: str
    records: list[str]
    names_pane_channel: bool
    status_move: str  # the `Status` trailer, `<from> → <to>`, of a commit that moved a feature's status; empty for any other
    verdict: str  # the `Verdict` trailer, `<decision id> <word> (<digest file>)`; empty for any other commit
    written_by: str  # the name in the `By` trailer; empty for a commit made by hand
    files: dict[str, str]  # the git object of each file it left, by path in the repo; only when `git log` was asked for them

    @property
    def is_pane_write(self) -> bool:
        return self.names_pane_channel and is_pane_commit(self.subject, self.rec_tag)


def is_pane_commit(subject: str, rec_tag: str) -> bool:
    """A CLI subject and a valid tag. `rec:none`, the tag of a record with no tagged section, is valid for a conversation turn and
    for a status write, a comment or a checklist click (which bind no text): an answer or a verdict refuses it, so any other subject
    that carries it is still flagged, and those three carry no other tag."""
    label = PANE_COMMIT_LABEL.match(subject)
    if label is None:
        return False
    tag = rec_tag.strip()
    if label.group(2) in (PaneStep.STATUS, PaneStep.COMMENT, PaneStep.CHECKLIST):
        return tag == REC_TAG_NONE
    return bool(REC_TAG_PATTERN.fullmatch(tag)) or (tag == REC_TAG_NONE and label.group(2) == PaneStep.CONVERSATION)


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
