"""Turns a record of the memory index into its reply. The builders do no I/O: RecordService asks the reader for the index and,
for a task asked with the flag, the checklist reader for its rows and, for a record's history, the thread reader, so the routes stay a table."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from harness_control_plane.api.replies import (AcceptanceRef, AnswerReply, ChecklistItemReply, CollectionReply, MemoryReply, RecordRef, RecordReply,
                                              RecordSummary, RelatedRecord, ReloadFailureReply, Section, SettingsReply, ThreadReply)
from harness_control_plane.models import FrozenModel
from harness_control_plane.services.listing import ListingRules, listed
from harness_control_plane.services.memory_port import (ACCEPTANCE_ID_IN_TEXT, SETTLING_KIND, ChecklistReader, Kind, MemoryIndex, MemoryReader, Record,
                                                        ReloadFailure, ThreadReader)
from harness_control_plane.services.record_keys import ticket_key
from harness_control_plane.settings import WebSettings

PR_SOURCES_OF_A_TASK = ("actions", "evidence")


def pr_numbers_of(index: MemoryIndex, record: Record) -> list[int]:
    """A record's own PR numbers; a task's include those of its actions and evidence."""
    pr_numbers = set(index.prs.get(record.id, []))
    if record.kind == "task":
        for relation in PR_SOURCES_OF_A_TASK:
            for linked_id in index.relations[record.id].get(relation, set()):
                pr_numbers.update(index.prs.get(linked_id, []))
    return sorted(pr_numbers)


def summary_of(record: Record) -> RecordSummary:
    """A record's own fields as a reply names them; a value the record leaves out is null, never ""."""
    return RecordSummary(id=record.id, kind=record.kind, module=record.module, title=record.own_title, statement=record.statement,
                         status=record.status or None, recorded_at=record.recorded_at or None,
                         created_at=record.created_at or None, created_source=record.created_source,
                         settled_by=None if record.settled_by is None else RecordRef(id=record.settled_by, kind=SETTLING_KIND),
                         fields=record.front)


def answer_of(index: MemoryIndex, record: Record) -> AnswerReply | None:
    note = index.answers.get(record.id) if record.kind == "question" else None
    if note is None:
        return None
    return AnswerReply.model_validate(note, from_attributes=True)


def related_of(index: MemoryIndex, record: Record) -> list[RelatedRecord]:
    relations = index.relations.get(record.id, {})
    return [RelatedRecord(relation=relation, **dict(summary_of(index.records[related_id])))
            for relation in sorted(relations) for related_id in sorted(relations[relation])]


def strings_in(value: Any) -> list[str]:
    """Every string a field value holds, walked as scrub_value walks it, each with its own line breaks kept."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [text for item in value for text in strings_in(item)]
    if isinstance(value, dict):
        return [text for item in value.values() for text in strings_in(item)]
    return []


def own_texts(record: Record, answer: AnswerReply | None) -> list[str]:
    """Every text of the record itself: its title, its field values, its sections and its answer; never a related record's."""
    texts = [record.own_title or "", *strings_in(record.front), *(section.text for section in record.sections)]
    if answer is not None:
        texts += [answer.decision or "", answer.replaced or "", answer.text]
    return texts


def mentions_of(index: MemoryIndex, record: Record, texts: list[str]) -> list[RecordRef]:
    named = {found for text in texts for found in index.vocabulary.record_id.findall(text)}
    return [RecordRef(id=record_id, kind=index.records[record_id].kind)
            for record_id in sorted(named - {record.id}) if record_id in index.records]


def holder_of(index: MemoryIndex, record: Record, holders: list[str]) -> str:
    """The holder in the record's own module, else any holder; the first in natural id order among them."""
    in_module = [task_id for task_id in holders if index.records[task_id].module == record.module]
    return min(in_module or holders, key=ticket_key)


def acceptance_mentions_of(index: MemoryIndex, record: Record, texts: list[str]) -> list[AcceptanceRef]:
    """An acceptance id the record holds itself is its own, as its own id is left out of mentions."""
    named = {found for text in texts for found in ACCEPTANCE_ID_IN_TEXT.findall(text)}
    return [AcceptanceRef(id=acceptance_id, task=holder_of(index, record, index.acceptance[acceptance_id]))
            for acceptance_id in sorted(named)
            if acceptance_id in index.acceptance and record.id not in index.acceptance[acceptance_id]]


def record_reply(index: MemoryIndex, record: Record, checklist: list[ChecklistItemReply] | None = None) -> RecordReply:
    answer = answer_of(index, record)
    texts = own_texts(record, answer)
    return RecordReply(**dict(summary_of(record)), sections=[Section(name=section.name, text=section.text) for section in record.sections],
                       answer=answer, related=related_of(index, record), mentions=mentions_of(index, record, texts),
                       acceptance_mentions=acceptance_mentions_of(index, record, texts),
                       prs=pr_numbers_of(index, record), checklist=checklist,
                       brief=None if record.brief is None else record.brief.model_dump())


def listed_reply(index: MemoryIndex, records: list[Record], query: FrozenModel, rules: ListingRules) -> CollectionReply:
    """Listed before any reply is built, so a cut list is never rendered whole; with no filter, in memory's order."""
    return CollectionReply(items=[record_reply(index, record) for record in listed(records, query, rules)])


def collection_reply(index: MemoryIndex, kind: Kind, query: FrozenModel, rules: ListingRules) -> CollectionReply:
    of_kind = [record for record in index.records.values() if record.kind == kind]
    return listed_reply(index, of_kind, query, rules)


def records_reply(index: MemoryIndex, query: FrozenModel, rules: ListingRules) -> CollectionReply:
    """Every kind at once, in memory's order: tasks, questions, decisions, escalations, evidence, actions."""
    return listed_reply(index, list(index.records.values()), query, rules)


def moment_of(seconds: float) -> datetime:
    return datetime.fromtimestamp(seconds, UTC)


def memory_reply(name: str, index: MemoryIndex, loaded_at: float, failure: ReloadFailure | None) -> MemoryReply:
    """Which read of memory the API serves, and the re-read that failed since, if one did."""
    reload_failure = None if failure is None else ReloadFailureReply(at=moment_of(failure.at), error=failure.error_name)
    return MemoryReply(name=name, modules=index.modules, loaded_at=moment_of(loaded_at), reload_failure=reload_failure)


def settings_reply(settings: WebSettings) -> SettingsReply:
    return SettingsReply(pr_url_base=settings.pr_url_base, pr_repo_name=settings.pr_repo_name)


class RecordElsewhere(FrozenModel):
    """A record asked for under another kind: where it lives instead."""

    kind: Kind
    id: str


class RecordService:
    """A record, a list of records or the memory read, each answered from one snapshot."""

    def __init__(self, reader: MemoryReader, memory_name: str, checklists: ChecklistReader, threads: ThreadReader) -> None:
        self.reader = reader
        self.memory_name = memory_name
        self.checklists = checklists
        self.threads = threads

    async def thread(self, record_id: str, before: str | None) -> ThreadReply | None:
        """None for an id memory does not hold, so harness is never asked about it."""
        index = await self.reader.current()
        record = index.records.get(record_id)
        if record is None:
            return None
        page = await self.threads.page(record_id, before)
        texts = [text for entry in page.entries for text in (entry.text, entry.picked.text if entry.picked else "")]
        return ThreadReply(**dict(page), mentions=mentions_of(index, record, texts), acceptance_mentions=acceptance_mentions_of(index, record, texts))

    async def collection(self, kind: Kind, query: FrozenModel, rules: ListingRules) -> CollectionReply:
        return collection_reply(await self.reader.current(), kind, query, rules)

    async def search(self, query: FrozenModel, rules: ListingRules) -> CollectionReply:
        return records_reply(await self.reader.current(), query, rules)

    async def record(self, kind: Kind, record_id: str, with_checklist: bool = False) -> RecordReply | RecordElsewhere | None:
        index = await self.reader.current()
        found = index.records.get(record_id)
        if found is None:
            return None
        if found.kind != kind:
            return RecordElsewhere(kind=found.kind, id=found.id)
        if not (with_checklist and found.kind == "task"):
            return record_reply(index, found)
        rows = await self.checklists.checklist(found.id)
        return record_reply(index, found, None if rows is None else [ChecklistItemReply.model_validate(row, from_attributes=True) for row in rows])

    async def memory(self) -> MemoryReply:
        index = await self.reader.current()  # first, so a read due now is the one named
        status = self.reader.status()
        return memory_reply(self.memory_name, index, status.loaded_at, status.failure)
