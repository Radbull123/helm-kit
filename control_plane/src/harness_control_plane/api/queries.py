"""Which query parameters each collection takes: what a screen offers and nothing else, so FastAPI refuses the rest as the
one 422 and the OpenAPI document lists every filter a screen may send."""

from collections.abc import Iterable
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from harness_control_plane.api.replies import WaitingReason
from harness_control_plane.models import FrozenModel
from harness_control_plane.services.memory_port import RETIRED_FIELDS

DESCENDING_MARK = "-"
# Each list's sort keys in its columns' order, which is the order the document's enums list them in.
QUESTION_SORT_KEYS = ("id", "status", "created", "priority", "blocking", "module", "task", "title")
DECISION_SORT_KEYS = ("id", "status", "created", "by", "question", "title")
NO_PRIORITY = "none"
PRIORITY_FILTERS = ("P0", "P1", "P2", "P3", NO_PRIORITY)
DECISION_AUTHORS = ("owner", "product", "lead", "default", "inferred")
FILTER_TEXT_MAX = 200
FILTER_VALUES_MAX = 10
# One lower-case word or kebab-case words, as STANDARD 6.10 writes a label: the CLI's LABEL_PATTERN (src/harness_core/harness.py) and Vue's
# LABEL_FORM (lists/listAddress.ts) say the same, written again because the pane does not import the CLI.
LABEL_FORM = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
LABEL_DESCRIPTION = "Only the records whose labels (a task's) or tags (any other record's) carry this label, compared in lower case."

FilterText = Annotated[str, StringConstraints(min_length=1, max_length=FILTER_TEXT_MAX)]
Words = FilterText  # words that must all occur in the title
FilterValues = Annotated[list[FilterText], Field(max_length=FILTER_VALUES_MAX)]  # a repeated key: ?status=a&status=b
PriorityGroup = Literal[PRIORITY_FILTERS]
AuthorGroup = Literal[DECISION_AUTHORS]
Limit = Annotated[int, Field(ge=1)]
LabelText = Annotated[str, StringConstraints(pattern=LABEL_FORM, max_length=FILTER_TEXT_MAX)]
LabelFilter = Annotated[LabelText | None, Field(description=LABEL_DESCRIPTION)]  # on the field itself, so the document keeps it
RETIRED_RULE = f"Records holding a value in any of {', '.join(RETIRED_FIELDS)} are left out unless this is true, which keeps them as well"
RetiredFilter = Annotated[bool, Field(description=f"{RETIRED_RULE}.")]
WaitingRetiredFilter = Annotated[bool, Field(description=f"{RETIRED_RULE}; on the waiting list it reads the record each entry shows.")]


def both_directions(keys: Iterable[str]) -> tuple[str, ...]:
    """Each sort key ascending, and descending with a leading minus."""
    listed_keys = tuple(keys)
    return (*listed_keys, *(f"{DESCENDING_MARK}{key}" for key in listed_keys))


# The board offered priority ascending only, so tasks have no `-priority`.
TaskSort = Literal["priority", "created", "-created", "id", "-id"]
QuestionSort = Literal[both_directions(QUESTION_SORT_KEYS)]
DecisionSort = Literal[both_directions(DECISION_SORT_KEYS)]
# The old page's three orders: priority, oldest and newest wait.
WaitingSort = Literal["priority", "since", "-since"]


class NoQuery(FrozenModel):
    """Escalations, evidence and actions: no screen filters them, so any parameter is refused."""


class TaskQuery(FrozenModel):
    module: FilterText | None = None
    status: FilterValues = []
    iteration: FilterText | None = None
    retired: RetiredFilter = False
    label: LabelFilter = None
    sort: TaskSort | None = None


class QuestionQuery(FrozenModel):
    module: FilterText | None = None
    status: FilterValues = []
    priority: PriorityGroup | None = None
    blocking: bool | None = None
    q: Words | None = None
    retired: RetiredFilter = False
    label: LabelFilter = None
    sort: QuestionSort | None = None


class DecisionQuery(FrozenModel):
    status: FilterValues = []
    by: AuthorGroup | None = None
    q: Words | None = None
    retired: RetiredFilter = False
    label: LabelFilter = None
    sort: DecisionSort | None = None
    limit: Limit | None = None


class RecordQuery(FrozenModel):
    id: FilterValues = []
    q: Words | None = None
    retired: RetiredFilter = False
    limit: Limit | None = None


class WaitingQuery(FrozenModel):
    """The waiting list's filters and order: what the Waiting screen offers, and nothing else; priority order unless asked."""

    reason: Annotated[list[WaitingReason], Field(max_length=FILTER_VALUES_MAX)] = []
    module: FilterText | None = None
    priority: PriorityGroup | None = None
    retired: WaitingRetiredFilter = False
    label: LabelFilter = None
    sort: WaitingSort = "priority"
