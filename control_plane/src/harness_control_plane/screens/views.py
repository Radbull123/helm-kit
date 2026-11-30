"""Builds the screen views (home, board, record, question and decision lists, search) from a MemoryIndex, renderer-neutral."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any, Literal, NamedTuple

from pydantic import Field

from harness_control_plane.memory.created import created_date
from harness_control_plane.memory.graph import MENTIONED_IN, MemoryIndex, pr_numbers_of
from harness_control_plane.memory.records import Record, Section, text_list
from harness_control_plane.models import FrozenModel
from harness_control_plane.screens import tokens
from harness_control_plane.screens.tokens import Token

RELATED_TITLE_LIMIT = 220
SEARCH_LIMIT = 100
DECISIONS_LIMIT = 200
NEWEST_DECISIONS_ON_HOME = 8
UNRANKED_QUESTION_PRIORITY = "P9"
COLUMNS = (("pending", "Pending"), ("in_progress", "In progress"), ("blocked", "Blocked"), ("done", "Done"))
STATUSES = tuple(status for status, _ in COLUMNS)
SORT_KEYS = ("created", "ticket")
SORT_DIRECTIONS = ("asc", "desc")
DEFAULT_SORT_DIRECTION = "asc"
RETIRED_ITERATION = "retired"
RETIRED_SWITCH_ON = "1"
TICKET_NUMBER = re.compile(r"^(.*?)(\d+)$")
OPEN_QUESTION_STATES = frozenset({"open", "partial"})
QUESTION_STATES = ("open", "all")
DEFAULT_QUESTION_STATE = QUESTION_STATES[0]
PENDING_REVIEW = "pending-review"
ACTIVE_STATUS = "active"
REPLACED_STATUSES = ("superseded", "revoked")
NO_PRIORITY = "none"
PRIORITY_FILTERS = ("P0", "P1", "P2", "P3", NO_PRIORITY)
RELATION_ORDER = ("tasks", "questions", "decisions", "escalations", "evidence", "actions", MENTIONED_IN)
GENERIC_HIDDEN_FACTS = frozenset({"id", "legacy_ids", "provenance", "recorded_at", "source", "recorded_by"})
# The folder a question sits in, in the words main's pages used.
PLACE_LABELS = {"inbox": "open", "processing": "claimed by Helm", "archive": "closed"}
UNNAMED_SECTION = "Text"
NONE_SECTION_TEXT = "none"
KIND_LABELS = {"task": "Task", "question": "Question", "decision": "Decision", "escalation": "Escalation", "evidence": "Evidence", "action": "Action"}
RELATION_LABELS = {"tasks": "Tasks", "questions": "Questions", "decisions": "Decisions", "escalations": "Escalations",
                   "evidence": "Evidence", "actions": "Actions (external steps)", MENTIONED_IN: "Mentioned in"}


class Summary(FrozenModel):
    id: str
    kind: str
    kind_label: str
    status: str
    title: str
    created: str
    decided_by: str = ""
    question: str = ""


class RelatedGroup(FrozenModel):
    relation: str
    label: str
    items: list[Summary]


class ModuleCounts(FrozenModel):
    module: str
    counts: dict[str, int]
    open_questions: int


class HomeView(FrozenModel):
    modules: list[ModuleCounts]
    columns: list[str]
    newest_decisions: list[Summary]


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
    """What the board request asked for, as typed: `board` falls back to the default for any value it does not know."""

    status: str = ""
    sort: str = ""
    direction: str = ""
    show_retired: bool = False


class Fact(FrozenModel):
    label: str
    tokens: list[Token]


class TextSection(FrozenModel):
    name: str
    tokens: list[Token]


WaitingType = Literal["escalation", "held-default", "lead-answer", "owner-question", "helm-question", "decision"]
ReplyType = WaitingType | Literal["open-question"]


class WaitingItem(FrozenModel):
    type: ReplyType
    id: str
    bound_id: str
    rec_tag: str
    bound_section: str
    module: str
    status: str
    priority: Any
    created: str
    title: str
    sections: list[TextSection]
    held_decision: str = ""
    held_statement: str = ""
    digest_day: str = ""
    bound_sections: list[TextSection] = Field(default_factory=list)


class Answer(FrozenModel):
    decision: list[Token]
    replaced: list[Token] | None
    by: str | None
    at: str | None
    text: list[Token]


class RecordView(FrozenModel):
    id: str
    kind: str
    kind_label: str
    module: str
    status: str
    title: list[Token]
    facts: list[Fact]
    sections: list[TextSection]
    answer: Answer | None
    related: list[RelatedGroup]
    prs: list[int]
    created: str
    reply: WaitingItem | None = None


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


class DecisionRow(FrozenModel):
    id: str
    kind: str
    status: str
    title: str
    by: Any
    question: list[Token]
    created: str


class DecisionsView(FrozenModel):
    rows: list[DecisionRow]
    waiting: list[DecisionRow]
    status: str = "all"
    by: str = ""
    q: str = ""
    sort: str = "created"
    direction: str = "desc"
    limit: str = ""
    matched: int = 0
    status_counts: dict[str, int] = Field(default_factory=dict)
    by_counts: dict[str, int] = Field(default_factory=dict)


class SearchView(FrozenModel):
    go_to: str | None
    hits: list[Summary]


View = HomeView | BoardView | RecordView | QuestionsView | DecisionsView | SearchView


class FactEntry(NamedTuple):
    label: str
    value: Any


FactList = list[FactEntry]


def task_facts(record: Record) -> FactList:
    front = record.front
    return [FactEntry("Iteration", front.get("iteration")), FactEntry("Iteration goal", front.get("iteration_goal")), FactEntry("Priority", front.get("priority")),
            FactEntry("Depends on", front.get("depends_on")), FactEntry("Review passed", front.get("passes_review")), FactEntry("Old ids", front.get("legacy_ids"))]


def question_facts(record: Record) -> FactList:
    front = record.front
    return [FactEntry("Where", PLACE_LABELS.get(str(front.get("place")))), FactEntry("Priority", front.get("priority")), FactEntry("Blocks work", front.get("blocking")), FactEntry("Category", front.get("category")),
            FactEntry("From → to", f"{front.get('from') or '?'} → {front.get('to') or '?'}"), FactEntry("Task", front.get("feature")), FactEntry("Tags", front.get("tags")), FactEntry("Asked", record.recorded_at)]


def decision_facts(record: Record) -> FactList:
    front = record.front
    return [FactEntry("Decided by", front.get("decided_by")), FactEntry("Category", front.get("category")), FactEntry("Question", front.get("question")), FactEntry("Precedents", front.get("precedents")),
            FactEntry("Replaces", front.get("supersedes")), FactEntry("Replaced by", front.get("superseded_by")), FactEntry("Recorded", record.recorded_at)]


def generic_facts(record: Record) -> FactList:
    return [FactEntry(key, value) for key, value in record.front.items() if key not in GENERIC_HIDDEN_FACTS] + [FactEntry("Recorded", record.recorded_at)]


FACTS_BY_KIND: dict[str, Callable[[Record], FactList]] = {"task": task_facts, "question": question_facts, "decision": decision_facts}


def is_open_question(record: Record) -> bool:
    return record.kind == "question" and record.status in OPEN_QUESTION_STATES


def kind_label_of(kind: str) -> str:
    return KIND_LABELS.get(kind, kind)


def summary_of(record: Record) -> Summary:
    status = record.status or str(record.front.get("result") or "")
    is_decision = record.kind == "decision"
    return Summary(id=record.id, kind=record.kind, kind_label=kind_label_of(record.kind), status=status, title=record.title[:RELATED_TITLE_LIMIT], created=created_date(record.created_at),
                   decided_by=as_text(record.front.get("decided_by") or "") if is_decision else "", question=as_text(record.front.get("question") or "") if is_decision else "")


def newest_first(chosen: list[Record]) -> list[Record]:
    return sorted(chosen, key=lambda record: (record.recorded_at, record.id), reverse=True)


def as_text(value: Any) -> str:
    return ", ".join(map(str, value)) if isinstance(value, list) else str(value)


def optional_tokens(index: MemoryIndex, value: Any) -> list[Token]:
    return tokens.split(index, as_text(value)) if value not in (None, "", []) else []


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


def tasks_of(index: MemoryIndex, module: str) -> list[Record]:
    return [record for record in index.records.values() if record.kind == "task" and record.module == module]


def open_question_count(index: MemoryIndex, task: Record) -> int:
    return sum(1 for question_id in index.relations[task.id].get("questions", set()) if is_open_question(index.records[question_id]))


def home(index: MemoryIndex) -> HomeView:
    per_module = []
    for module in index.modules:
        module_tasks = tasks_of(index, module)
        counts = {status: sum(1 for task in module_tasks if task.status == status) for status, _ in COLUMNS}
        open_questions = sum(1 for record in index.records.values() if is_open_question(record) and record.module == module)
        per_module.append(ModuleCounts(module=module, counts=counts, open_questions=open_questions))
    decisions = newest_first([record for record in index.records.values() if record.kind == "decision"])[:NEWEST_DECISIONS_ON_HOME]
    return HomeView(modules=per_module, columns=[label for _, label in COLUMNS], newest_decisions=[summary_of(decision) for decision in decisions])


def card_of(index: MemoryIndex, task: Record) -> Card:
    return Card(id=task.id, title=tokens.split(index, task.title), iteration=task.front.get("iteration"), priority=task.front.get("priority"),
                open_questions=open_question_count(index, task), decisions=len(index.relations[task.id].get("decisions", set())), created=created_date(task.created_at))


def ticket_key(task_id: str) -> tuple[str, int]:
    match = TICKET_NUMBER.match(task_id)
    return (match.group(1), int(match.group(2))) if match else (task_id, 0)


def created_day_of(task: Record) -> str:
    return created_date(task.created_at)


def ordered(tasks: list[Record], sort: str, direction: str) -> list[Record]:
    """Default order is priority then id; a chosen sort puts tasks without a created day last in both directions."""
    if not sort:
        return sorted(tasks, key=lambda task: (priority_rank(task.front.get("priority")), task.id))
    descending = direction == "desc"
    if sort == "ticket":
        return sorted(tasks, key=lambda task: ticket_key(task.id), reverse=descending)
    dated = sorted((task for task in tasks if created_day_of(task)), key=lambda task: (created_day_of(task), ticket_key(task.id)), reverse=descending)
    undated = sorted((task for task in tasks if not created_day_of(task)), key=lambda task: ticket_key(task.id))
    return dated + undated


def normalised_options(asked: BoardOptions) -> BoardOptions:
    """The request as the board will honour it: unknown status, sort or direction fall back to the default."""
    sort = asked.sort if asked.sort in SORT_KEYS else ""
    direction = (asked.direction if asked.direction in SORT_DIRECTIONS else DEFAULT_SORT_DIRECTION) if sort else ""
    status = asked.status if asked.status in STATUSES else ""
    return BoardOptions(status=status, sort=sort, direction=direction, show_retired=asked.show_retired)


def board(index: MemoryIndex, module: str, iteration: str, options: BoardOptions | None = None) -> BoardView | None:
    module_tasks = tasks_of(index, module)
    if not module_tasks:
        return None
    chosen = normalised_options(options or BoardOptions())
    visible = [task for task in module_tasks if chosen.show_retired or str(task.front.get("iteration")) != RETIRED_ITERATION]
    shown = [task for task in visible if not iteration or str(task.front.get("iteration")) == iteration]
    columns = []
    for column_status, label in COLUMNS:
        wanted = not chosen.status or column_status == chosen.status
        in_column = ordered([task for task in shown if wanted and task.status == column_status], chosen.sort, chosen.direction)
        columns.append(Column(status=column_status, label=label, cards=[card_of(index, task) for task in in_column]))
    iterations = sorted({str(task.front.get("iteration")) for task in visible})
    return BoardView(module=module, iteration=iteration, iterations=iterations, columns=columns, status=chosen.status, sort=chosen.sort, direction=chosen.direction, retired=chosen.show_retired)


def related_groups(index: MemoryIndex, found: Record) -> list[RelatedGroup]:
    relations = index.relations[found.id]
    return [
        RelatedGroup(relation=relation, label=RELATION_LABELS[relation], items=[summary_of(item) for item in newest_first([index.records[related_id] for related_id in relations[relation]])])
        for relation in RELATION_ORDER
        if relations.get(relation)
    ]


def shown_sections(record: Record) -> list[Section]:
    """What main's pages showed of a record's sections: an unnamed one headed Text, one that reads "none" left out."""
    return [Section(name=section.name or UNNAMED_SECTION, text=section.text) for section in record.sections
            if section.text.strip().lower() != NONE_SECTION_TEXT]


def sections_of(index: MemoryIndex, found: Record) -> list[TextSection]:
    sections = [TextSection(name=section.name, tokens=tokens.split(index, section.text)) for section in shown_sections(found)]
    acceptance = text_list(found.front.get("acceptance")) if found.kind == "task" else []
    if acceptance:
        sections.insert(0, TextSection(name="Done when", tokens=tokens.split(index, "\n".join(f"• {item}" for item in acceptance))))
    return sections


def answer_of(index: MemoryIndex, found: Record) -> Answer | None:
    note = index.answers.get(found.id) if found.kind == "question" else None
    if note is None:
        return None
    replaced = tokens.split(index, note.replaced) if note.replaced else None
    return Answer(decision=tokens.split(index, note.decision or ""), replaced=replaced, by=note.answered_by, at=note.answered_at, text=tokens.split(index, note.text))


def facts_of(index: MemoryIndex, found: Record) -> list[Fact]:
    listed = FACTS_BY_KIND.get(found.kind, generic_facts)(found)
    return [Fact(label=label, tokens=tokens.split(index, as_text(value))) for label, value in listed if value not in (None, "", [], {})]


def record(index: MemoryIndex, record_id: str) -> RecordView | None:
    found = index.records.get(record_id)
    if found is None:
        return None
    return RecordView(
        id=found.id,
        kind=found.kind,
        kind_label=kind_label_of(found.kind),
        module=found.module,
        status=found.status,
        title=tokens.split(index, found.title),
        facts=facts_of(index, found),
        sections=sections_of(index, found),
        answer=answer_of(index, found),
        related=related_groups(index, found),
        prs=pr_numbers_of(index, found),
        created=created_date(found.created_at),
    )


def decision_row(index: MemoryIndex, item: Record) -> DecisionRow:
    return DecisionRow(id=item.id, kind=item.kind, status=item.status, title=item.title[:RELATED_TITLE_LIMIT], by=item.front.get("decided_by"),
                       question=optional_tokens(index, item.front.get("question")), created=created_date(item.created_at))


def search(index: MemoryIndex, query: str) -> SearchView:
    wanted = query.strip()
    spellings = (wanted, wanted.upper(), wanted[:2].upper() + wanted[2:].lower())
    for spelling in spellings:
        if spelling in index.records:
            return SearchView(go_to=spelling, hits=[])
    needle = wanted.lower()
    hits = [summary_of(item) for item in index.records.values() if needle and needle in item.title.lower()][:SEARCH_LIMIT]
    return SearchView(go_to=None, hits=hits)
