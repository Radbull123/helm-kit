"""Picks and orders the records a collection query keeps: every filter the query sets, then its sort, then its limit; the old
pages use its sort too."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from harness_control_plane.api.record_keys import (NO_PRIORITY, PRIORITY_FILTERS, Predicate, author_group, created_day,
                                                   front_text, is_blocking, is_retired, iteration_text, priority_group,
                                                   ticket_key, words_in_title)
from harness_control_plane.memory.records import Record
from harness_control_plane.models import FrozenModel

SORT_DIRECTIONS = ("asc", "desc")
ASCENDING, DESCENDING = SORT_DIRECTIONS


def never_empty(record: Record) -> bool:
    return False


class SortColumn(FrozenModel):
    """How to order records by one column; a record with no value in it goes last in both directions."""

    key: Callable[[Record], Any]
    is_empty: Predicate = never_empty


def lowered_title(record: Record) -> str:
    return record.title.lower()


QUESTION_COLUMNS: dict[str, SortColumn] = {
    "id": SortColumn(key=lambda record: ticket_key(record.id)),
    "status": SortColumn(key=lambda record: record.status),
    "created": SortColumn(key=created_day, is_empty=lambda record: not created_day(record)),
    "priority": SortColumn(key=lambda record: PRIORITY_FILTERS.index(priority_group(record.front.get("priority"))),
                           is_empty=lambda record: priority_group(record.front.get("priority")) == NO_PRIORITY),
    "blocking": SortColumn(key=lambda record: not is_blocking(record)),
    "module": SortColumn(key=lambda record: record.module),
    "task": SortColumn(key=lambda record: ticket_key(front_text(record, "feature")),
                       is_empty=lambda record: not front_text(record, "feature")),
    "title": SortColumn(key=lowered_title),
}
DECISION_COLUMNS: dict[str, SortColumn] = {
    "id": SortColumn(key=lambda record: ticket_key(record.id)),
    "status": SortColumn(key=lambda record: record.status),
    "created": SortColumn(key=lambda record: (created_day(record), record.recorded_at),
                          is_empty=lambda record: not created_day(record)),
    "by": SortColumn(key=lambda record: front_text(record, "decided_by").lower(),
                     is_empty=lambda record: not front_text(record, "decided_by")),
    "question": SortColumn(key=lambda record: ticket_key(front_text(record, "question")),
                           is_empty=lambda record: not front_text(record, "question")),
    "title": SortColumn(key=lowered_title),
}


def sort_records(records: list[Record], column: SortColumn, direction: str) -> list[Record]:
    """Ties go by natural id, in both directions, because the sort is stable."""
    by_id = sorted(records, key=lambda record: ticket_key(record.id))
    present = sorted((record for record in by_id if not column.is_empty(record)), key=column.key, reverse=direction == DESCENDING)
    return present + [record for record in by_id if column.is_empty(record)]


FilterRule = Callable[[Any], Predicate]
# Query fields that pick no records, so they need no filter rule; empty today, and the sort and limit fields join it.
UNFILTERED_QUERY_FIELDS: frozenset[str] = frozenset()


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


def retired_is(retired: bool) -> Predicate:
    return lambda record: is_retired(record) == retired


def priority_is(group: str) -> Predicate:
    return lambda record: priority_group(record.front.get("priority")) == group


def blocking_is(blocking: bool) -> Predicate:
    return lambda record: is_blocking(record) == blocking


def decided_by(group: str) -> Predicate:
    return lambda record: author_group(front_text(record, "decided_by"), record.id) == group


def id_in(ids: list[str]) -> Predicate:
    return lambda record: record.id in ids


TASK_RULES = ListingRules(filters={"module": module_is, "status": status_in, "iteration": iteration_is, "retired": retired_is})
QUESTION_RULES = ListingRules(filters={"module": module_is, "status": status_in, "priority": priority_is,
                                       "blocking": blocking_is, "q": words_in_title})
DECISION_RULES = ListingRules(filters={"status": status_in, "by": decided_by, "q": words_in_title})
RECORD_RULES = ListingRules(filters={"id": id_in, "q": words_in_title})
NO_RULES = ListingRules()


def listed(records: list[Record], query: FrozenModel, rules: ListingRules) -> list[Record]:
    """The records every field the query sets lets through; an empty list parameter sets nothing."""
    asked = query.model_dump(exclude_none=True)
    predicates = [rules.filters[name](value) for name, value in asked.items() if value != []]
    return [record for record in records if all(predicate(record) for predicate in predicates)]
