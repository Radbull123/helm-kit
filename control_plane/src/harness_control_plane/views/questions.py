"""Questions as a sortable, filterable list: the query's values are honoured when known and dropped when not."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from harness_control_plane.memory.created import created_date
from harness_control_plane.memory.records import Record
from harness_control_plane.models import FrozenModel
from harness_control_plane.snapshot import Snapshot
from harness_control_plane.views.lists import (
    ASCENDING,
    NO_PRIORITY,
    PRIORITY_FILTERS,
    ListEngine,
    Predicate,
    SortChoice,
    SortColumn,
    created_day_of,
    front_text,
    lowered_title,
    priority_group,
    ticket_key,
    words_in_title,
)
from harness_control_plane.views.repository import RecordRepository, is_open_question
from harness_control_plane.views.summary import RELATED_TITLE_LIMIT, optional_tokens
from harness_control_plane.views.tokens import Token

QUESTION_STATES = ("open", "all")
DEFAULT_QUESTION_STATE = QUESTION_STATES[0]
DEFAULT_QUESTION_SORT = "priority"
BLOCKING_ON = "yes"


class QuestionAsk(FrozenModel):
    module: str = ""
    state: str = ""
    priority: str = ""
    blocking: bool = False
    q: str = ""
    sort: str = ""
    direction: str = ""


class QuestionRow(FrozenModel):
    id: str
    kind: str
    status: str
    title: str
    module: str
    priority: Any
    blocking: bool
    task: list[Token]
    created: str


class QuestionsView(FrozenModel):
    module: str
    state: str
    rows: list[QuestionRow]
    priority: str = ""
    blocking: bool = False
    q: str = ""
    sort: str = "priority"
    direction: str = "asc"
    state_counts: dict[str, int] = Field(default_factory=dict)
    module_counts: dict[str, int] = Field(default_factory=dict)
    priority_counts: dict[str, int] = Field(default_factory=dict)
    blocking_counts: dict[str, int] = Field(default_factory=dict)


def is_blocking(record: Record) -> bool:
    return record.front.get("blocking") == "true"


QUESTION_COLUMNS: dict[str, SortColumn[Record]] = {
    "id": SortColumn(key=lambda record: ticket_key(record.id)),
    "status": SortColumn(key=lambda record: record.status),
    "created": SortColumn(key=created_day_of, is_empty=lambda record: not created_day_of(record)),
    "priority": SortColumn(key=lambda record: PRIORITY_FILTERS.index(priority_group(record.front.get("priority"))),
                           is_empty=lambda record: priority_group(record.front.get("priority")) == NO_PRIORITY),
    "blocking": SortColumn(key=lambda record: not is_blocking(record)),
    "module": SortColumn(key=lambda record: record.module),
    "task": SortColumn(key=lambda record: ticket_key(front_text(record, "feature")), is_empty=lambda record: not front_text(record, "feature")),
    "title": SortColumn(key=lowered_title),
}
QUESTION_ENGINE: ListEngine[Record] = ListEngine(QUESTION_COLUMNS, tie_key=lambda record: ticket_key(record.id))


def question_row(repository: RecordRepository, item: Record) -> QuestionRow:
    return QuestionRow(id=item.id, kind=item.kind, status=item.status, title=item.title[:RELATED_TITLE_LIMIT], module=item.module, priority=item.front.get("priority"),
                       blocking=is_blocking(item), task=optional_tokens(repository, item.front.get("feature")), created=created_date(item.created_at))


def questions_view(snapshot: Snapshot, asked: QuestionAsk) -> QuestionsView:
    repository = RecordRepository(snapshot.index)
    every_question = repository.of_kind("question")
    modules = sorted({*repository.modules, *(item.module for item in every_question if item.module)})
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
    sort = QUESTION_ENGINE.choice(asked.sort, asked.direction, SortChoice(column=DEFAULT_QUESTION_SORT, direction=ASCENDING))
    listed = QUESTION_ENGINE.apply(every_question, predicates, sort)
    without_state, without_module, without_priority, without_blocking = (listed.passing_all_but[name] for name in ("state", "module", "priority", "blocking"))
    return QuestionsView(
        module=module, state=state, rows=[question_row(repository, item) for item in listed.rows], priority=priority, blocking=asked.blocking, q=text, sort=sort.column, direction=sort.direction,
        state_counts={"open": sum(1 for item in without_state if is_open_question(item)), "all": len(without_state)},
        module_counts={name: sum(1 for item in without_module if item.module == name) for name in modules},
        priority_counts={name: sum(1 for item in without_priority if priority_group(item.front.get("priority")) == name) for name in PRIORITY_FILTERS},
        blocking_counts={"any": len(without_blocking), BLOCKING_ON: sum(1 for item in without_blocking if is_blocking(item))},
    )
