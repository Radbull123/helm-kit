"""The "Waiting for you" view: the snapshot's queue filtered, ordered and counted, with the opened item's record beside it."""

from __future__ import annotations

from typing import Annotated, Literal, get_args

from pydantic import BeforeValidator, Field

from harness_control_plane.models import FrozenModel, Lenient, ListQuery
from harness_control_plane.snapshot import Snapshot
from harness_control_plane.views.lists import (
    ASCENDING,
    DESCENDING,
    PRIORITY_FILTERS,
    ListEngine,
    Predicate,
    PriorityChoice,
    SortChoice,
    SortColumn,
    priority_group,
    ticket_key,
)
from harness_control_plane.views.queue import VERDICT_TYPES, WAITING_TYPES, WaitingItem, WaitingType
from harness_control_plane.views.record import RecordView, record_view

WaitingOrder = Literal["priority", "oldest", "newest"]
DEFAULT_ORDER: WaitingOrder = "priority"
NEWEST_FIRST: WaitingOrder = "newest"


class WaitingView(FrozenModel):
    types: list[str] = Field(default_factory=lambda: list(WAITING_TYPES))
    chosen: list[str]
    counts: dict[str, int]
    items: list[WaitingItem]
    module: str = ""
    priority: str = ""
    order: str = DEFAULT_ORDER
    open_id: str = ""
    previous_id: str = ""
    next_id: str = ""
    module_counts: dict[str, int] = Field(default_factory=dict)
    priority_counts: dict[str, int] = Field(default_factory=dict)
    open_record: RecordView | None = None


def known_types(asked: object) -> list[WaitingType]:
    """The known types asked for, in precedence order; an unknown one is dropped. One `type` arrives as a string, several as a list."""
    wanted = {asked} if isinstance(asked, str) else set(asked)
    return [waiting_type for waiting_type in WAITING_TYPES if waiting_type in wanted]


class WaitingQuery(ListQuery):
    types: Annotated[list[WaitingType], BeforeValidator(known_types)] = Field(default_factory=list, alias="type")
    module: str = ""
    priority: Lenient[PriorityChoice] = ""
    order: Lenient[WaitingOrder] = DEFAULT_ORDER
    open_id: str = Field("", alias="open")


def priority_of(item: WaitingItem) -> str:
    return priority_group(item.priority)


BY_CREATED_DAY: SortColumn[WaitingItem] = SortColumn(key=lambda item: item.created, is_empty=lambda item: not item.created)

# Priority order is P0 to P3, none last, then oldest; the dated orders put items without a day last; ties go by id.
WAITING_COLUMNS: dict[WaitingOrder, SortColumn[WaitingItem]] = {
    DEFAULT_ORDER: SortColumn(key=lambda item: (PRIORITY_FILTERS.index(priority_of(item)), not item.created, item.created, ticket_key(item.id))),
    "oldest": BY_CREATED_DAY,
    NEWEST_FIRST: BY_CREATED_DAY,
}
WAITING_ENGINE: ListEngine[WaitingItem] = ListEngine(WAITING_COLUMNS, tie_key=lambda item: ticket_key(item.id), sort_values=get_args(WaitingOrder))
WAITING_ORDERS: tuple[WaitingOrder, ...] = tuple(WAITING_COLUMNS)


def opened_position(shown: list[WaitingItem], open_id: str) -> int | None:
    """The row `open` names: an item's own id, or the decision a verdict item binds to."""
    for position, item in enumerate(shown):
        if open_id and (item.id == open_id or (item.type in VERDICT_TYPES and item.bound_id == open_id)):
            return position
    return None


def neighbour_id(shown: list[WaitingItem], position: int) -> str:
    return shown[position].id if 0 <= position < len(shown) else ""


def waiting_view(snapshot: Snapshot, query: WaitingQuery) -> WaitingView:
    """Type counts cover every type even when the list is filtered; module and priority counts are what each chip would give. A module the queue does not list is no module filter."""
    every_item = snapshot.waiting
    counts = {waiting_type: sum(1 for item in every_item if item.type == waiting_type) for waiting_type in WAITING_TYPES}
    modules = sorted({item.module for item in every_item if item.module})
    module = query.module if query.module in modules else ""
    chosen = query.types
    predicates: dict[str, Predicate[WaitingItem]] = {
        "type": lambda item: not chosen or item.type in chosen,
        "module": lambda item: not module or item.module == module,
        "priority": lambda item: not query.priority or priority_of(item) == query.priority,
    }
    listed = WAITING_ENGINE.apply(every_item, predicates, SortChoice(column=query.order, direction=DESCENDING if query.order == NEWEST_FIRST else ASCENDING))
    shown = listed.rows
    position = opened_position(shown, query.open_id)
    opened = shown[position] if position is not None else (shown[0] if shown else None)
    return WaitingView(
        chosen=chosen, counts=counts, items=shown, module=module, priority=query.priority, order=query.order,
        open_id="" if position is None else shown[position].id,
        previous_id="" if position is None else neighbour_id(shown, position - 1),
        next_id="" if position is None else neighbour_id(shown, position + 1),
        module_counts={name: sum(1 for item in listed.passing_all_but["module"] if item.module == name) for name in modules},
        priority_counts={name: sum(1 for item in listed.passing_all_but["priority"] if priority_of(item) == name) for name in PRIORITY_FILTERS},
        open_record=record_view(snapshot, opened.id) if opened is not None else None,
    )
