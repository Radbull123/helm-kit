"""Builds the MemoryIndex: every record plus the relations between them (task, question, answer, decision, mentions)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import Field

from harness_control_plane.memory import records
from harness_control_plane.memory.created import FeatureDates
from harness_control_plane.memory.digests import open_digest_days
from harness_control_plane.memory.records import AnswerNote, Kind, Record, text_list
from harness_control_plane.models import FrozenModel
from harness_control_plane.settings import IdVocabulary

RELATION_OF_KIND: dict[Kind, str] = {"task": "tasks", "question": "questions", "decision": "decisions", "escalation": "escalations", "evidence": "evidence", "action": "actions"}
MENTIONED_IN = "mentioned_in"
# Who wrote a record and from where, not what it says: main never related records through them.
PROVENANCE_KEYS = frozenset({"source", "recorded_by"})
PR_SOURCES_OF_A_TASK = ("actions", "evidence")
# A task's acceptance item as the harness writes it: its id, a colon and a space, then its text.
ACCEPTANCE_ITEM = re.compile(r"^(AC-[^\s:]+): ")
# An acceptance id inside any text, ending on a word character so a full stop or a bracket after it stays out.
ACCEPTANCE_ID_IN_TEXT = re.compile(r"\bAC-[\w.-]*\w")

Relations = dict[str, set[str]]


class MemoryIndex(FrozenModel):
    records: dict[str, Record]
    relations: dict[str, Relations]
    answers: dict[str, AnswerNote]
    prs: dict[str, list[int]]
    modules: list[str]
    vocabulary: IdVocabulary
    acceptance: dict[str, list[str]] = Field(default_factory=dict)
    open_digest_days: dict[str, str] = Field(default_factory=dict)


def searchable_text(record: Record) -> str:
    said = {key: value for key, value in record.front.items() if key not in PROVENANCE_KEYS}
    return "\n".join([record.title, json.dumps(said, default=str), *(section.text for section in record.sections)])


def pr_numbers_of(index: MemoryIndex, record: Record) -> list[int]:
    """A record's own PR numbers; a task's include those of its actions and evidence."""
    pr_numbers = set(index.prs.get(record.id, []))
    if record.kind == "task":
        for relation in PR_SOURCES_OF_A_TASK:
            for linked_id in index.relations[record.id].get(relation, set()):
                pr_numbers.update(index.prs.get(linked_id, []))
    return sorted(pr_numbers)


def relate(relations: dict[str, Relations], by_id: dict[str, Record], source_id: str, target_id: object) -> None:
    if isinstance(target_id, str) and target_id in by_id and target_id != source_id:
        relations[source_id].setdefault(RELATION_OF_KIND[by_id[target_id].kind], set()).add(target_id)
        relations[target_id].setdefault(RELATION_OF_KIND[by_id[source_id].kind], set()).add(source_id)


def field_links(by_id: dict[str, Record], answers: dict[str, AnswerNote]) -> dict[str, Relations]:
    """Links named in a record's own fields: its task, its answer's decision, its question, a task's decision refs."""
    relations: dict[str, Relations] = {record_id: {} for record_id in by_id}
    for record in by_id.values():
        if record.kind in ("question", "evidence"):
            relate(relations, by_id, record.id, record.front.get("feature"))
        if record.kind == "question" and record.id in answers:
            relate(relations, by_id, record.id, answers[record.id].decision)
        if record.kind in ("decision", "escalation"):
            relate(relations, by_id, record.id, record.front.get("question"))
        if record.kind == "task":
            for decision_id in text_list(record.front.get("decision_refs")):
                relate(relations, by_id, record.id, decision_id)
    return relations


def mentions_of(by_id: dict[str, Record], vocabulary: IdVocabulary) -> dict[str, set[str]]:
    mentions: dict[str, set[str]] = {}
    for record in by_id.values():
        for mentioned_id in set(vocabulary.record_id.findall(searchable_text(record))) - {record.id}:
            if mentioned_id in by_id:
                mentions.setdefault(mentioned_id, set()).add(record.id)
    return mentions


def add_task_links(by_id: dict[str, Record], relations: dict[str, Relations], mentions: dict[str, set[str]]) -> None:
    """A task also gets the decisions of its questions, and every non-task record that names it."""
    for task in (record for record in by_id.values() if record.kind == "task"):
        task_relations = relations[task.id]
        for question_id in list(task_relations.get("questions", set())):
            for decision_id in relations[question_id].get("decisions", set()):
                task_relations.setdefault("decisions", set()).add(decision_id)
        for mentioning_id in mentions.get(task.id, set()):
            mentioning_kind = by_id[mentioning_id].kind
            if mentioning_kind != "task":
                task_relations.setdefault(RELATION_OF_KIND[mentioning_kind], set()).add(mentioning_id)


def add_mention_links(relations: dict[str, Relations], mentions: dict[str, set[str]]) -> None:
    for record_id, mentioning_ids in mentions.items():
        already_related = set().union(*relations[record_id].values()) if relations[record_id] else set()
        if mentioning_ids - already_related:
            relations[record_id][MENTIONED_IN] = mentioning_ids - already_related


def acceptance_holders(by_id: dict[str, Record]) -> dict[str, list[str]]:
    """Every task that holds each acceptance id; which holder a reply names is the API's rule, not the index's."""
    holders: dict[str, set[str]] = {}
    for task in (record for record in by_id.values() if record.kind == "task"):
        for item in text_list(task.front.get("acceptance")):
            found = ACCEPTANCE_ITEM.match(item)
            if found is not None:
                holders.setdefault(found.group(1), set()).add(task.id)
    return {acceptance_id: sorted(task_ids) for acceptance_id, task_ids in holders.items()}


def build(all_records: list[Record], answers: dict[str, AnswerNote], vocabulary: IdVocabulary, digest_days: dict[str, str] | None = None) -> MemoryIndex:
    by_id = {record.id: record for record in all_records}
    relations = field_links(by_id, answers)
    mentions = mentions_of(by_id, vocabulary)
    add_task_links(by_id, relations, mentions)
    add_mention_links(relations, mentions)
    prs = {record.id: sorted({int(number) for number in vocabulary.pr_reference.findall(searchable_text(record))}) for record in by_id.values()}
    modules = sorted({record.module for record in by_id.values() if record.kind == "task"})
    return MemoryIndex(records=by_id, relations=relations, answers=answers, prs=prs, modules=modules, vocabulary=vocabulary, acceptance=acceptance_holders(by_id), open_digest_days=digest_days or {})


def load_index(memory: Path, vocabulary: IdVocabulary, feature_dates: FeatureDates | None = None) -> MemoryIndex:
    return build(records.read_all(memory, feature_dates), records.read_answers(memory), vocabulary, open_digest_days(memory))
