"""What the services may know of memory: the shapes of a record, of the index, of a checklist row and of a history page, and
their vocabulary. They ask one reader for a snapshot, one for a feature's checklist rows and one for a record's history.
The parser, the index builder and the adapters stay in memory/."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from harness_control_plane.models import FrozenModel
from harness_control_plane.settings import IdVocabulary

Kind = Literal["task", "question", "decision", "escalation", "evidence", "action"]
CreatedSource = Literal["recorded_at", "git", "evidence", "none"]

RELATION_OF_KIND: dict[Kind, str] = {"task": "tasks", "question": "questions", "decision": "decisions", "escalation": "escalations", "evidence": "evidence", "action": "actions"}
MENTIONED_IN = "mentioned_in"
# The one kind that is requested and then settled by a second record of the same kind.
SETTLING_KIND: Kind = "action"
# An acceptance id inside any text, ending on a word character so a full stop or a bracket after it stays out.
ACCEPTANCE_ID_IN_TEXT = re.compile(r"\bAC-[\w.-]*\w")
OWN_SECTION_OF_KIND = {"question": "What the team would do", "escalation": "Recommendation", "decision": "Decision"}
DATE_ONLY = re.compile(r"^(\d{4}-\d{2}-\d{2})")

Relations = dict[str, set[str]]


class Section(FrozenModel):
    name: str | None
    text: str


BriefReason = Literal["elsewhere", "no-file", "no-anchor", "empty"]


class BriefShown(FrozenModel):
    """A record's brief, cut from the domain file its pointer names."""

    state: Literal["shown"]
    file: str
    anchor: str
    text: str


class BriefUnresolved(FrozenModel):
    """A pointer a record carries that names no brief the pane may show, and why."""

    state: Literal["unresolved"]
    file: str
    anchor: str
    module: str
    reason: BriefReason


Brief = Annotated[BriefShown | BriefUnresolved, Field(discriminator="state")]


class BriefPointer(FrozenModel):
    """A record's brief key, its id and its own module as read from their files, before the scrub: matched against real names, never sent."""

    value: Any
    record_id: str
    module: str


class Record(FrozenModel):
    id: str
    kind: Kind
    module: str
    title: str
    own_title: str | None = None
    statement: str | None = None
    status: str
    recorded_at: str
    front: dict[str, Any] = Field(default_factory=dict)
    sections: list[Section] = Field(default_factory=list)
    created_at: str = ""
    created_source: CreatedSource = "none"
    own_tag: str = ""
    settled_by: str | None = None
    brief: Brief | None = None
    brief_pointer: BriefPointer | None = Field(default=None, exclude=True)


class AnswerNote(FrozenModel):
    decision: str | None
    replaced: str | None
    answered_by: str | None
    answered_at: str | None
    text: str


class MemoryIndex(FrozenModel):
    records: dict[str, Record]
    relations: dict[str, Relations]
    answers: dict[str, AnswerNote]
    prs: dict[str, list[int]]
    modules: list[str]
    vocabulary: IdVocabulary
    acceptance: dict[str, list[str]]
    open_digest_days: dict[str, str] = Field(default_factory=dict)


class ReloadFailure(FrozenModel):
    """A re-read of memory that failed: when, and the type of the error it ended with."""

    at: float
    error_name: str


class ReadStatus(FrozenModel):
    """When memory was last read, and the failure of the last re-read when it failed."""

    loaded_at: float
    failure: ReloadFailure | None


class EvidenceRun(FrozenModel):
    """One evidence record as a checklist row shows it."""

    id: str
    kind: Kind
    artifact_rev: str | None
    result: str | None


class ChecklistItem(FrozenModel):
    """One acceptance item of a feature: the state harness complete gives it, the evidence that decides it, and the rest. A
    proposed item, which waits for the owner, has no state and no evidence."""

    id: str
    text: str
    tag: str
    state: str | None
    deciding: EvidenceRun | None
    older: list[EvidenceRun]


class ThreadModel(BaseModel):
    """harness_core's answer is read leniently: it also sends `record_id` and each entry's `source`, which no page draws."""

    model_config = ConfigDict(frozen=True, extra="ignore")


class ThreadAuthor(ThreadModel):
    kind: Literal["owner", "session"]
    label: str


class PickedOption(ThreadModel):
    letter: str
    text: str


class ThreadEntry(ThreadModel):
    """One entry; the fields after `text` are null where its kind has none."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    id: str
    at: str
    author: ThreadAuthor
    entry_kind: str
    text: str
    picked: PickedOption | None = None
    decision: str | None = None
    verdict: str | None = None
    before: str | None = None
    after: str | None = None


class Turn(ThreadModel):
    """Whose turn a record is, as harness works it out: `record` is the one it follows from, `entry` the line that passed it, and
    `problem` why it is not certain. `nobody` with a problem is "cannot tell", never "settled"."""

    whose: Literal["owner", "agent", "nobody"]
    record: str
    entry: str | None
    problem: str | None


class ThreadPage(ThreadModel):
    """One page of a record's history, oldest first; `older` is the cursor to the page before, or None."""

    total: int
    entries: list[ThreadEntry]
    older: str | None
    turn: Turn


class TurnsRefused(Exception):
    """harness would not say who waits; its message is harness's own sentence, which the screen shows."""


@runtime_checkable
class ThreadReader(Protocol):
    async def page(self, record_id: str, before: str | None) -> ThreadPage: ...

    async def turns(self, index: MemoryIndex) -> dict[str, Turn]:
        """TurnsRefused when harness refuses to answer for the whole memory."""


@runtime_checkable
class ChecklistReader(Protocol):
    async def checklist(self, feature_id: str) -> list[ChecklistItem] | None: ...


@runtime_checkable
class MemoryReader(Protocol):
    async def current(self) -> MemoryIndex: ...

    async def refresh(self) -> None: ...

    def status(self) -> ReadStatus: ...


def text_list(value: object) -> list[str]:
    return [str(item) for item in value] if isinstance(value, list) else []


def created_date(timestamp: str) -> str:
    """The UTC calendar day of an ISO timestamp, or empty when it is blank or unreadable."""
    try:
        moment = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError:
        return ""
    if moment.tzinfo is None:
        match = DATE_ONLY.match(timestamp)
        return match.group(1) if match else ""
    return moment.astimezone(UTC).date().isoformat()
