"""The ordering and filtering every list shares: priorities, ticket numbers, and one engine that filters, sorts and counts a list."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict

from harness_control_plane.memory.created import created_date
from harness_control_plane.memory.records import Record
from harness_control_plane.models import FrozenModel
from harness_control_plane.views.summary import as_text

Direction = Literal["asc", "desc"]
SORT_DIRECTIONS: tuple[Direction, ...] = get_args(Direction)
ASCENDING, DESCENDING = SORT_DIRECTIONS
Priority = Literal["P0", "P1", "P2", "P3", "none"]
PRIORITY_FILTERS: tuple[Priority, ...] = get_args(Priority)
NO_PRIORITY = PRIORITY_FILTERS[-1]
PriorityChoice = Literal["", Priority]
# A query's on/off switch keeps the `1` old URLs carry; blank is off.
Switch = Literal["", "1"]
SWITCH_ON = "1"
TICKET_NUMBER = re.compile(r"^(.*?)(\d+)$")

type Predicate[ItemT] = Callable[[ItemT], bool]


def never_empty(item: object) -> bool:
    """The default of a column every item has a value in."""
    return False


class SortColumn[ItemT](BaseModel):
    """How to order items by one column; an item with no value in it goes last in both directions."""

    model_config = ConfigDict(frozen=True)

    key: Callable[[ItemT], Any]
    is_empty: Callable[[ItemT], bool] = never_empty


class SortChoice(FrozenModel):
    column: str
    direction: Direction


def ticket_key(record_id: str) -> tuple[str, int]:
    match = TICKET_NUMBER.match(record_id)
    return (match.group(1), int(match.group(2))) if match else (record_id, 0)


def oldest_first(records: Iterable[Record]) -> list[Record]:
    return sorted(records, key=lambda record: (record.recorded_at, ticket_key(record.id)))


def newest_first(records: Iterable[Record]) -> list[Record]:
    """Records written in the same second keep natural id order, as they do in every list."""
    by_natural_id = sorted(records, key=lambda record: ticket_key(record.id))
    return sorted(by_natural_id, key=lambda record: record.recorded_at, reverse=True)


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


def words_in_title(text: str) -> Predicate[Record]:
    wanted = text.lower().split()
    return lambda record: all(word in record.title.lower() for word in wanted)


class ListResult[ItemT](BaseModel):
    """The rows a list shows, and per filter the items every other filter lets through: what that filter's chips count from."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    rows: list[ItemT]
    passing_all_but: dict[str, list[ItemT]]


class ListEngine[ItemT]:
    """Filters, sorts and counts one kind of list, so a list adds a column table and a tie order instead of a sorter.

    Built at import from its query's sort values, so a value with no column, or a column no value names, stops the app at start."""

    def __init__(self, columns: Mapping[str, SortColumn[ItemT]], tie_key: Callable[[ItemT], Any], sort_values: Iterable[str]) -> None:
        drifted = set(columns).symmetric_difference(sort_values)
        if drifted:
            raise ValueError(f"a list's sort values and its columns differ in: {', '.join(sorted(drifted))}")
        self.columns = columns
        self.tie_key = tie_key

    def apply(self, items: list[ItemT], predicates: Mapping[str, Predicate[ItemT]], choice: SortChoice) -> ListResult[ItemT]:
        passing_all_but = {name: self._let_through(items, (predicate for other, predicate in predicates.items() if other != name)) for name in predicates}
        return ListResult(rows=self._sorted(self._let_through(items, predicates.values()), choice), passing_all_but=passing_all_but)

    @staticmethod
    def _let_through(items: list[ItemT], predicates: Iterable[Predicate[ItemT]]) -> list[ItemT]:
        active = list(predicates)
        return [item for item in items if all(predicate(item) for predicate in active)]

    def _sorted(self, items: list[ItemT], choice: SortChoice) -> list[ItemT]:
        """Ties go by the tie order in both directions, because the sort is stable; empty values go last in that order."""
        column = self.columns[choice.column]
        by_tie = sorted(items, key=self.tie_key)
        present = sorted((item for item in by_tie if not column.is_empty(item)), key=column.key, reverse=choice.direction == DESCENDING)
        return present + [item for item in by_tie if column.is_empty(item)]
