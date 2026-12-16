"""The values a record is filtered and sorted by, derived the one way every list reads them: the API's collections."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from harness_control_plane.api.queries import NO_PRIORITY, PRIORITY_FILTERS
from harness_control_plane.services.memory_port import Record, created_date

TICKET_NUMBER = re.compile(r"^(.*?)(\d+)$")
OWNER_DECISION_PREFIX = "D-T-"
# The CLI's own (src/harness_core/harness.py), written again because the pane does not import the CLI; STANDARD section 6.10.
RETIRED_STATUS = "retired"
BLOCKING_WRITTEN = "true"  # front matter is read as text, so `blocking: true` arrives as the string
OPEN_QUESTION_STATES = frozenset({"open", "partial"})
PENDING_REVIEW = "pending-review"
LABELS_FIELD, TAGS_FIELD = "labels", "tags"
LABEL_SEPARATOR = ","

Predicate = Callable[[Record], bool]


def as_text(value: Any) -> str:
    return ", ".join(map(str, value)) if isinstance(value, list) else str(value)


def front_text(record: Record, name: str) -> str:
    value = record.front.get(name)
    return "" if value in (None, "", [], {}) else as_text(value)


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


def priority_group_rank(priority: Any) -> int:
    """The position of a record's priority group among P0 to P3 and none, the order every list sorts it in."""
    return PRIORITY_FILTERS.index(priority_group(priority))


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


def is_blocking(record: Record) -> bool:
    return record.front.get("blocking") == BLOCKING_WRITTEN


def is_open_question(record: Record) -> bool:
    return record.kind == "question" and record.status in OPEN_QUESTION_STATES


def created_day(record: Record) -> str:
    return created_date(record.created_at)


def words_in_title(text: str) -> Predicate:
    """Every word of the text, lower-cased, occurs in the title: plain text, never a pattern."""
    wanted = text.lower().split()
    return lambda record: all(word in record.title.lower() for word in wanted)


def label_words(record: Record) -> frozenset[str]:
    """A task's labels or any other record's tags, a list item by item or a text split at commas, trimmed and lower-cased:
    lower() and not casefold(), and a null item skipped, so a tag matches exactly when Vue's Label row (toLowerCase) would offer it."""
    written = record.front.get(LABELS_FIELD if record.kind == "task" else TAGS_FIELD)
    items = written if isinstance(written, list) else str(written or "").split(LABEL_SEPARATOR)
    return frozenset(word for word in (str(item).strip().lower() for item in items if item is not None) if word)


def is_retired(record: Record) -> bool:
    """A feature is retired by its status alone, as STANDARD 1.5 names it; the name of its iteration never makes it so."""
    return record.status == RETIRED_STATUS


def iteration_text(value: Any) -> str | None:
    """An iteration as text: a string as written, a whole number in its digits; any other value has none, never "None"."""
    if isinstance(value, str):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return None
