"""One module's tasks as a board of status columns, filtered by iteration and status and ordered as asked."""

from __future__ import annotations

from typing import Any

from harness_control_plane.memory.created import created_date
from harness_control_plane.memory.records import Record
from harness_control_plane.models import FrozenModel
from harness_control_plane.snapshot import Snapshot
from harness_control_plane.views.lists import ASCENDING, SORT_DIRECTIONS, ListEngine, SortChoice, SortColumn, created_day_of, priority_rank, ticket_key
from harness_control_plane.views.repository import RecordRepository, is_open_question
from harness_control_plane.views.tokens import Token

COLUMNS = (("pending", "Pending"), ("in_progress", "In progress"), ("blocked", "Blocked"), ("done", "Done"))
STATUSES = tuple(status for status, _ in COLUMNS)
SORT_KEYS = ("created", "ticket")
DEFAULT_SORT_DIRECTION = ASCENDING
RETIRED_ITERATION = "retired"
RETIRED_SWITCH_ON = "1"
DEFAULT_ORDER = ""

# The default order is priority then id; a chosen sort puts tasks without a created day last in both directions.
BOARD_ENGINE: ListEngine[Record] = ListEngine(
    columns={
        DEFAULT_ORDER: SortColumn(key=lambda task: (priority_rank(task.front.get("priority")), task.id)),
        "created": SortColumn(key=lambda task: (created_day_of(task), ticket_key(task.id)), is_empty=lambda task: not created_day_of(task)),
        "ticket": SortColumn(key=lambda task: ticket_key(task.id)),
    },
    tie_key=lambda task: ticket_key(task.id),
)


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


class BoardOptions(FrozenModel):
    """What the board request asked for, as typed: `board_view` falls back to the default for any value it does not know."""

    status: str = ""
    sort: str = ""
    direction: str = ""
    show_retired: bool = False


def open_question_count(repository: RecordRepository, task: Record) -> int:
    return sum(1 for question_id in repository.related(task.id).get("questions", set()) if (question := repository.get(question_id)) is not None and is_open_question(question))


def card_of(repository: RecordRepository, task: Record) -> Card:
    return Card(id=task.id, title=repository.tokens(task.title), iteration=task.front.get("iteration"), priority=task.front.get("priority"),
                open_questions=open_question_count(repository, task), decisions=len(repository.related(task.id).get("decisions", set())), created=created_date(task.created_at))


def normalised_options(asked: BoardOptions) -> BoardOptions:
    """The request as the board will honour it: unknown status, sort or direction fall back to the default."""
    sort = asked.sort if asked.sort in SORT_KEYS else ""
    direction = (asked.direction if asked.direction in SORT_DIRECTIONS else DEFAULT_SORT_DIRECTION) if sort else ""
    status = asked.status if asked.status in STATUSES else ""
    return BoardOptions(status=status, sort=sort, direction=direction, show_retired=asked.show_retired)


def board_view(snapshot: Snapshot, module: str, iteration: str, options: BoardOptions) -> BoardView | None:
    repository = RecordRepository(snapshot.index)
    module_tasks = repository.tasks_of(module)
    if not module_tasks:
        return None
    chosen = normalised_options(options)
    visible = [task for task in module_tasks if chosen.show_retired or str(task.front.get("iteration")) != RETIRED_ITERATION]
    shown = [task for task in visible if not iteration or str(task.front.get("iteration")) == iteration]
    order = SortChoice(column=chosen.sort, direction=chosen.direction or ASCENDING)
    columns = []
    for column_status, label in COLUMNS:
        wanted = not chosen.status or column_status == chosen.status
        in_column = BOARD_ENGINE.apply([task for task in shown if wanted and task.status == column_status], {}, order).rows
        columns.append(Column(status=column_status, label=label, cards=[card_of(repository, task) for task in in_column]))
    iterations = sorted({str(task.front.get("iteration")) for task in visible})
    return BoardView(module=module, iteration=iteration, iterations=iterations, columns=columns, status=chosen.status, sort=chosen.sort, direction=chosen.direction, retired=chosen.show_retired)
