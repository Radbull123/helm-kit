"""Which query parameters each collection takes: what a screen offers and nothing else, so FastAPI refuses the rest as the
one 422 and the OpenAPI document lists every filter a screen may send."""

from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from harness_control_plane.api.record_keys import DECISION_AUTHORS, PRIORITY_FILTERS
from harness_control_plane.models import FrozenModel

FILTER_TEXT_MAX = 200
FILTER_VALUES_MAX = 10

FilterText = Annotated[str, StringConstraints(min_length=1, max_length=FILTER_TEXT_MAX)]
Words = FilterText  # words that must all occur in the title
FilterValues = Annotated[list[FilterText], Field(max_length=FILTER_VALUES_MAX)]  # a repeated key: ?status=a&status=b
PriorityGroup = Literal[PRIORITY_FILTERS]
AuthorGroup = Literal[DECISION_AUTHORS]


class NoQuery(FrozenModel):
    """Escalations, evidence and actions: no screen filters them, so any parameter is refused."""


class TaskQuery(FrozenModel):
    module: FilterText | None = None
    status: FilterValues = []
    iteration: FilterText | None = None
    retired: bool | None = None


class QuestionQuery(FrozenModel):
    module: FilterText | None = None
    status: FilterValues = []
    priority: PriorityGroup | None = None
    blocking: bool | None = None
    q: Words | None = None


class DecisionQuery(FrozenModel):
    status: FilterValues = []
    by: AuthorGroup | None = None
    q: Words | None = None


class RecordQuery(FrozenModel):
    id: FilterValues = []
    q: Words | None = None
