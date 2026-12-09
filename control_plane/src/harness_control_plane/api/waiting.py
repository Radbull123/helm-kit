"""What waits for the owner, and why: the owner's own rule, kept on the server so a screen is sent reasons and records and
never decides who waits; an owner reply binds by this same rule."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from harness_control_plane.api.listing import FilterRule, ListingRules, SortColumn, carries_label, module_is, priority_is
from harness_control_plane.api.reading import record_reply
from harness_control_plane.api.record_keys import (PENDING_REVIEW, created_day, is_open_question,
                                                   priority_group_rank)
from harness_control_plane.api.replies import RecordRef, WaitingEntry, WaitingReason, WaitingReply
from harness_control_plane.memory.graph import MemoryIndex
from harness_control_plane.memory.records import Record, text_list
from harness_control_plane.memory.rectag import OWN_SECTION_OF_KIND
from harness_control_plane.models import FrozenModel

OWNER_TAGS = frozenset({"owner", "owner-only", "taste"})
AUTHORIZATION_KIND = "authorization"
HELM_QUESTION_PREFIX = "Q-helm-"
HELD_UNTIL_OK = "owner-ok"
OPEN_ESCALATION = "open"
# The reasons whose reply is a verdict on the bound decision rather than an answer to the question.
VERDICT_REASONS: frozenset[WaitingReason] = frozenset({"held-default", "decision"})


class Waiting(FrozenModel):
    """The rule's verdict on one record: the reason that holds it, the record shown, the record an answer binds to, and the
    answer a lead holds for it."""

    reason: WaitingReason
    record: Record
    bound: Record
    held: Record | None = None

    @property
    def id(self) -> str:
        return self.record.id

    @property
    def escalation(self) -> Record | None:
        """The open escalation the record waits under; none when the escalation is itself the record shown."""
        return self.bound if self.bound.kind == "escalation" and self.bound.id != self.record.id else None

    @property
    def since_record(self) -> Record:
        """An escalation waits from the day it was opened; any other item from the day its own record was written."""
        return self.bound if self.bound.kind == "escalation" else self.record


def oldest_first(chosen: Iterable[Record]) -> list[Record]:
    return sorted(chosen, key=lambda record: (record.recorded_at, record.id))


class WaitingWalk:
    """Walks the reasons in precedence order; a record already listed, shown or bound, is skipped by every later reason."""

    def __init__(self, index: MemoryIndex) -> None:
        self.index = index
        self.listed: set[str] = set()
        self.found: list[Waiting] = []

    def record(self, record_id: object) -> Record | None:
        return self.index.records.get(record_id) if isinstance(record_id, str) else None

    def add(self, reason: WaitingReason, shown: Record, bound: Record, held: Record | None = None) -> None:
        self.found.append(Waiting(reason=reason, record=shown, bound=bound, held=held))
        self.listed.update({shown.id, bound.id})

    def unlisted(self, wanted: Callable[[Record], bool]) -> list[Record]:
        return oldest_first(record for record in self.index.records.values() if record.id not in self.listed and wanted(record))

    def escalations(self) -> None:
        for escalation in self.unlisted(lambda record: record.kind == "escalation" and record.status == OPEN_ESCALATION):
            question = self.record(escalation.front.get("question"))
            self.add("escalation", question or escalation, escalation)

    def held_defaults(self) -> None:
        for question in self.unlisted(lambda record: is_open_question(record) and record.front.get("held_until") == HELD_UNTIL_OK):
            decision = self.record(question.front.get("lead_answer"))
            if decision is not None:
                self.add("held-default", question, decision, held=decision)

    def lead_answers(self) -> None:
        for question in self.unlisted(lambda record: is_open_question(record) and bool(record.front.get("lead_answer"))
                                      and not record.front.get("held_until")):
            self.add("lead-answer", question, question, held=self.record(question.front.get("lead_answer")))

    def owner_questions(self) -> None:
        def is_owner_question(record: Record) -> bool:
            tagged = bool(OWNER_TAGS.intersection(text_list(record.front.get("tags"))))
            return is_open_question(record) and (tagged or record.front.get("kind") == AUTHORIZATION_KIND)

        for question in self.unlisted(is_owner_question):
            self.add("owner-question", question, question)

    def helm_questions(self) -> None:
        for question in self.unlisted(lambda record: is_open_question(record) and record.id.startswith(HELM_QUESTION_PREFIX)):
            self.add("helm-question", question, question)

    def decisions(self) -> None:
        for decision in self.unlisted(lambda record: record.kind == "decision" and record.status == PENDING_REVIEW):
            self.add("decision", decision, decision)

    def walk(self) -> list[Waiting]:
        for collect in (self.escalations, self.held_defaults, self.lead_answers, self.owner_questions, self.helm_questions,
                        self.decisions):
            collect()
        return self.found


def waiting_records(index: MemoryIndex) -> list[Waiting]:
    """Each record that waits for the owner, once, under the first reason that holds it."""
    return WaitingWalk(index).walk()


def reason_in(reasons: list[WaitingReason]) -> Callable[[Waiting], bool]:
    return lambda waiting: waiting.reason in reasons


def of_record(rule: FilterRule) -> FilterRule:
    """A record's filter rule, applied to the record an entry shows, never to the escalation or decision it rests on."""
    def on_record(value: Any) -> Callable[[Waiting], bool]:
        predicate = rule(value)
        return lambda waiting: predicate(waiting.record)

    return on_record


def since_day(waiting: Waiting) -> str:
    return created_day(waiting.since_record)


def priority_then_oldest(waiting: Waiting) -> tuple[int, bool, str]:
    """P0 to P3, then none; within a group the oldest wait first, an undated one last."""
    day = since_day(waiting)
    return priority_group_rank(waiting.record.front.get("priority")), not day, day


WAITING_RULES = ListingRules(
    filters={"reason": reason_in, "module": of_record(module_is), "priority": of_record(priority_is),
             "label": of_record(carries_label)},
    sorts={"priority": SortColumn(key=priority_then_oldest),
           "since": SortColumn(key=since_day, is_empty=lambda waiting: not since_day(waiting))},
)


def waiting_entry(index: MemoryIndex, waiting: Waiting) -> WaitingEntry:
    """Codes and whole records only: how a reason reads, and how long an item has waited, are the screen's."""
    escalation, held = waiting.escalation, waiting.held
    return WaitingEntry(
        reason=waiting.reason,
        record=record_reply(index, waiting.record),
        escalation=None if escalation is None else record_reply(index, escalation),
        held_answer=None if held is None else record_reply(index, held),
        bound=RecordRef(id=waiting.bound.id, kind=waiting.bound.kind),
        bound_section=OWN_SECTION_OF_KIND[waiting.bound.kind],
        verdict=waiting.reason in VERDICT_REASONS,
        waits_since=waiting.since_record.created_at or None,
    )


def waiting_reply(index: MemoryIndex, kept: list[Waiting]) -> WaitingReply:
    """Built only for the entries the query kept, so a filtered list is never rendered whole first."""
    return WaitingReply(items=[waiting_entry(index, waiting) for waiting in kept])
