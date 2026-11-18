"""What every list row and related item shows of a record, and the text helpers the views share."""

from __future__ import annotations

from typing import Any

from harness_control_plane.memory.created import created_date
from harness_control_plane.memory.records import Kind, Record
from harness_control_plane.models import FrozenModel
from harness_control_plane.views.repository import RecordRepository
from harness_control_plane.views.tokens import Token

RELATED_TITLE_LIMIT = 220
KIND_LABELS = {"task": "Task", "question": "Question", "decision": "Decision", "escalation": "Escalation", "evidence": "Evidence", "action": "Action"}


class Summary(FrozenModel):
    id: str
    kind: Kind
    kind_label: str
    status: str
    title: str
    created: str
    decided_by: str = ""
    question: str = ""


class TextSection(FrozenModel):
    name: str
    tokens: list[Token]


def kind_label_of(kind: str) -> str:
    return KIND_LABELS.get(kind, kind)


def as_text(value: Any) -> str:
    return ", ".join(map(str, value)) if isinstance(value, list) else str(value)


def summary_of(record: Record) -> Summary:
    status = record.status or str(record.front.get("result") or "")
    is_decision = record.kind == "decision"
    return Summary(id=record.id, kind=record.kind, kind_label=kind_label_of(record.kind), status=status, title=record.title[:RELATED_TITLE_LIMIT], created=created_date(record.created_at),
                   decided_by=as_text(record.front.get("decided_by") or "") if is_decision else "", question=as_text(record.front.get("question") or "") if is_decision else "")


def optional_tokens(repository: RecordRepository, value: Any) -> list[Token]:
    return repository.tokens(as_text(value)) if value not in (None, "", []) else []
