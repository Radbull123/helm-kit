"""One module's tasks as a board of status columns, filtered by iteration and status and ordered as asked."""

from __future__ import annotations

from typing import Any, Literal, get_args

from pydantic import Field

from harness_control_plane.memory.created import created_date
from harness_control_plane.memory.records import Record
from harness_control_plane.models import FrozenModel, Lenient, ListQuery
from harness_control_plane.snapshot import Snapshot
from harness_control_plane.views.lists import (
    ASCENDING,
    SWITCH_ON,
    Direction,
    ListEngine,
    SortChoice,
    SortColumn,
    Switch,
    created_day_of,
    priority_rank,
    ticket_key,
)
from harness_control_plane.views.repository import RecordRepository, is_open_question
from harness_control_plane.views.tokens import Token

BoardStatus = Literal["pending", "in_progress", "blocked", "done"]
STATUSES: tuple[BoardStatus, ...] = get_args(BoardStatus)
COLUMNS = tuple(zip(STATUSES, ("Pending", "In progress", "Blocked", "Done"), strict=True))
BoardSort = Literal["created", "ticket"]
BoardOrder = Literal["", BoardSort]
RETIRED_ITERATION = "retired"
DEFAULT_ORDER = ""

# The default order is priority then id; a chosen sort puts tasks without a created day last in both directions.
BOARD_COLUMNS: dict[BoardOrder, SortColumn[Record]] = {
    DEFAULT_ORDER: SortColumn(key=lambda task: (priority_rank(task.front.get("priority")), ticket_key(task.id))),
    "created": SortColumn(key=lambda task: (created_day_of(task), ticket_key(task.id)), is_empty=lambda task: not created_day_of(task)),
    "ticket": SortColumn(key=lambda task: ticket_key(task.id)),
}
BOARD_ENGINE: ListEngine[Record] = ListEngine(BOARD_COLUMNS, tie_key=lambda task: ticket_key(task.id), sort_values=get_args(BoardOrder))
SORT_KEYS: tuple[BoardSort, ...] = tuple(column for column in BOARD_COLUMNS if column != DEFAULT_ORDER)


class Card(FrozenModel):
    id: str
    title: list[Token]
    iteration: Any
    priority: Any
    open_questions: int
    decisions: int
    created: str


class Column(FrozenModel):
    status: str
    label: str
    cards: list[Card]


class BoardView(FrozenModel):
    module: str
    iteration: str
    iterations: list[str]
    columns: list[Column]
    status: str
    sort: str
    direction: str
    retired: bool


class BoardQuery(ListQuery):
    iteration: str = Field("", alias="it")
    status: Lenient[Literal["", BoardStatus]] = ""
    sort: Lenient[BoardOrder] = DEFAULT_ORDER
    direction: Lenient[Direction] = Field(ASCENDING, alias="dir", description="Counts only with a chosen sort: the default order, priority then id, has no direction.")
    retired: Lenient[Switch] = ""


def open_question_count(repository: RecordRepository, task: Record) -> int:
    return sum(1 for question in repository.related_records(task.id, "questions") if is_open_question(question))


def card_of(repository: RecordRepository, task: Record) -> Card:
    return Card(id=task.id, title=repository.tokens(task.title), iteration=task.front.get("iteration"), priority=task.front.get("priority"),
                open_questions=open_question_count(repository, task), decisions=len(repository.related(task.id).get("decisions", set())), created=created_date(task.created_at))


def board_view(snapshot: Snapshot, module: str, query: BoardQuery) -> BoardView | None:
    """The default order, priority then id, has no direction, so a direction counts only with a chosen sort."""
    repository = snapshot.repository
    module_tasks = repository.tasks_of(module)
    if not module_tasks:
        return None
    shows_retired = query.retired == SWITCH_ON
    visible = [task for task in module_tasks if shows_retired or str(task.front.get("iteration")) != RETIRED_ITERATION]
    shown = [task for task in visible if not query.iteration or str(task.front.get("iteration")) == query.iteration]
    direction = query.direction if query.sort else ""
    order = SortChoice(column=query.sort, direction=direction or ASCENDING)
    columns = []
    for column_status, label in COLUMNS:
        wanted = not query.status or column_status == query.status
        in_column = BOARD_ENGINE.apply([task for task in shown if wanted and task.status == column_status], {}, order).rows
        columns.append(Column(status=column_status, label=label, cards=[card_of(repository, task) for task in in_column]))
    iterations = sorted({str(task.front.get("iteration")) for task in visible})
    return BoardView(module=module, iteration=query.iteration, iterations=iterations, columns=columns, status=query.status, sort=query.sort,
                     direction=direction, retired=shows_retired)
