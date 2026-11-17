"""Questions and Decisions as sortable, filterable lists: the query's values are honoured when known and dropped when not."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, NamedTuple

from harness_control_plane.memory.created import created_date
from harness_control_plane.memory.graph import MemoryIndex
from harness_control_plane.memory.records import Record
from harness_control_plane.models import FrozenModel
from harness_control_plane.screens.views import (
    ACTIVE_STATUS,
    DECISIONS_LIMIT,
    DEFAULT_QUESTION_STATE,
    NO_PRIORITY,
    PENDING_REVIEW,
    PRIORITY_FILTERS,
    QUESTION_STATES,
    RELATED_TITLE_LIMIT,
    REPLACED_STATUSES,
    SORT_DIRECTIONS,
    DecisionsView,
    QuestionRow,
    QuestionsView,
    as_text,
    created_day_of,
    decision_row,
    is_open_question,
    optional_tokens,
    priority_group,
    ticket_key,
)

ASCENDING, DESCENDING = SORT_DIRECTIONS
DEFAULT_QUESTION_SORT = "priority"
DEFAULT_DECISION_SORT = "created"
BLOCKING_ON = "yes"
DECISION_LIMIT_ALL = "all"
DECISION_STATUS_GROUPS = ("waiting", "active", "replaced")
OWNER_DECISION_PREFIX = "D-T-"
DECISION_AUTHORS = ("owner", "product", "lead", "default", "inferred")

Predicate = Callable[[Record], bool]


class QuestionAsk(FrozenModel):
    module: str = ""
    state: str = ""
    priority: str = ""
    blocking: bool = False
    q: str = ""
    sort: str = ""
    direction: str = ""


class DecisionAsk(FrozenModel):
    status: str = ""
    by: str = ""
    q: str = ""
    sort: str = ""
    direction: str = ""
    limit: str = ""


class SortColumn(NamedTuple):
    """How to order records by one column; a record with no value in it goes last in both directions."""

    key: Callable[[Record], Any]
    is_empty: Predicate = lambda record: False


class SortChoice(NamedTuple):
    column: str
    direction: str


def front_text(record: Record, name: str) -> str:
    value = record.front.get(name)
    return "" if value in (None, "", [], {}) else as_text(value)


def is_blocking(record: Record) -> bool:
    return record.front.get("blocking") == "true"


def lowered_title(record: Record) -> str:
    return record.title.lower()


def decision_author(record: Record) -> str:
    return author_group(front_text(record, "decided_by"), front_text(record, "id"))


def author_group(decided_by: str, decision_id: str = "") -> str:
    """Which bucket a decision falls in. The owner is named by the record's own prefix rather than by a person's
    name: STANDARD section 4 gives `D-T` to the owner and `D-P` to a product person, so the bucket stays right in
    a project whose owner is not the one who wrote this file."""
    if decision_id.startswith(OWNER_DECISION_PREFIX):
        return "owner"
    if decided_by.startswith("human:"):
        return "product"
    if decided_by.startswith("default:"):
        return "default"
    if decided_by.startswith("inferred:"):
        return "inferred"
    return "lead"


def decision_status_group(record: Record) -> str:
    if record.status == PENDING_REVIEW:
        return "waiting"
    if record.status == ACTIVE_STATUS:
        return "active"
    return "replaced" if record.status in REPLACED_STATUSES else "other"


QUESTION_COLUMNS: dict[str, SortColumn] = {
    "id": SortColumn(lambda record: ticket_key(record.id)),
    "status": SortColumn(lambda record: record.status),
    "created": SortColumn(created_day_of, lambda record: not created_day_of(record)),
    "priority": SortColumn(lambda record: PRIORITY_FILTERS.index(priority_group(record.front.get("priority"))),
                           lambda record: priority_group(record.front.get("priority")) == NO_PRIORITY),
    "blocking": SortColumn(lambda record: not is_blocking(record)),
    "module": SortColumn(lambda record: record.module),
    "task": SortColumn(lambda record: ticket_key(front_text(record, "feature")), lambda record: not front_text(record, "feature")),
    "title": SortColumn(lowered_title),
}
DECISION_COLUMNS: dict[str, SortColumn] = {
    "id": SortColumn(lambda record: ticket_key(record.id)),
    "status": SortColumn(lambda record: record.status),
    "created": SortColumn(lambda record: (created_day_of(record), record.recorded_at), lambda record: not created_day_of(record)),
    "by": SortColumn(lambda record: front_text(record, "decided_by").lower(), lambda record: not front_text(record, "decided_by")),
    "question": SortColumn(lambda record: ticket_key(front_text(record, "question")), lambda record: not front_text(record, "question")),
    "title": SortColumn(lowered_title),
}


def chosen_sort(columns: dict[str, SortColumn], asked_sort: str, asked_direction: str, default: SortChoice) -> SortChoice:
    """A known column with a known direction (ascending when missing or unknown); any other sort is the default order."""
    if asked_sort not in columns:
        return default
    return SortChoice(asked_sort, asked_direction if asked_direction in SORT_DIRECTIONS else ASCENDING)


def sort_records(records: list[Record], column: SortColumn, direction: str) -> list[Record]:
    """Ties go by natural id, in both directions, because the sort is stable."""
    by_id = sorted(records, key=lambda record: ticket_key(record.id))
    present = sorted((record for record in by_id if not column.is_empty(record)), key=column.key, reverse=direction == DESCENDING)
    return present + [record for record in by_id if column.is_empty(record)]


def matching(records: list[Record], predicates: dict[str, Predicate], skip: str = "") -> list[Record]:
    """The records every filter but `skip` lets through: what a chip of the skipped filter counts from."""
    active = [predicate for name, predicate in predicates.items() if name != skip]
    return [record for record in records if all(predicate(record) for predicate in active)]


def words_in_title(text: str) -> Predicate:
    wanted = text.lower().split()
    return lambda record: all(word in record.title.lower() for word in wanted)


def question_row(index: MemoryIndex, item: Record) -> QuestionRow:
    return QuestionRow(id=item.id, kind=item.kind, status=item.status, title=item.title[:RELATED_TITLE_LIMIT], module=item.module, priority=item.front.get("priority"),
                       blocking=is_blocking(item), task=optional_tokens(index, item.front.get("feature")), created=created_date(item.created_at))


def questions(index: MemoryIndex, asked: QuestionAsk) -> QuestionsView:
    every_question = [item for item in index.records.values() if item.kind == "question"]
    modules = sorted({*index.modules, *(item.module for item in every_question if item.module)})
    state = asked.state if asked.state in QUESTION_STATES else DEFAULT_QUESTION_STATE
    module = asked.module if asked.module in modules else ""
    priority = asked.priority if asked.priority in PRIORITY_FILTERS else ""
    text = asked.q.strip()
    predicates: dict[str, Predicate] = {
        "state": lambda item: state == "all" or is_open_question(item),
        "module": lambda item: not module or item.module == module,
        "priority": lambda item: not priority or priority_group(item.front.get("priority")) == priority,
        "blocking": lambda item: not asked.blocking or is_blocking(item),
        "words": words_in_title(text),
    }
    sort = chosen_sort(QUESTION_COLUMNS, asked.sort, asked.direction, SortChoice(DEFAULT_QUESTION_SORT, ASCENDING))
    chosen = sort_records(matching(every_question, predicates), QUESTION_COLUMNS[sort.column], sort.direction)
    without_state, without_module, without_priority, without_blocking = (matching(every_question, predicates, skip) for skip in ("state", "module", "priority", "blocking"))
    return QuestionsView(
        module=module, state=state, rows=[question_row(index, item) for item in chosen], priority=priority, blocking=asked.blocking, q=text, sort=sort.column, direction=sort.direction,
        state_counts={"open": sum(1 for item in without_state if is_open_question(item)), "all": len(without_state)},
        module_counts={name: sum(1 for item in without_module if item.module == name) for name in modules},
        priority_counts={name: sum(1 for item in without_priority if priority_group(item.front.get("priority")) == name) for name in PRIORITY_FILTERS},
        blocking_counts={"any": len(without_blocking), BLOCKING_ON: sum(1 for item in without_blocking if is_blocking(item))},
    )


def decisions(index: MemoryIndex, asked: DecisionAsk) -> DecisionsView:
    every_decision = [item for item in index.records.values() if item.kind == "decision"]
    status = asked.status if asked.status in DECISION_STATUS_GROUPS else "all"
    author = asked.by if asked.by in DECISION_AUTHORS else ""
    text = asked.q.strip()
    predicates: dict[str, Predicate] = {
        "status": lambda item: status == "all" or decision_status_group(item) == status,
        "by": lambda item: not author or decision_author(item) == author,
        "words": words_in_title(text),
    }
    sort = chosen_sort(DECISION_COLUMNS, asked.sort, asked.direction, SortChoice(DEFAULT_DECISION_SORT, DESCENDING))
    chosen = sort_records(matching(every_decision, predicates), DECISION_COLUMNS[sort.column], sort.direction)
    shows_all = asked.limit == DECISION_LIMIT_ALL
    without_status, without_author = matching(every_decision, predicates, "status"), matching(every_decision, predicates, "by")
    waiting = sorted((item for item in every_decision if item.status == PENDING_REVIEW), key=lambda item: (item.recorded_at, item.id))
    return DecisionsView(
        rows=[decision_row(index, item) for item in (chosen if shows_all else chosen[:DECISIONS_LIMIT])], waiting=[decision_row(index, item) for item in waiting],
        status=status, by=author, q=text, sort=sort.column, direction=sort.direction, limit=DECISION_LIMIT_ALL if shows_all else "", matched=len(chosen),
        status_counts={**{group: sum(1 for item in without_status if decision_status_group(item) == group) for group in DECISION_STATUS_GROUPS}, "all": len(without_status)},
        by_counts={name: sum(1 for item in without_author if decision_author(item) == name) for name in DECISION_AUTHORS},
    )
