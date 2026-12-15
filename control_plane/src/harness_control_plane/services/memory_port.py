"""What the services may know of memory: the shapes of a record, of the index and of a checklist row, their vocabulary, the reader they ask for a snapshot and the checklist reader they ask for a feature's rows. The parser, the index builder and the adapters stay in memory/."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import Field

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
    """One acceptance item of a feature: the state harness complete gives it, the evidence that decides it, and the rest."""

    id: str
    text: str
    state: str
    deciding: EvidenceRun | None
    older: list[EvidenceRun]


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
