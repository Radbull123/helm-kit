"""Orders a list's records by one column, the one sort every list uses: the API's collections and the old pages."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from harness_control_plane.api.record_keys import (NO_PRIORITY, PRIORITY_FILTERS, Predicate, created_day, front_text,
                                                   is_blocking, priority_group, ticket_key)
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
