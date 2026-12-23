"""Builds the MemoryIndex: every record plus the relations between them (task, question, answer, decision, mentions)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from harness_control_plane.memory import records
from harness_control_plane.memory.created import FirstCommits
from harness_control_plane.memory.digests import open_digest_days
from harness_control_plane.services.memory_port import (MENTIONED_IN, RELATION_OF_KIND, SETTLING_KIND, AnswerNote, MemoryIndex, Record,
                                                        Relations, text_list)
from harness_control_plane.settings import IdVocabulary

# Who wrote a record and from where, not what it says: main never related records through them.
PROVENANCE_KEYS = frozenset({"source", "recorded_by"})
# A task's acceptance item as the harness writes it: its id, a colon and a space, then its text.
ACCEPTANCE_ITEM = re.compile(r"^(AC-[^\s:]+): ")
# STANDARD 6.13: an action is written `requested`, then settled by a new action record whose outcome_of names it.
REQUESTED = "requested"
# An uncertain outcome is open too: the harness lets a later outcome name it.
OPEN_STATUSES = frozenset({REQUESTED, "uncertain"})
OUTCOME_OF = "outcome_of"


def searchable_text(record: Record) -> str:
    said = {key: value for key, value in record.front.items() if key not in PROVENANCE_KEYS}
    return "\n".join([record.title, json.dumps(said, default=str), *(section.text for section in record.sections)])


def settled(by_id: dict[str, Record]) -> dict[str, Record]:
    """Gives each open action (requested, or an uncertain outcome) the status and id of the last outcome its chain reaches, so every reply decides it once.

    A chain is followed through outcome_of links to its end. The last outcome in memory's order settles a record two outcomes name; a list, a null,
    an unknown id, a record's own id and an outcome with no status settle nothing.
    """
    outcomes: dict[str, Record] = {}
    for record in by_id.values():
        target_id = record.front.get(OUTCOME_OF)
        if record.kind == SETTLING_KIND and isinstance(target_id, str) and target_id != record.id:
            outcomes[target_id] = record

    def last_outcome(record: Record) -> Record | None:
        reached = {record.id}
        current = record
        while (following := outcomes.get(current.id)) is not None and following.id not in reached:
            reached.add(following.id)
            current = following
        return None if current is record else current

    def settle(record: Record) -> Record:
        if record.kind != SETTLING_KIND or record.status not in OPEN_STATUSES:
            return record
        outcome = last_outcome(record)
        if outcome is None or not outcome.status:
            return record
        return record.model_copy(update={"status": outcome.status, "settled_by": outcome.id})

    return {record_id: settle(record) for record_id, record in by_id.items()}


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
    by_id = settled({record.id: record for record in all_records})
    relations = field_links(by_id, answers)
    mentions = mentions_of(by_id, vocabulary)
    add_task_links(by_id, relations, mentions)
    add_mention_links(relations, mentions)
    prs = {record.id: sorted({int(number) for number in vocabulary.pr_reference.findall(searchable_text(record))}) for record in by_id.values()}
    modules = sorted({record.module for record in by_id.values() if record.kind == "task"})
    return MemoryIndex(records=by_id, relations=relations, answers=answers, prs=prs, modules=modules, vocabulary=vocabulary, acceptance=acceptance_holders(by_id), open_digest_days=digest_days or {})


def load_index(memory: Path, vocabulary: IdVocabulary, first_commits: FirstCommits | None = None) -> MemoryIndex:
    return build(records.read_all(memory, first_commits), records.read_answers(memory), vocabulary, open_digest_days(memory))
