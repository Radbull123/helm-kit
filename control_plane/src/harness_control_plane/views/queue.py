"""What waits on the owner, built once per snapshot: one item each, by type in precedence order, with the tag each item binds to."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal, get_args

from pydantic import Field

from harness_control_plane.memory.created import created_date
from harness_control_plane.memory.records import Kind, Record, text_list
from harness_control_plane.memory.rectag import OWN_SECTION_OF_KIND
from harness_control_plane.models import FrozenModel
from harness_control_plane.views.lists import oldest_first
from harness_control_plane.views.repository import PENDING_REVIEW, RecordRepository, is_open_question
from harness_control_plane.views.summary import TextSection
from harness_control_plane.views.tokens import TextToken

WaitingType = Literal["escalation", "held-default", "lead-answer", "owner-question", "helm-question", "decision"]
ReplyType = WaitingType | Literal["open-question"]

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


class WaitingItem(FrozenModel):
    type: ReplyType
    id: str
    kind: Kind
    bound_id: str
    bound_kind: Kind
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


def section_text(record: Record | None, name: str) -> str:
    if record is None:
        return ""
    return next((section.text for section in record.sections if section.name == name), "")


class WaitingBuilder:
    """Walks the types in precedence order; a record already listed under an earlier type is skipped later."""

    def __init__(self, repository: RecordRepository) -> None:
        self.repository = repository
        self.listed: set[str] = set()
        self.items: list[WaitingItem] = []

    def record(self, record_id: object) -> Record | None:
        return self.repository.get(record_id) if isinstance(record_id, str) else None

    def shown_sections(self, question: Record | None, options_from: Record | None, bound: Record) -> list[TextSection]:
        named = [(QUESTION_SECTION, section_text(question, QUESTION_SECTION)),
                 (OPTIONS_SECTION, section_text(options_from, OPTIONS_SECTION) or section_text(question, OPTIONS_SECTION)),
                 (OWN_SECTION_OF_KIND[bound.kind], section_text(bound, OWN_SECTION_OF_KIND[bound.kind]))]
        return [TextSection(name=name, tokens=self.repository.tokens(text)) for name, text in named if text]

    def item_of(self, waiting_type: ReplyType, shown: Record, bound: Record, held: Record | None = None) -> WaitingItem:
        """An escalation waits from the day it was opened; any other item from the day its own record was written."""
        question = shown if shown.kind == "question" else None
        since = bound if bound.kind == "escalation" else shown
        return WaitingItem(
            type=waiting_type, id=shown.id, kind=shown.kind, bound_id=bound.id, bound_kind=bound.kind, rec_tag=bound.own_tag, bound_section=OWN_SECTION_OF_KIND[bound.kind],
            module=shown.module, status=shown.status, priority=shown.front.get("priority"), created=created_date(since.created_at), title=shown.title,
            sections=self.shown_sections(question, bound if bound.kind == "escalation" else None, bound),
            held_decision=held.id if held else "", held_statement=section_text(held, DECISION_SECTION),
            digest_day=self.repository.open_digest_day(bound.id) if bound.kind == "decision" else "",
            bound_sections=[] if bound.id == shown.id else self.other_sections(bound),
        )

    def other_sections(self, bound: Record) -> list[TextSection]:
        """What an escalation shows besides its recommendation, for the page of the question it is bound to."""
        options = section_text(bound, OPTIONS_SECTION) if bound.kind == "escalation" else ""
        return [TextSection(name=OPTIONS_SECTION, tokens=self.repository.tokens(options))] if options else []

    def add(self, waiting_type: WaitingType, shown: Record, bound: Record, held: Record | None = None) -> None:
        self.items.append(self.item_of(waiting_type, shown, bound, held))
        self.listed.update({shown.id, bound.id})

    def unlisted(self, wanted: Callable[[Record], bool]) -> list[Record]:
        return oldest_first(record for record in self.repository.all_records() if record.id not in self.listed and wanted(record))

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


def reply_item(repository: RecordRepository, waiting: list[WaitingItem], record_id: str) -> WaitingItem | None:
    """What a record page offers: the waiting item the record is shown or bound in; else an open question bound to itself; else nothing."""
    for item in waiting:
        if record_id in (item.id, item.bound_id):
            return item
    record = repository.get(record_id)
    if record is not None and is_open_question(record):
        return WaitingBuilder(repository).item_of(OPEN_QUESTION, record, record)
    return None


def reply_type_of(repository: RecordRepository, waiting: list[WaitingItem], target_id: str, is_verdict: bool) -> ReplyType | None:
    """The type the item has in Waiting for you: a verdict targets the bound decision, an answer the question shown. An open question
    Waiting does not list is still an "open-question"; None when the target is neither."""
    for item in waiting:
        if (item.type in VERDICT_TYPES) == is_verdict and target_id == (item.bound_id if is_verdict else item.id):
            return item.type
    target = repository.get(target_id)
    if not is_verdict and target is not None and is_open_question(target):
        return OPEN_QUESTION
    return None


def type_label_of(repository: RecordRepository, waiting: list[WaitingItem], target_id: str, is_verdict: bool) -> str:
    waiting_type = reply_type_of(repository, waiting, target_id, is_verdict)
    return TYPE_LABELS[waiting_type] if waiting_type is not None else NOT_WAITING_LABEL
