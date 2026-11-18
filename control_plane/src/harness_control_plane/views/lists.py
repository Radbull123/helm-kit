"""The ordering and filtering every list shares: priorities, ticket numbers, sort columns and the filters a chip counts from."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict

from harness_control_plane.memory.created import created_date
from harness_control_plane.memory.records import Record
from harness_control_plane.models import FrozenModel
from harness_control_plane.views.summary import as_text

Direction = Literal["asc", "desc"]
SORT_DIRECTIONS: tuple[Direction, ...] = get_args(Direction)
ASCENDING, DESCENDING = SORT_DIRECTIONS
NO_PRIORITY = "none"
PRIORITY_FILTERS = ("P0", "P1", "P2", "P3", NO_PRIORITY)
TICKET_NUMBER = re.compile(r"^(.*?)(\d+)$")

Predicate = Callable[[Record], bool]


def never_empty(record: object) -> bool:
    """The default of a column every record has a value in."""
    return False


class SortColumn(BaseModel):
    """How to order records by one column; a record with no value in it goes last in both directions."""

    model_config = ConfigDict(frozen=True)

    key: Callable[[Record], Any]
    is_empty: Callable[[Record], bool] = never_empty


class SortChoice(FrozenModel):
    column: str
    direction: Direction


def ticket_key(record_id: str) -> tuple[str, int]:
    match = TICKET_NUMBER.match(record_id)
    return (match.group(1), int(match.group(2))) if match else (record_id, 0)


def priority_rank(priority: Any) -> tuple[int, int, str]:
    """Numbers first in numeric order (0 included), then text priorities such as P2, then none."""
    if isinstance(priority, int) and not isinstance(priority, bool):
        return (0, priority, "")
    if priority not in (None, ""):
        return (1, 0, str(priority))
    return (2, 0, "")


def priority_group(priority: Any) -> str:
    """P0 to P3 as written; anything else, including no priority, is `none`."""
    written = str(priority or "")
    return written if written in PRIORITY_FILTERS else NO_PRIORITY


def created_day_of(record: Record) -> str:
    return created_date(record.created_at)


def front_text(record: Record, name: str) -> str:
    value = record.front.get(name)
    return "" if value in (None, "", [], {}) else as_text(value)


def lowered_title(record: Record) -> str:
    return record.title.lower()


def words_in_title(text: str) -> Predicate:
    wanted = text.lower().split()
    return lambda record: all(word in record.title.lower() for word in wanted)


def chosen_sort(columns: dict[str, SortColumn], asked_sort: str, asked_direction: str, default: SortChoice) -> SortChoice:
    """A known column with a known direction (ascending when missing or unknown); any other sort is the default order."""
    if asked_sort not in columns:
        return default
    return SortChoice(column=asked_sort, direction=asked_direction if asked_direction in SORT_DIRECTIONS else ASCENDING)


def sort_records(records: list[Record], column: SortColumn, direction: str) -> list[Record]:
    """Ties go by natural id, in both directions, because the sort is stable."""
    by_id = sorted(records, key=lambda record: ticket_key(record.id))
    present = sorted((record for record in by_id if not column.is_empty(record)), key=column.key, reverse=direction == DESCENDING)
    return present + [record for record in by_id if column.is_empty(record)]


def matching(records: list[Record], predicates: dict[str, Predicate], skip: str = "") -> list[Record]:
    """The records every filter but `skip` lets through: what a chip of the skipped filter counts from."""
    active = [predicate for name, predicate in predicates.items() if name != skip]
    return [record for record in records if all(predicate(record) for predicate in active)]
