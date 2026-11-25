"""Turns a record of the memory index into its reply; no I/O, so the routes stay a table."""

from __future__ import annotations

import json
from typing import Any

from harness_control_plane.api.replies import AnswerReply, CollectionReply, RecordRef, RecordReply, RelatedRecord, Section
from harness_control_plane.memory.graph import MemoryIndex, pr_numbers_of
from harness_control_plane.memory.records import Kind, Record


def summary_fields(record: Record) -> dict[str, Any]:
    """A record's own fields as a reply names them; a value the record leaves out is null, never ""."""
    return {"id": record.id, "kind": record.kind, "module": record.module, "title": record.own_title,
            "status": record.status or None, "recorded_at": record.recorded_at or None,
            "created_at": record.created_at or None, "created_source": record.created_source, "fields": record.front}


def answer_of(index: MemoryIndex, record: Record) -> AnswerReply | None:
    note = index.answers.get(record.id) if record.kind == "question" else None
    if note is None:
        return None
    return AnswerReply(decision=note.decision, replaced=note.replaced, answered_by=note.answered_by,
                       answered_at=note.answered_at, text=note.text)


def related_of(index: MemoryIndex, record: Record) -> list[RelatedRecord]:
    relations = index.relations.get(record.id, {})
    return [RelatedRecord(relation=relation, **summary_fields(index.records[related_id]))
            for relation in sorted(relations) for related_id in sorted(relations[relation])]


def own_texts(record: Record, answer: AnswerReply | None) -> list[str]:
    """Every text of the record itself: its title, its field values, its sections and its answer; never a related record's."""
    texts = [record.own_title or "", json.dumps(record.front, default=str), *(section.text for section in record.sections)]
    if answer is not None:
        texts += [answer.decision or "", answer.replaced or "", answer.text]
    return texts


def mentions_of(index: MemoryIndex, record: Record, answer: AnswerReply | None) -> list[RecordRef]:
    named = {found for text in own_texts(record, answer) for found in index.vocabulary.record_id.findall(text)}
    return [RecordRef(id=record_id, kind=index.records[record_id].kind)
            for record_id in sorted(named - {record.id}) if record_id in index.records]


def record_reply(index: MemoryIndex, record: Record) -> RecordReply:
    answer = answer_of(index, record)
    return RecordReply(**summary_fields(record), sections=[Section(name=section.name, text=section.text) for section in record.sections],
                       answer=answer, related=related_of(index, record), mentions=mentions_of(index, record, answer),
                       prs=pr_numbers_of(index, record))


def collection_reply(index: MemoryIndex, kind: Kind) -> CollectionReply:
    """In the order memory lists them: file-name order, roadmap order for tasks."""
    return CollectionReply(items=[record_reply(index, record) for record in index.records.values() if record.kind == kind])
