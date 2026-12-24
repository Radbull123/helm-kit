"""The shape of every /api reply: the record as its file writes it (a double-quoted front-matter value with its JSON escapes decoded), but for the state the server decides from other records (`status`, `settled_by`, a task's `checklist`), and nothing a screen would only show."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field, JsonValue

from harness_control_plane.models import FrozenModel
from harness_control_plane.services.digest_port import DigestListed
from harness_control_plane.services.memory_port import MENTIONED_IN, RELATION_OF_KIND, BriefReason, CreatedSource, Kind, ThreadPage, Turn

# Built from the index's own relation names, so a relation the index adds is never refused as a 500.
RELATION_NAMES = (*RELATION_OF_KIND.values(), MENTIONED_IN)
RelationName = Literal[RELATION_NAMES]
WHOLE_TEXT = "The record's text, whole."


class RecordRef(FrozenModel):
    id: str
    kind: Kind


class AcceptanceRef(FrozenModel):
    id: str
    task: str = Field(description="The task that holds the acceptance item: among its holders, the first by natural id in the "
                                  "record's own module, else the first by natural id.")


class RecordSummary(RecordRef):
    module: str
    title: str | None = Field(description="The title the record writes, or null when it writes none; a decision whose heading only "
                                          "repeats its statement writes none. " + WHOLE_TEXT)
    statement: str | None = Field(description="A decision's statement, its Decision section; null for every other kind. " + WHOLE_TEXT)
    status: str | None = Field(description="The record's state: its own status, except for a requested action another action settles, "
                                           "which carries that action's status (see settled_by). fields.status keeps what the file writes.")
    recorded_at: str | None
    created_at: str | None
    created_source: CreatedSource
    settled_by: RecordRef | None = Field(description="The action whose outcome_of names this requested action; its status is this record's "
                                                     "status. Null when none does.")
    fields: dict[str, JsonValue] = Field(description="Every front-matter field as written, provenance included, scrubbed; "
                                                     "a double-quoted value with its JSON escapes decoded.")


class RelatedRecord(RecordSummary):
    relation: RelationName


class Section(FrozenModel):
    name: str | None
    text: str = Field(description=WHOLE_TEXT)


class AnswerReply(FrozenModel):
    decision: str | None
    replaced: str | None
    answered_by: str | None
    answered_at: str | None
    text: str = Field(description=WHOLE_TEXT)


class EvidenceRunReply(RecordRef):
    artifact_rev: str | None = Field(description="The revision the evidence checked, as it writes it.")
    result: str | None = Field(description="pass, fail or inconclusive, else the result the evidence writes, as it writes it.")


class ChecklistItemReply(FrozenModel):
    id: str = Field(description="The item's acceptance id, the criterion harness complete checks.")
    text: str = Field(description="The acceptance item whole, as the feature writes it.")
    tag: str = Field(description="The tag of the item's text, which an approve or reject form sends back.")
    state: str | None = Field(description="pass, fail, inconclusive or missing, as harness complete reports the item at the feature's "
                                   "artifact_rev, else the result its deciding evidence writes; null while a proposed item waits for the owner.")
    deciding: EvidenceRunReply | None = Field(description="The evidence that decides the state: the latest for the item at the "
                                                         "feature's artifact_rev, in the order harness complete reads them; null when missing.")
    older: list[EvidenceRunReply] = Field(description="Every other evidence record for the item in the feature's module, at any "
                                                      "revision, newest first.")


class BriefShownReply(FrozenModel):
    state: Literal["shown"]
    file: str
    anchor: str
    text: str = Field(description="From the heading line that holds the anchor to the next heading as high. " + WHOLE_TEXT)


class BriefUnresolvedReply(FrozenModel):
    state: Literal["unresolved"]
    file: str = Field(description="The file the pointer names, else the value as written.")
    anchor: str = Field(description="The anchor the pointer names, else empty.")
    module: str = Field(description="The module whose domain folder the pointer must name; empty when a question names none.")
    reason: BriefReason


BriefReply = Annotated[BriefShownReply | BriefUnresolvedReply, Field(discriminator="state")]


class RecordReply(RecordSummary):
    sections: list[Section]
    answer: AnswerReply | None
    related: list[RelatedRecord]
    mentions: list[RecordRef]
    acceptance_mentions: list[AcceptanceRef] = Field(description="The acceptance ids the record's own texts name that another task "
                                                                 "holds, each with that task; an id the record holds itself is left out.")
    prs: list[int]
    checklist: list[ChecklistItemReply] | None = Field(description="A task's checklist, one row per acceptance item with an id, worked "
                                                                   "out by the rule harness complete uses; given only at the task's own "
                                                                   "address with checklist=true, and null otherwise, for every other kind, "
                                                                   "and when harness cannot work through the feature's records.")
    brief: BriefReply | None = Field(description="The brief the record's own pointer names: its text, or why it cannot be shown; "
                                                 "null only when the record has no brief key. Display context: no owner reply binds to it.")


class CollectionReply(FrozenModel):
    items: list[RecordReply]


class ThreadReply(ThreadPage):
    """A page of a record's history, and the ids its texts name, as a record's reply names its own."""

    mentions: list[RecordRef]
    acceptance_mentions: list[AcceptanceRef]


# Why a reply of the owner's would bind to a record, in the walk's order of precedence.
ReplyReason = Literal["escalation", "held-default", "lead-answer", "owner-question", "helm-question", "decision"]
# Why a record is on Waiting for you: one of those, or what harness's turn alone tells: a question an agent put in the history, an item
# proposed for a task's checklist, and a record whose turn cannot be told.
WaitingReason = Literal[ReplyReason, "agent-question", "proposed-item", "unreadable"]


class WaitingEntry(FrozenModel):
    reason: WaitingReason = Field(description="Why the record waits for the owner: the first reason that holds for it.")
    turn: Turn
    record: RecordReply
    escalation: RecordReply | None = Field(description="The open escalation the record waits under; null when there is none or "
                                                       "the escalation is the record itself.")
    held_answer: RecordReply | None = Field(description="The decision a lead's answer or held default names; null when there is none.")
    bound: RecordRef | None = Field(description="The record whose own text the owner's answer or verdict binds to; null when no reply "
                                                "would bind: the owner answers in the history or on the task's checklist.")
    bound_section: str | None = Field(description="The name of the bound record's own section, the text the answer or verdict binds to.")
    verdict: bool = Field(description="Whether the owner's reply is a verdict on the bound decision rather than an answer to the "
                                      "question.")
    waits_since: str | None = Field(description="The created time of the record the wait counts from: the escalation's for an "
                                                "escalated question, else the record's own; null when it has none.")


class UnreadFile(FrozenModel):
    """What harness could not read and no record here stands for: a roadmap, or a record whose id is not its file's name."""

    name: str = Field(description="The id its file name gives, or the file's path inside the memory; it names no page.")
    problem: str


class WaitingReply(FrozenModel):
    items: list[WaitingEntry]
    unread: list[UnreadFile] = Field(description="Files that may hold a waiting record and cannot be read, whatever the filters.")


class OwnerDecidesReply(FrozenModel):
    decides: bool = Field(description="Whether an owner reply would bind to the record, by the reply guard's own rule, whether or not "
                                      "Waiting for you lists it.")


class ReloadFailureReply(FrozenModel):
    at: datetime
    error: str = Field(description="The type of the error the re-read ended with.")


class MemoryReply(FrozenModel):
    name: str
    modules: list[str]
    loaded_at: datetime
    reload_failure: ReloadFailureReply | None


class SettingsReply(FrozenModel):
    pr_url_base: str | None
    pr_repo_name: str


class AccessReply(FrozenModel):
    """Whether owner writes are on, for a screen on any host; it says nothing about any login."""

    writes: Literal["on", "off"]
    env_file: str | None = Field(description="The .env file the owner key goes in, given only when writes are off.")


class DigestsReply(FrozenModel):
    items: list[DigestListed] = Field(description="Every digest day, newest first.")
