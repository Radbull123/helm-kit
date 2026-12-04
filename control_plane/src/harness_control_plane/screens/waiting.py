"""Builds "Waiting for you": what waits on the owner, one item each, by type in precedence order, with the tag each item binds to."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import get_args

from pydantic import Field

from harness_control_plane.memory.created import created_date
from harness_control_plane.memory.graph import MemoryIndex
from harness_control_plane.memory.records import Record, text_list
from harness_control_plane.memory.rectag import OWN_SECTION_OF_KIND
from harness_control_plane.models import FrozenModel
from harness_control_plane.api.record_keys import PRIORITY_FILTERS, priority_group
from harness_control_plane.screens import tokens
from harness_control_plane.screens.tokens import TextToken
from harness_control_plane.screens.views import PENDING_REVIEW, RecordView, ReplyType, TextSection, WaitingItem, WaitingType, is_open_question, shown_sections

WAITING_TYPES: tuple[WaitingType, ...] = get_args(WaitingType)
OPEN_QUESTION: ReplyType = "open-question"
TYPE_LABELS: dict[ReplyType, str] = {
    "escalation": "Escalation", "held-default": "Held default", "lead-answer": "Lead answer",
    "owner-question": "Owner question", "helm-question": "Helm question", "decision": "Decision", OPEN_QUESTION: "Open question",
}
VERDICT_TYPES: frozenset[WaitingType] = frozenset({"held-default", "decision"})
NOT_WAITING_LABEL = "Not in Waiting for you"
OWNER_TAGS = frozenset({"owner", "owner-only", "taste"})
AUTHORIZATION_KIND = "authorization"
HELM_QUESTION_PREFIX = "Q-helm-"
HELD_UNTIL_OK = "owner-ok"
OPEN_ESCALATION = "open"
NO_RECOMMENDATION_WORDS = frozenset({"", "none"})
QUESTION_SECTION = "Question"
OPTIONS_SECTION = "Options"
DECISION_SECTION = OWN_SECTION_OF_KIND["decision"]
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
    """What the request asked for besides the types, as typed: `build_waiting` drops any value it does not know."""

    module: str = ""
    priority: str = ""
    order: str = ""
    open_id: str = ""


def chosen_types(asked: Iterable[str]) -> list[str]:
    """The known types asked for, in precedence order; an unknown value is dropped, as the board drops unknown filters."""
    wanted = set(asked)
    return [waiting_type for waiting_type in WAITING_TYPES if waiting_type in wanted]


def section_text(record: Record | None, name: str) -> str:
    if record is None:
        return ""
    return next((section.text for section in shown_sections(record) if section.name == name), "")


def oldest_first(chosen: Iterable[Record]) -> list[Record]:
    return sorted(chosen, key=lambda record: (record.recorded_at, record.id))


class WaitingBuilder:
    """Walks the types in precedence order; a record already listed under an earlier type is skipped later."""

    def __init__(self, index: MemoryIndex) -> None:
        self.index = index
        self.listed: set[str] = set()
        self.items: list[WaitingItem] = []

    def record(self, record_id: object) -> Record | None:
        return self.index.records.get(record_id) if isinstance(record_id, str) else None

    def item_sections(self, question: Record | None, options_from: Record | None, bound: Record) -> list[TextSection]:
        named = [(QUESTION_SECTION, section_text(question, QUESTION_SECTION)),
                 (OPTIONS_SECTION, section_text(options_from, OPTIONS_SECTION) or section_text(question, OPTIONS_SECTION)),
                 (OWN_SECTION_OF_KIND[bound.kind], section_text(bound, OWN_SECTION_OF_KIND[bound.kind]))]
        return [TextSection(name=name, tokens=tokens.split(self.index, text)) for name, text in named if text]

    def item_of(self, waiting_type: ReplyType, shown: Record, bound: Record, held: Record | None = None) -> WaitingItem:
        """An escalation waits from the day it was opened; any other item from the day its own record was written."""
        question = shown if shown.kind == "question" else None
        since = bound if bound.kind == "escalation" else shown
        return WaitingItem(
            type=waiting_type, id=shown.id, bound_id=bound.id, rec_tag=bound.own_tag, bound_section=OWN_SECTION_OF_KIND[bound.kind],
            module=shown.module, status=shown.status, priority=shown.front.get("priority"), created=created_date(since.created_at), title=shown.title,
            sections=self.item_sections(question, bound if bound.kind == "escalation" else None, bound),
            held_decision=held.id if held else "", held_statement=section_text(held, DECISION_SECTION),
            digest_day=self.index.open_digest_days.get(bound.id, "") if bound.kind == "decision" else "",
            bound_sections=[] if bound.id == shown.id else self.other_sections(bound),
        )

    def other_sections(self, bound: Record) -> list[TextSection]:
        """What an escalation shows besides its recommendation, for the page of the question it is bound to."""
        options = section_text(bound, OPTIONS_SECTION) if bound.kind == "escalation" else ""
        return [TextSection(name=OPTIONS_SECTION, tokens=tokens.split(self.index, options))] if options else []

    def add(self, waiting_type: WaitingType, shown: Record, bound: Record, held: Record | None = None) -> None:
        self.items.append(self.item_of(waiting_type, shown, bound, held))
        self.listed.update({shown.id, bound.id})

    def unlisted(self, wanted: Callable[[Record], bool]) -> list[Record]:
        return oldest_first(record for record in self.index.records.values() if record.id not in self.listed and wanted(record))

    def escalations(self) -> None:
        for escalation in self.unlisted(lambda record: record.kind == "escalation" and record.status == OPEN_ESCALATION):
            question = self.record(escalation.front.get("question"))
            self.add("escalation", question or escalation, escalation)

    def held_defaults(self) -> None:
        for question in self.unlisted(lambda record: is_open_question(record) and record.front.get("held_until") == HELD_UNTIL_OK):
            decision = self.record(question.front.get("lead_answer"))
            if decision is not None:
                self.add("held-default", question, decision, held=decision)

    def lead_answers(self) -> None:
        for question in self.unlisted(lambda record: is_open_question(record) and bool(record.front.get("lead_answer")) and not record.front.get("held_until")):
            self.add("lead-answer", question, question, held=self.record(question.front.get("lead_answer")))

    def owner_questions(self) -> None:
        def is_owner_question(record: Record) -> bool:
            tagged = bool(OWNER_TAGS.intersection(text_list(record.front.get("tags"))))
            return is_open_question(record) and (tagged or record.front.get("kind") == AUTHORIZATION_KIND)

        for question in self.unlisted(is_owner_question):
            self.add("owner-question", question, question)

    def helm_questions(self) -> None:
        for question in self.unlisted(lambda record: is_open_question(record) and record.id.startswith(HELM_QUESTION_PREFIX)):
            self.add("helm-question", question, question)

    def decisions(self) -> None:
        for decision in self.unlisted(lambda record: record.kind == "decision" and record.status == PENDING_REVIEW):
            self.add("decision", decision, decision)

    def build(self) -> list[WaitingItem]:
        for collect in (self.escalations, self.held_defaults, self.lead_answers, self.owner_questions, self.helm_questions, self.decisions):
            collect()
        return self.items


def has_recommendation(item: WaitingItem) -> bool:
    """The bound record's own section is shown and says more than a bare `none`."""
    own = next((section for section in item.sections if section.name == item.bound_section), None)
    if own is None:
        return False
    if any(not isinstance(token, TextToken) for token in own.tokens):
        return True
    plain = "".join(token.text for token in own.tokens if isinstance(token, TextToken))
    return plain.strip().strip(".").strip().lower() not in NO_RECOMMENDATION_WORDS


def priority_of(item: WaitingItem) -> str:
    return priority_group(item.priority)


def in_order(items: list[WaitingItem], order: str) -> list[WaitingItem]:
    """Priority order is P0 to P3, none last, then oldest; the dated sorts put items without a day last; ties go by id."""
    if order == DEFAULT_ORDER:
        return sorted(items, key=lambda item: (PRIORITY_FILTERS.index(priority_of(item)), not item.created, item.created, item.id))
    by_id = sorted(items, key=lambda item: item.id)
    dated = sorted((item for item in by_id if item.created), key=lambda item: item.created, reverse=order == "newest")
    return dated + [item for item in by_id if not item.created]


def passing(items: list[WaitingItem], module: str, priority: str) -> list[WaitingItem]:
    return [item for item in items if (not module or item.module == module) and (not priority or priority_of(item) == priority)]


def opened_position(shown: list[WaitingItem], open_id: str) -> int | None:
    """The row `open` names: an item's own id, or the decision a verdict item binds to."""
    for position, item in enumerate(shown):
        if open_id and (item.id == open_id or (item.type in VERDICT_TYPES and item.bound_id == open_id)):
            return position
    return None


def neighbour_id(shown: list[WaitingItem], position: int) -> str:
    return shown[position].id if 0 <= position < len(shown) else ""


def build_waiting(index: MemoryIndex, chosen: list[str], asked: WaitingAsk = WaitingAsk()) -> WaitingView:
    """Type counts cover every type even when the list is filtered; module and priority counts are what each chip would give."""
    every_item = WaitingBuilder(index).build()
    counts = {waiting_type: sum(1 for item in every_item if item.type == waiting_type) for waiting_type in WAITING_TYPES}
    of_types = [item for item in every_item if not chosen or item.type in chosen]
    modules = sorted({item.module for item in every_item if item.module})
    module = asked.module if asked.module in modules else ""
    priority = asked.priority if asked.priority in PRIORITY_FILTERS else ""
    order = asked.order if asked.order in WAITING_ORDERS else DEFAULT_ORDER
    shown = in_order(passing(of_types, module, priority), order)
    position = opened_position(shown, asked.open_id)
    return WaitingView(
        chosen=chosen, counts=counts, items=shown, module=module, priority=priority, order=order,
        open_id="" if position is None else shown[position].id,
        previous_id="" if position is None else neighbour_id(shown, position - 1),
        next_id="" if position is None else neighbour_id(shown, position + 1),
        module_counts={name: len(passing(of_types, name, priority)) for name in modules},
        priority_counts={name: len(passing(of_types, module, name)) for name in PRIORITY_FILTERS},
    )


def waiting_total(index: MemoryIndex) -> int:
    return len(WaitingBuilder(index).build())


def reply_item(index: MemoryIndex, record_id: str) -> WaitingItem | None:
    """What a record page offers: the waiting item the record is shown or bound in; else an open question bound to itself; else nothing."""
    for item in WaitingBuilder(index).build():
        if record_id in (item.id, item.bound_id):
            return item
    record = index.records.get(record_id)
    if record is not None and is_open_question(record):
        return WaitingBuilder(index).item_of(OPEN_QUESTION, record, record)
    return None


def type_label_of(index: MemoryIndex, target_id: str, is_verdict: bool) -> str:
    """The type the item has on the waiting page: a verdict targets the bound decision, an answer the question shown."""
    for item in WaitingBuilder(index).build():
        if (item.type in VERDICT_TYPES) == is_verdict and target_id == (item.bound_id if is_verdict else item.id):
            return TYPE_LABELS[item.type]
    target = index.records.get(target_id)
    if not is_verdict and target is not None and is_open_question(target):
        return TYPE_LABELS[OPEN_QUESTION]
    return NOT_WAITING_LABEL
