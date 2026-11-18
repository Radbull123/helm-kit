"""One record as its page shows it: facts by kind, sections, its answer, related records, PRs, and what the owner can reply to it."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from harness_control_plane.memory.created import created_date
from harness_control_plane.memory.graph import MENTIONED_IN
from harness_control_plane.memory.records import Record, text_list
from harness_control_plane.models import FrozenModel
from harness_control_plane.snapshot import Snapshot
from harness_control_plane.views.queue import WaitingItem, reply_item
from harness_control_plane.views.repository import RecordRepository, newest_first
from harness_control_plane.views.summary import Summary, TextSection, as_text, kind_label_of, summary_of
from harness_control_plane.views.tokens import Token

RELATION_ORDER = ("tasks", "questions", "decisions", "escalations", "evidence", "actions", MENTIONED_IN)
RELATION_LABELS = {"tasks": "Tasks", "questions": "Questions", "decisions": "Decisions", "escalations": "Escalations",
                   "evidence": "Evidence", "actions": "Actions (external steps)", MENTIONED_IN: "Mentioned in"}
GENERIC_HIDDEN_FACTS = frozenset({"id", "legacy_ids", "provenance", "recorded_at"})


class FactEntry(FrozenModel):
    label: str
    value: Any


class Fact(FrozenModel):
    label: str
    tokens: list[Token]


class Answer(FrozenModel):
    decision: list[Token]
    replaced: list[Token] | None
    by: str | None
    at: str | None
    text: list[Token]


class RelatedGroup(FrozenModel):
    relation: str
    label: str
    items: list[Summary]


class RecordView(FrozenModel):
    id: str
    kind: str
    kind_label: str
    module: str
    status: str
    title: list[Token]
    facts: list[Fact]
    sections: list[TextSection]
    answer: Answer | None
    related: list[RelatedGroup]
    prs: list[int]
    created: str
    reply: WaitingItem | None = None


def task_facts(record: Record) -> list[FactEntry]:
    front = record.front
    return [FactEntry(label="Iteration", value=front.get("iteration")), FactEntry(label="Iteration goal", value=front.get("iteration_goal")),
            FactEntry(label="Priority", value=front.get("priority")), FactEntry(label="Depends on", value=front.get("depends_on")),
            FactEntry(label="Review passed", value=front.get("passes_review")), FactEntry(label="Old ids", value=front.get("legacy_ids"))]


def question_facts(record: Record) -> list[FactEntry]:
    front = record.front
    return [FactEntry(label="Where", value=front.get("place")), FactEntry(label="Priority", value=front.get("priority")),
            FactEntry(label="Blocks work", value=front.get("blocking")), FactEntry(label="Category", value=front.get("category")),
            FactEntry(label="From → to", value=f"{front.get('from') or '?'} → {front.get('to') or '?'}"), FactEntry(label="Task", value=front.get("feature")),
            FactEntry(label="Tags", value=front.get("tags")), FactEntry(label="Asked", value=record.recorded_at)]


def decision_facts(record: Record) -> list[FactEntry]:
    front = record.front
    return [FactEntry(label="Decided by", value=front.get("decided_by")), FactEntry(label="Category", value=front.get("category")),
            FactEntry(label="Question", value=front.get("question")), FactEntry(label="Precedents", value=front.get("precedents")),
            FactEntry(label="Replaces", value=front.get("supersedes")), FactEntry(label="Replaced by", value=front.get("superseded_by")),
            FactEntry(label="Recorded", value=record.recorded_at)]


def generic_facts(record: Record) -> list[FactEntry]:
    shown = [FactEntry(label=key, value=value) for key, value in record.front.items() if key not in GENERIC_HIDDEN_FACTS]
    return shown + [FactEntry(label="Recorded", value=record.recorded_at)]


FACTS_BY_KIND: dict[str, Callable[[Record], list[FactEntry]]] = {"task": task_facts, "question": question_facts, "decision": decision_facts}


def records_named(repository: RecordRepository, record_ids: set[str]) -> list[Record]:
    return [record for record_id in record_ids if (record := repository.get(record_id)) is not None]


def related_groups(repository: RecordRepository, found: Record) -> list[RelatedGroup]:
    relations = repository.related(found.id)
    return [
        RelatedGroup(relation=relation, label=RELATION_LABELS[relation], items=[summary_of(item) for item in newest_first(records_named(repository, relations[relation]))])
        for relation in RELATION_ORDER
        if relations.get(relation)
    ]


def sections_of(repository: RecordRepository, found: Record) -> list[TextSection]:
    sections = [TextSection(name=section.name, tokens=repository.tokens(section.text)) for section in found.sections]
    acceptance = text_list(found.front.get("acceptance")) if found.kind == "task" else []
    if acceptance:
        sections.insert(0, TextSection(name="Done when", tokens=repository.tokens("\n".join(f"• {item}" for item in acceptance))))
    return sections


def answer_of(repository: RecordRepository, found: Record) -> Answer | None:
    note = repository.answer_to(found.id) if found.kind == "question" else None
    if note is None:
        return None
    replaced = repository.tokens(note.replaced) if note.replaced else None
    return Answer(decision=repository.tokens(note.decision or ""), replaced=replaced, by=note.answered_by, at=note.answered_at, text=repository.tokens(note.text))


def facts_of(repository: RecordRepository, found: Record) -> list[Fact]:
    listed = FACTS_BY_KIND.get(found.kind, generic_facts)(found)
    return [Fact(label=entry.label, tokens=repository.tokens(as_text(entry.value))) for entry in listed if entry.value not in (None, "", [], {})]


def record_view(snapshot: Snapshot, record_id: str) -> RecordView | None:
    repository = RecordRepository(snapshot.index)
    found = repository.get(record_id)
    if found is None:
        return None
    return RecordView(
        id=found.id,
        kind=found.kind,
        kind_label=kind_label_of(found.kind),
        module=found.module,
        status=found.status,
        title=repository.tokens(found.title),
        facts=facts_of(repository, found),
        sections=sections_of(repository, found),
        answer=answer_of(repository, found),
        related=related_groups(repository, found),
        prs=repository.prs_of(found),
        created=created_date(found.created_at),
        reply=reply_item(repository, snapshot.waiting, found.id),
    )
