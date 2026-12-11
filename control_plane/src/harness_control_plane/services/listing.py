"""Picks and orders the records a collection query keeps: every filter the query sets, then its sort, then its limit."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

from harness_control_plane.api.queries import DESCENDING_MARK, NO_PRIORITY
from harness_control_plane.models import FrozenModel
from harness_control_plane.services.memory_port import Record
from harness_control_plane.services.record_keys import (Predicate, author_group, created_day, front_text, is_blocking,
                                                        is_retired, iteration_text, label_words, priority_group,
                                                        priority_group_rank, priority_rank, ticket_key, words_in_title)

SORT_DIRECTIONS = ("asc", "desc")
ASCENDING, DESCENDING = SORT_DIRECTIONS
SORT_FIELD, LIMIT_FIELD = "sort", "limit"


class Listable(Protocol):
    """What the engine needs of an item, an id to break ties by: a record has one, and so has a waiting entry."""

    @property
    def id(self) -> str: ...


def never_empty(item: object) -> bool:
    return False


class SortColumn(FrozenModel):
    """How to order items by one column; an item with no value in it goes last in both directions."""

    key: Callable[[Any], Any]
    is_empty: Callable[[Any], bool] = never_empty


def lowered_title(record: Record) -> str:
    return record.title.lower()


BY_NATURAL_ID = SortColumn(key=lambda record: ticket_key(record.id))
BY_CREATED_DAY = SortColumn(key=created_day, is_empty=lambda record: not created_day(record))
QUESTION_COLUMNS: dict[str, SortColumn] = {
    "id": BY_NATURAL_ID,
    "status": SortColumn(key=lambda record: record.status),
    "created": BY_CREATED_DAY,
    "priority": SortColumn(key=lambda record: priority_group_rank(record.front.get("priority")),
                           is_empty=lambda record: priority_group(record.front.get("priority")) == NO_PRIORITY),
    "blocking": SortColumn(key=lambda record: not is_blocking(record)),
    "module": SortColumn(key=lambda record: record.module),
    "task": SortColumn(key=lambda record: ticket_key(front_text(record, "feature")),
                       is_empty=lambda record: not front_text(record, "feature")),
    "title": SortColumn(key=lowered_title),
}
TASK_COLUMNS: dict[str, SortColumn] = {
    "priority": SortColumn(key=lambda record: priority_rank(record.front.get("priority"))),
    "created": BY_CREATED_DAY,
    "id": BY_NATURAL_ID,
}
DECISION_COLUMNS: dict[str, SortColumn] = {
    "id": BY_NATURAL_ID,
    "status": SortColumn(key=lambda record: record.status),
    "created": SortColumn(key=lambda record: (created_day(record), record.recorded_at),
                          is_empty=lambda record: not created_day(record)),
    "by": SortColumn(key=lambda record: front_text(record, "decided_by").lower(),
                     is_empty=lambda record: not front_text(record, "decided_by")),
    "question": SortColumn(key=lambda record: ticket_key(front_text(record, "question")),
                           is_empty=lambda record: not front_text(record, "question")),
    "title": SortColumn(key=lowered_title),
}


def sort_records[Item: Listable](records: list[Item], column: SortColumn, direction: str) -> list[Item]:
    """Ties go by natural id, in both directions, because the sort is stable."""
    by_id = sorted(records, key=lambda record: ticket_key(record.id))
    present = sorted((record for record in by_id if not column.is_empty(record)), key=column.key, reverse=direction == DESCENDING)
    return present + [record for record in by_id if column.is_empty(record)]


FilterRule = Callable[[Any], Callable[[Any], bool]]
# Query fields that pick no records, so they need no filter rule: the sort orders what the filters kept, the limit cuts it.
UNFILTERED_QUERY_FIELDS: frozenset[str] = frozenset({SORT_FIELD, LIMIT_FIELD})


class ListingRules(FrozenModel):
    """What one collection's query fields mean: a filter rule per field, a column per sort key."""

    filters: dict[str, FilterRule] = {}
    sorts: dict[str, SortColumn] = {}


def module_is(module: str) -> Predicate:
    return lambda record: record.module == module


def status_in(statuses: list[str]) -> Predicate:
    return lambda record: record.status in statuses


def iteration_is(iteration: str) -> Predicate:
    return lambda record: iteration_text(record.front.get("iteration")) == iteration


def retired_kept(retired: bool) -> Predicate:
    """`retired=false`, the default, leaves out every record carrying a retired mark; `true` keeps them as well."""
    return lambda record: retired or not is_retired(record)


def priority_is(group: str) -> Predicate:
    return lambda record: priority_group(record.front.get("priority")) == group


def blocking_is(blocking: bool) -> Predicate:
    return lambda record: is_blocking(record) == blocking


def decided_by(group: str) -> Predicate:
    return lambda record: author_group(front_text(record, "decided_by"), record.id) == group


def carries_label(label: str) -> Predicate:
    return lambda record: label in label_words(record)


def id_in(ids: list[str]) -> Predicate:
    return lambda record: record.id in ids


TASK_RULES = ListingRules(filters={"module": module_is, "status": status_in, "iteration": iteration_is, "retired": retired_kept,
                                  "label": carries_label},
                          sorts=TASK_COLUMNS)
QUESTION_RULES = ListingRules(filters={"module": module_is, "status": status_in, "priority": priority_is,
                                       "blocking": blocking_is, "q": words_in_title, "retired": retired_kept,
                                       "label": carries_label}, sorts=QUESTION_COLUMNS)
DECISION_RULES = ListingRules(filters={"status": status_in, "by": decided_by, "q": words_in_title, "retired": retired_kept,
                                        "label": carries_label}, sorts=DECISION_COLUMNS)
RECORD_RULES = ListingRules(filters={"id": id_in, "q": words_in_title, "retired": retired_kept})
NO_RULES = ListingRules()


def listed[Item: Listable](records: list[Item], query: FrozenModel, rules: ListingRules) -> list[Item]:
    """Filter, then order, then cut: the records every field the query sets lets through, in its sort's order, at most
    `limit` of them; an empty list parameter sets nothing, and no sort keeps memory's order."""
    asked = query.model_dump(exclude_none=True)
    predicates = [rules.filters[name](value) for name, value in asked.items()
                  if name not in UNFILTERED_QUERY_FIELDS and value != []]
    kept = [record for record in records if all(predicate(record) for predicate in predicates)]
    sort, limit = asked.get(SORT_FIELD), asked.get(LIMIT_FIELD)
    if sort is not None:
        direction = DESCENDING if sort.startswith(DESCENDING_MARK) else ASCENDING
        kept = sort_records(kept, rules.sorts[sort.removeprefix(DESCENDING_MARK)], direction)
    return kept if limit is None else kept[:limit]
