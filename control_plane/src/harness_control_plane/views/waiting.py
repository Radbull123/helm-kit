"""The "Waiting for you" view: the snapshot's queue filtered, ordered and counted, with the opened item's record beside it."""

from __future__ import annotations

from collections.abc import Iterable

from pydantic import Field

from harness_control_plane.models import FrozenModel
from harness_control_plane.snapshot import Snapshot
from harness_control_plane.views.lists import ASCENDING, DESCENDING, PRIORITY_FILTERS, ListEngine, SortChoice, SortColumn, priority_group
from harness_control_plane.views.queue import VERDICT_TYPES, WAITING_TYPES, WaitingItem
from harness_control_plane.views.record import RecordView, record_view

WAITING_ORDERS = ("priority", "oldest", "newest")
DEFAULT_ORDER = WAITING_ORDERS[0]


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


class WaitingAsk(FrozenModel):
    """What the request asked for besides the types, as typed: `waiting_view` drops any value it does not know."""

    module: str = ""
    priority: str = ""
    order: str = ""
    open_id: str = ""


def chosen_types(asked: Iterable[str]) -> list[str]:
    """The known types asked for, in precedence order; an unknown value is dropped, as the board drops unknown filters."""
    wanted = set(asked)
    return [waiting_type for waiting_type in WAITING_TYPES if waiting_type in wanted]


def priority_of(item: WaitingItem) -> str:
    return priority_group(item.priority)


BY_CREATED_DAY: SortColumn[WaitingItem] = SortColumn(key=lambda item: item.created, is_empty=lambda item: not item.created)

# Priority order is P0 to P3, none last, then oldest; the dated orders put items without a day last; ties go by id.
WAITING_ENGINE: ListEngine[WaitingItem] = ListEngine(
    columns={
        "priority": SortColumn(key=lambda item: (PRIORITY_FILTERS.index(priority_of(item)), not item.created, item.created, item.id)),
        "oldest": BY_CREATED_DAY,
        "newest": BY_CREATED_DAY,
    },
    tie_key=lambda item: item.id,
)


def opened_position(shown: list[WaitingItem], open_id: str) -> int | None:
    """The row `open` names: an item's own id, or the decision a verdict item binds to."""
    for position, item in enumerate(shown):
        if open_id and (item.id == open_id or (item.type in VERDICT_TYPES and item.bound_id == open_id)):
            return position
    return None


def neighbour_id(shown: list[WaitingItem], position: int) -> str:
    return shown[position].id if 0 <= position < len(shown) else ""


def waiting_view(snapshot: Snapshot, chosen: list[str], asked: WaitingAsk) -> WaitingView:
    """Type counts cover every type even when the list is filtered; module and priority counts are what each chip would give."""
    every_item = snapshot.waiting
    counts = {waiting_type: sum(1 for item in every_item if item.type == waiting_type) for waiting_type in WAITING_TYPES}
    modules = sorted({item.module for item in every_item if item.module})
    module = asked.module if asked.module in modules else ""
    priority = asked.priority if asked.priority in PRIORITY_FILTERS else ""
    order = asked.order if asked.order in WAITING_ORDERS else DEFAULT_ORDER
    predicates = {
        "type": lambda item: not chosen or item.type in chosen,
        "module": lambda item: not module or item.module == module,
        "priority": lambda item: not priority or priority_of(item) == priority,
    }
    listed = WAITING_ENGINE.apply(every_item, predicates, SortChoice(column=order, direction=DESCENDING if order == "newest" else ASCENDING))
    shown = listed.rows
    position = opened_position(shown, asked.open_id)
    opened = shown[position] if position is not None else (shown[0] if shown else None)
    return WaitingView(
        chosen=chosen, counts=counts, items=shown, module=module, priority=priority, order=order,
        open_id="" if position is None else shown[position].id,
        previous_id="" if position is None else neighbour_id(shown, position - 1),
        next_id="" if position is None else neighbour_id(shown, position + 1),
        module_counts={name: sum(1 for item in listed.passing_all_but["module"] if item.module == name) for name in modules},
        priority_counts={name: sum(1 for item in listed.passing_all_but["priority"] if priority_of(item) == name) for name in PRIORITY_FILTERS},
        open_record=record_view(snapshot, opened.id) if opened is not None else None,
    )
