"""Decisions as a sortable, filterable list, with the ones waiting on review beside it."""

from __future__ import annotations

from typing import Any, Literal, get_args

from pydantic import Field

from harness_control_plane.memory.created import created_date
from harness_control_plane.memory.records import Kind, Record
from harness_control_plane.models import FrozenModel, Lenient, ListQuery
from harness_control_plane.snapshot import Snapshot
from harness_control_plane.views.lists import (
    DESCENDING,
    Direction,
    ListEngine,
    Predicate,
    SortChoice,
    SortColumn,
    created_day_of,
    front_text,
    lowered_title,
    oldest_first,
    ticket_key,
    words_in_title,
)
from harness_control_plane.views.repository import ACTIVE_STATUS, PENDING_REVIEW, REPLACED_STATUSES, RecordRepository
from harness_control_plane.views.summary import RELATED_TITLE_LIMIT, optional_tokens
from harness_control_plane.views.tokens import Token

DECISIONS_LIMIT = 200
DecisionColumn = Literal["id", "status", "created", "by", "question", "title"]
DEFAULT_DECISION_SORT: DecisionColumn = "created"
DecisionLimit = Literal["", "all"]
DECISION_LIMIT_CAPPED, DECISION_LIMIT_ALL = get_args(DecisionLimit)
DecisionStatusGroup = Literal["waiting", "active", "replaced"]
DECISION_STATUS_GROUPS: tuple[DecisionStatusGroup, ...] = get_args(DecisionStatusGroup)
DecisionStatusChoice = Literal["all", DecisionStatusGroup]
EVERY_DECISION_STATUS = get_args(DecisionStatusChoice)[0]
OWNER_DECISION_PREFIX = "D-T-"
DecisionAuthor = Literal["owner", "product", "lead", "default", "inferred"]
DECISION_AUTHORS: tuple[DecisionAuthor, ...] = get_args(DecisionAuthor)


class DecisionsQuery(ListQuery):
    status: Lenient[DecisionStatusChoice] = EVERY_DECISION_STATUS
    by: Lenient[Literal["", DecisionAuthor]] = ""
    words: str = Field("", alias="q")
    sort: Lenient[DecisionColumn] = DEFAULT_DECISION_SORT
    direction: Lenient[Direction] = Field(DESCENDING, alias="dir")
    limit: Lenient[DecisionLimit] = DECISION_LIMIT_CAPPED


class DecisionRow(FrozenModel):
    id: str
    kind: Kind
    status: str
    title: str
    by: Any
    author: str
    question: list[Token]
    created: str


class DecisionsView(FrozenModel):
    rows: list[DecisionRow]
    waiting: list[DecisionRow]
    status: str = EVERY_DECISION_STATUS
    by: str = ""
    q: str = ""
    sort: str = "created"
    direction: str = "desc"
    limit: str = ""
    matched: int = 0
    status_counts: dict[str, int] = Field(default_factory=dict)
    by_counts: dict[str, int] = Field(default_factory=dict)


def author_group(decided_by: str, decision_id: str = "") -> str:
    """Which bucket a decision falls in. The owner is named by the record's own prefix rather than by a person's
    name: STANDARD section 4 gives `D-T` to the owner and `D-P` to a product person, so the bucket stays right in
    a project whose owner is not the one who wrote this file."""
    if decision_id.startswith(OWNER_DECISION_PREFIX):
        return "owner"
    if decided_by.startswith("human:"):
        return "product"
    if decided_by.startswith("default:"):
        return "default"
    if decided_by.startswith("inferred:"):
        return "inferred"
    return "lead"


def decision_author(record: Record) -> str:
    return author_group(front_text(record, "decided_by"), front_text(record, "id"))


def decision_status_group(record: Record) -> str:
    if record.status == PENDING_REVIEW:
        return "waiting"
    if record.status == ACTIVE_STATUS:
        return "active"
    return "replaced" if record.status in REPLACED_STATUSES else "other"


DECISION_COLUMNS: dict[DecisionColumn, SortColumn[Record]] = {
    "id": SortColumn(key=lambda record: ticket_key(record.id)),
    "status": SortColumn(key=lambda record: record.status),
    "created": SortColumn(key=lambda record: (created_day_of(record), record.recorded_at), is_empty=lambda record: not created_day_of(record)),
    "by": SortColumn(key=lambda record: front_text(record, "decided_by").lower(), is_empty=lambda record: not front_text(record, "decided_by")),
    "question": SortColumn(key=lambda record: ticket_key(front_text(record, "question")), is_empty=lambda record: not front_text(record, "question")),
    "title": SortColumn(key=lowered_title),
}
DECISION_ENGINE: ListEngine[Record] = ListEngine(DECISION_COLUMNS, tie_key=lambda record: ticket_key(record.id), sort_values=get_args(DecisionColumn))


def decision_row(repository: RecordRepository, item: Record) -> DecisionRow:
    return DecisionRow(id=item.id, kind=item.kind, status=item.status, title=item.title[:RELATED_TITLE_LIMIT], by=item.front.get("decided_by"),
                       author=decision_author(item), question=optional_tokens(repository, item.front.get("question")), created=created_date(item.created_at))


def decisions_view(snapshot: Snapshot, query: DecisionsQuery) -> DecisionsView:
    repository = snapshot.repository
    every_decision = repository.of_kind("decision")
    text = query.words.strip()
    predicates: dict[str, Predicate[Record]] = {
        "status": lambda item: query.status == EVERY_DECISION_STATUS or decision_status_group(item) == query.status,
        "by": lambda item: not query.by or decision_author(item) == query.by,
        "words": words_in_title(text),
    }
    listed = DECISION_ENGINE.apply(every_decision, predicates, SortChoice(column=query.sort, direction=query.direction))
    chosen = listed.rows
    shows_all = query.limit == DECISION_LIMIT_ALL
    without_status, without_author = listed.passing_all_but["status"], listed.passing_all_but["by"]
    waiting = oldest_first(item for item in every_decision if item.status == PENDING_REVIEW)
    return DecisionsView(
        rows=[decision_row(repository, item) for item in (chosen if shows_all else chosen[:DECISIONS_LIMIT])], waiting=[decision_row(repository, item) for item in waiting],
        status=query.status, by=query.by, q=text, sort=query.sort, direction=query.direction, limit=query.limit, matched=len(chosen),
        status_counts={**{group: sum(1 for item in without_status if decision_status_group(item) == group) for group in DECISION_STATUS_GROUPS},
                       EVERY_DECISION_STATUS: len(without_status)},
        by_counts={name: sum(1 for item in without_author if decision_author(item) == name) for name in DECISION_AUTHORS},
    )
