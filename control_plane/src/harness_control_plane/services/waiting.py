"""What waits for the owner, and why, decided on the server so a screen is sent reasons and records and never decides who waits.
Harness says whose turn a record is; the walk below says which record and text an owner reply binds to, and a record page learns
whether one would, whoever's turn it is. The list also keeps only what belongs to a live ticket."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from harness_control_plane.api.owner_replies import OPEN_QUESTION, ReplyTargetReply, ReplyType
from harness_control_plane.api.replies import RecordRef, ReplyReason, UnreadFile, WaitingEntry, WaitingReason, WaitingReply
from harness_control_plane.models import FrozenModel
from harness_control_plane.services.listing import (FilterRule, ListingRules, SortColumn, carries_label, listed, module_is,
                                                    priority_is)
from harness_control_plane.services.memory_port import (OWN_SECTION_OF_KIND, RELATION_OF_KIND, Kind, MemoryIndex, MemoryReader, Record,
                                                        ThreadReader, Turn, created_date, text_list)
from harness_control_plane.services.record_keys import (PENDING_REVIEW, RETIRED_STATUS, is_open_question,
                                                        iteration_text, priority_group_rank)
from harness_control_plane.services.records import record_reply

OWNER_TAGS = frozenset({"owner", "owner-only", "taste"})
AUTHORIZATION_KIND = "authorization"
HELM_QUESTION_PREFIX = "Q-helm-"
HELD_UNTIL_OK = "owner-ok"
OPEN_ESCALATION = "open"
# A feature in either of these states does not keep what belongs to it on Waiting for you; another live ticket still can.
ON_HOLD_STATUSES = frozenset({"pending", RETIRED_STATUS})
# The reasons whose reply is a verdict on the bound decision rather than an answer to the question.
VERDICT_REASONS: frozenset[WaitingReason] = frozenset({"held-default", "decision"})
# The reasons that hold since a moment no record's own time tells.
UNDATED_REASONS: frozenset[WaitingReason] = frozenset({"agent-question", "unreadable"})
DIGEST_KIND: Kind = "decision"  # the one kind a digest lists
# A section that reads only this is no text: the record screens leave it out, and so does a reply.
NONE_SECTION_TEXT = "none"
NO_RECOMMENDATION_WORDS = frozenset({"", NONE_SECTION_TEXT})


class Waiting(FrozenModel):
    """What a reply to one record binds to, by the walk: the reason that holds it, the record shown, the record an answer binds to, and
    the answer a lead holds for it."""

    reason: ReplyReason
    record: Record
    bound: Record
    held: Record | None = None

    @property
    def id(self) -> str:
        return self.record.id


class Listed(FrozenModel):
    """One record of the list: why it is there, whose turn harness says it is, and what a reply to it binds to, if one would."""

    reason: WaitingReason
    turn: Turn
    record: Record
    bound: Record | None
    held: Record | None = None

    @property
    def id(self) -> str:
        return self.record.id

    @property
    def escalation(self) -> Record | None:
        """The open escalation the record waits under; none when the escalation is itself the record shown."""
        return self.bound if self.bound and self.bound.kind == "escalation" and self.bound.id != self.record.id else None

    @property
    def since(self) -> str:
        """An escalation waits from the time it was opened; any other item from the time its own record was written."""
        return "" if self.reason in UNDATED_REASONS else (self.escalation or self.record).created_at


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

    def add(self, reason: ReplyReason, shown: Record, bound: Record, held: Record | None = None) -> None:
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


def turn_of(told: Iterable[Turn]) -> Turn | None:
    """The turn that keeps a record on the list: the owner's, else one that cannot be told for certain; None when it waits for nobody here."""
    return next((turn for turn in told if turn.whose == "owner"), None) or next((turn for turn in told if turn.problem), None)


def reason_told(record: Record, turn: Turn) -> WaitingReason:
    """The reason of a record harness puts to the owner and the walk does not hold."""
    if turn.whose != "owner":
        return "unreadable"
    if turn.entry is not None:
        return "agent-question"
    return "proposed-item" if record.kind == "task" else "owner-question"


def named_ids(value: object) -> list[str]:
    """The ids a field names: a text is one id, a list its items; a blank id names nothing."""
    items = [value] if isinstance(value, str) else text_list(value)
    return [item for item in items if item.strip()]


class TicketBook:
    """The tickets an id can stand for, from one snapshot of memory."""

    def __init__(self, index: MemoryIndex) -> None:
        self.index = index
        self.features_of_iteration: dict[tuple[str, str], list[Record]] = {}
        for feature in (record for record in index.records.values() if record.kind == "task"):
            iteration = iteration_text(feature.front.get("iteration"))
            if iteration is not None:
                self.features_of_iteration.setdefault((feature.module, iteration), []).append(feature)

    def stands_for(self, item_id: str, module: str) -> list[Record]:
        """The task with that id, from any module's roadmap; else the features of the iteration with that id in `module`."""
        found = self.index.records.get(item_id)
        if found is not None and found.kind == "task":
            return [found]
        return self.features_of_iteration.get((module, item_id), [])


def question_groups(book: TicketBook, question: Record) -> list[list[Record]]:
    """One group of tickets per id the question's `feature` field names, read in the question's own module; an id that stands for no
    ticket is an empty group."""
    return [book.stands_for(item_id, question.module) for item_id in named_ids(question.front.get("feature"))]


def groups_through_question(book: TicketBook, record: Record) -> list[list[Record]]:
    """A decision's or an escalation's groups are those of its question. No question, or a blank one, gives no group; a question
    memory lacks gives one empty group."""
    question_id = record.front.get("question")
    if not isinstance(question_id, str) or not question_id.strip():
        return []
    question = book.index.records.get(question_id)
    return question_groups(book, question) if question is not None and question.kind == "question" else [[]]


def decision_ref_groups(book: TicketBook, record: Record) -> list[list[Record]]:
    """One group per feature whose decision_refs names the decision; none for any other kind of record."""
    if record.kind != "decision":
        return []
    naming_tasks = book.index.relations.get(record.id, {}).get(RELATION_OF_KIND["task"], ())
    return [[book.index.records[task_id]] for task_id in naming_tasks]


def ticket_groups(book: TicketBook, record: Record) -> list[list[Record]]:
    if record.kind == "task":
        return [[record]]
    if record.kind == "question":
        return question_groups(book, record)
    return [*decision_ref_groups(book, record), *groups_through_question(book, record)]


def group_is_live(group: list[Record]) -> bool:
    """An empty group is an id memory could not resolve, and keeps the record listed; else any ticket of it not on hold does."""
    return not group or any(ticket.status not in ON_HOLD_STATUSES for ticket in group)


def waits_on_live_ticket(book: TicketBook, waiting: Listed) -> bool:
    """Listed when a ticket the record belongs to is not on hold. A record that names no ticket is not listed; one memory cannot
    resolve, an unknown id, question or status, stays listed."""
    belonging = {record.id: record for record in (waiting.record, waiting.bound) if record is not None}.values()
    return any(group_is_live(group) for record in belonging for group in ticket_groups(book, record))


def is_kept(book: TicketBook, item: Listed) -> bool:
    """The live-ticket rule, but for two items: one on the list only because something cannot be read is told whatever its ticket, and an
    agent who asked in the history waits for the owner whatever the ticket's status."""
    return item.reason == "unreadable" or (item.turn.whose == "owner" and item.turn.entry is not None) or waits_on_live_ticket(book, item)


def owners_turns(index: MemoryIndex, turns: dict[str, Turn]) -> list[Listed]:
    """Each record whose turn is the owner's, or cannot be told, once: what the walk holds first, then what only harness tells. `turns`
    leaves out a record that waits for nobody here. A record that waits because of one listed as the owner's, as a task does for the
    question that proposes its item, is left to that one; one that only cannot be read stands for no other."""
    book = TicketBook(index)
    kept: list[Listed] = []
    shown: set[str] = set()  # what has a row, or is what a row's reply binds to
    causes: set[str] = set()  # those of them that wait for the owner themselves

    def keep(reason: WaitingReason, turn: Turn, record: Record, bound: Record | None, held: Record | None = None) -> None:
        # With a problem it is not certain what a reply would bind to, so none is offered here; Post stays.
        item = Listed(reason=reason, turn=turn, record=record, bound=None if turn.problem else bound, held=held)
        if is_kept(book, item):
            kept.append(item)
            ids = {record.id} if bound is None else {record.id, bound.id}
            shown.update(ids)
            if turn.whose == "owner":
                causes.update(ids)

    for waiting in waiting_records(index):
        turn = turn_of([turns[record_id] for record_id in (waiting.record.id, waiting.bound.id) if record_id in turns])
        if turn is not None:
            keep(waiting.reason if turn.whose == "owner" else "unreadable", turn, waiting.record, waiting.bound, waiting.held)
    for record_id, turn in sorted(turns.items(), key=lambda told: told[1].record != told[0]):
        record = index.records.get(record_id)
        if record is not None and record_id not in shown and turn.record not in causes:
            keep(reason_told(record, turn), turn, record, record if is_open_question(record) else None)
    return kept


def unread_files(index: MemoryIndex, turns: dict[str, Turn]) -> list[UnreadFile]:
    """The answers no record of the snapshot stands for. One with no problem is only newer than the snapshot, and the next one holds it."""
    return [UnreadFile(name=name, problem=turn.problem) for name, turn in turns.items() if turn.problem and name not in index.records]


def reason_in(reasons: list[WaitingReason]) -> Callable[[Listed], bool]:
    return lambda waiting: waiting.reason in reasons


def of_record(rule: FilterRule) -> FilterRule:
    """A record's filter rule, applied to the record an entry shows, never to the escalation or decision it rests on."""
    def on_record(value: Any) -> Callable[[Listed], bool]:
        predicate = rule(value)
        return lambda waiting: predicate(waiting.record)

    return on_record


def since_day(waiting: Listed) -> str:
    return created_date(waiting.since)


def priority_then_oldest(waiting: Listed) -> tuple[int, bool, str]:
    """P0 to P3, then none; within a group the oldest wait first, an undated one last."""
    day = since_day(waiting)
    return priority_group_rank(waiting.record.front.get("priority")), not day, day


WAITING_RULES = ListingRules(
    filters={"reason": reason_in, "module": of_record(module_is), "priority": of_record(priority_is),
             "label": of_record(carries_label)},
    sorts={"priority": SortColumn(key=priority_then_oldest),
           "since": SortColumn(key=since_day, is_empty=lambda waiting: not since_day(waiting))},
)


def waiting_entry(index: MemoryIndex, waiting: Listed) -> WaitingEntry:
    """Codes and whole records only: how a reason reads, and how long an item has waited, are the screen's."""
    escalation, held, bound = waiting.escalation, waiting.held, waiting.bound
    return WaitingEntry(
        reason=waiting.reason,
        turn=waiting.turn,
        record=record_reply(index, waiting.record),
        escalation=None if escalation is None else record_reply(index, escalation),
        held_answer=None if held is None else record_reply(index, held),
        bound=None if bound is None else RecordRef(id=bound.id, kind=bound.kind),
        bound_section=None if bound is None else OWN_SECTION_OF_KIND[bound.kind],
        verdict=bound is not None and bound.kind == "decision",
        waits_since=waiting.since or None,
    )


def waiting_reply(index: MemoryIndex, kept: list[Listed], unread: list[UnreadFile]) -> WaitingReply:
    """Built only for the entries the query kept, so a filtered list is never rendered whole first."""
    return WaitingReply(items=[waiting_entry(index, waiting) for waiting in kept], unread=unread)


def bound_text_of(record: Record, section_name: str) -> str:
    """The first section of that name that says more than a bare `none`, whole; empty when there is none."""
    return next((section.text for section in record.sections
                 if section.name == section_name and section.text.strip().lower() != NONE_SECTION_TEXT), "")


def recommends(bound_text: str) -> bool:
    """The bound text says more than `none`, white space and full stops around it aside."""
    return bound_text.strip().strip(".").strip().lower() not in NO_RECOMMENDATION_WORDS


def target_reply(index: MemoryIndex, reply_type: ReplyType, shown: Record, bound: Record) -> ReplyTargetReply:
    section_name = OWN_SECTION_OF_KIND[bound.kind]
    bound_text = bound_text_of(bound, section_name)
    digest_day = index.open_digest_days.get(bound.id) if bound.kind == DIGEST_KIND else None
    return ReplyTargetReply(type=reply_type, id=shown.id, bound_id=bound.id, bound_kind=bound.kind, bound_section=section_name,
                            bound_text=bound_text, rec_tag=bound.own_tag, digest_day=digest_day or None,
                            recommends=recommends(bound_text), verdict=reply_type in VERDICT_REASONS)


def owner_target(index: MemoryIndex, record_id: str) -> ReplyTargetReply | None:
    """The waiting item the record is shown or bound in, else an open question bound to itself, from one snapshot of memory."""
    waiting = next((item for item in waiting_records(index) if record_id in (item.id, item.bound.id)), None)
    if waiting is not None:
        return target_reply(index, waiting.reason, waiting.record, waiting.bound)
    record = index.records.get(record_id)
    if record is not None and is_open_question(record):
        return target_reply(index, OPEN_QUESTION, record, record)
    return None


class WaitingService:
    """What waits for the owner, and what an owner reply to a record binds to, each from one snapshot."""

    def __init__(self, reader: MemoryReader, threads: ThreadReader) -> None:
        self.reader = reader
        self.threads = threads

    async def waiting(self, query: FrozenModel, rules: ListingRules) -> WaitingReply:
        index = await self.reader.current()
        turns = await self.threads.turns(index)
        # Whatever the order asked for, what cannot be told comes last, apart from what does wait.
        kept = sorted(listed(owners_turns(index, turns), query, rules), key=lambda item: item.reason == "unreadable")
        return waiting_reply(index, kept, unread_files(index, turns))

    async def reply_target(self, record_id: str) -> ReplyTargetReply | None:
        return owner_target(await self.reader.current(), record_id)

    async def decides(self, record_id: str) -> bool:
        """Whether an owner reply would bind to the record: the reply guard's own rule, which the list's ticket rule never narrows."""
        return owner_target(await self.reader.current(), record_id) is not None
