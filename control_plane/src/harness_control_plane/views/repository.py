"""The record questions every view asks, answered in one place, so no builder walks the index itself."""

from __future__ import annotations

from pydantic import PrivateAttr

from harness_control_plane.memory.graph import MemoryIndex, RelationName, Relations
from harness_control_plane.memory.records import AnswerNote, Kind, Record
from harness_control_plane.models import FrozenModel
from harness_control_plane.views import tokens
from harness_control_plane.views.tokens import Token

OPEN_QUESTION_STATES = frozenset({"open", "partial"})
PENDING_REVIEW = "pending-review"
ACTIVE_STATUS = "active"
REPLACED_STATUSES = ("superseded", "revoked")
PR_SOURCES_OF_A_TASK = ("actions", "evidence")


def is_open_question(record: Record) -> bool:
    return record.kind == "question" and record.status in OPEN_QUESTION_STATES


def newest_first(records: list[Record]) -> list[Record]:
    return sorted(records, key=lambda record: (record.recorded_at, record.id), reverse=True)


class RecordRepository(FrozenModel):
    """Built by `of(index)`; the index stays private, so a view reaches records only through these methods."""

    _index: MemoryIndex = PrivateAttr()

    @classmethod
    def of(cls, index: MemoryIndex) -> RecordRepository:
        repository = cls()
        repository._index = index
        return repository

    @property
    def modules(self) -> list[str]:
        return self._index.modules

    def get(self, record_id: str) -> Record | None:
        return self._index.records.get(record_id)

    def all_records(self) -> list[Record]:
        return list(self._index.records.values())

    def of_kind(self, kind: Kind) -> list[Record]:
        return [record for record in self.all_records() if record.kind == kind]

    def tasks_of(self, module: str) -> list[Record]:
        return [record for record in self.of_kind("task") if record.module == module]

    def open_questions(self, module: str) -> list[Record]:
        return [record for record in self.all_records() if is_open_question(record) and record.module == module]

    def related(self, record_id: str) -> Relations:
        return self._index.relations[record_id]

    def related_records(self, record_id: str, relation: RelationName) -> list[Record]:
        """The index relates only records it holds, so a linked id it lacks is a broken index and raises."""
        return [self._index.records[linked_id] for linked_id in self.related(record_id).get(relation, set())]

    def prs_of(self, record: Record) -> list[int]:
        """A record's own PRs; a task also has those of its actions and evidence."""
        pr_numbers = set(self._index.prs.get(record.id, []))
        if record.kind == "task":
            for relation in PR_SOURCES_OF_A_TASK:
                for linked_id in self.related(record.id).get(relation, set()):
                    pr_numbers.update(self._index.prs.get(linked_id, []))
        return sorted(pr_numbers)

    def answer_to(self, question_id: str) -> AnswerNote | None:
        return self._index.answers.get(question_id)

    def open_digest_day(self, decision_id: str) -> str:
        return self._index.open_digest_days.get(decision_id, "")

    def tokens(self, text: str) -> list[Token]:
        return tokens.split(self._index, text)
