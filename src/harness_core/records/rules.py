"""What every record must hold and who it says wrote it, whatever its kind: the envelope, the checks before a write, and what a record's
own fields say of its module, its zone and its author. It opens no file."""

from __future__ import annotations

import os
import re
from typing import get_args

from harness_core.memory.frontmatter import normalised_tag_list
from harness_core.memory.models import RecordFile
from harness_core.memory.repository import QUESTION_ID_PATTERN
from harness_core.project import OWNER, OWNER_AUTHOR_PREFIX
from harness_core.records.models import (
    DEFAULT_PROVENANCE,
    HELD_STATUS,
    OWNER_CHANNEL,
    PANE_RECORDER,
    ActionStatus,
    Category,
    CorrectionChange,
    DecisionStatus,
    Desk,
    EscalationStatus,
    EvidenceResult,
    LabelledOption,
    Priority,
    Provenance,
    QuestionDestination,
    QuestionKind,
    QuestionStatus,
    RecordSchema,
    Scope,
)
from harness_core.text import as_list, one_line, refuse, utc_now

HELM_MODULE = "helm"
# what `answered_by` and `decided_by` open with when only Helm may write them
INFERRED_PREFIX = "inferred:"
DEFAULT_AUTHOR_PREFIX = "default:"
OWNER_PREFIX = "D-T"
PRODUCT_PREFIX = "D-P"
ZONE_TAG_PREFIX = "zone:"
ZONE_WORDS = (
    r"security|secrets?|credentials?|passwords?|authenticat(?:e|ed|es|ing|ion|or|ors)|authori[sz]ations?|fraud(?:ulent)?"
    r"|deletions?|irreversible|(?:data|database) migrations?|migrat(?:e|es|ed|ing|ion|ions) (?:of )?(?:the )?(?:production|prod) data|production data"
)
FORBIDDEN_ZONE_WORDS = re.compile(rf"\b({ZONE_WORDS})\b", re.IGNORECASE)
# In a checklist item "access" and "delete" say what the work will do, so they count there; in a question the word alone does not.
CHECKLIST_ZONE_WORDS = re.compile(rf"\b({ZONE_WORDS}|access|delet(?:e|ed|es|ing))\b", re.IGNORECASE)
BOTTOM_LINE_FIELD = "bottom_line"
MEETING_PATTERN = re.compile(r"[^\s#]+#[0-9]{2}:[0-5][0-9]:[0-5][0-9]")
MEETING_FORMAT = "<dump path>#<hh:mm:ss>"
PARTIAL_LINE_PATTERN = re.compile(r"^- [0-9]{4}-[0-9]{2}-[0-9]{2} · (.+?) · (.*)$", re.MULTILINE)
HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
BOLD_MARKER = "**"
OPTION_BULLET = re.compile(r"^- (?:\*\*)?([A-Z])[.:][ \t]*.+?(?=^\S|^[ \t]*$|\Z)", re.MULTILINE | re.DOTALL)  # only an indented line continues an option
OPTION_LABEL = re.compile(r"([A-Z])(?:[.:]|,(?=\s|$))[ \t]*")  # an option's letter opening a text: "A: ..." or "A.Count", never "A,B"
NO_REASON = "No reason given."
REWORDED_FROM_FIELD = "reworded_from"
REOPENED_FROM_FIELD = "reopened_from"
# Fields that belong to one write: a revised question never inherits them from the revision before.
PER_WRITE_FIELDS = ("recorded_at", "recorded_by", "provenance", "why", "meeting", REWORDED_FROM_FIELD, REOPENED_FROM_FIELD, "markers_lifted_by")
ENVELOPE_FIELDS = ("id", "recorded_at", "recorded_by", "provenance", "why", "source", "meeting", "supersedes", "legacy_ids")
RECORD_SCHEMAS = {
    "decision": RecordSchema(
        fields=("question", "modules", "scope", "category", "desk", "decided_by", "status", "precedents", "supersedes", "superseded_by", "criteria", "tags", "revisit_when"),
        allowed={"scope": get_args(Scope), "category": get_args(Category), "desk": get_args(Desk), "status": get_args(DecisionStatus)},
    ),
    "question": RecordSchema(
        fields=("from", "to", "module", "scope", "category", "tags", "kind", "priority", "blocking", "feature", "status"),
        allowed={"to": get_args(QuestionDestination), "scope": get_args(Scope), "category": get_args(Category), "kind": get_args(QuestionKind), "priority": get_args(Priority), "status": get_args(QuestionStatus)},
    ),
    "escalation": RecordSchema(fields=("question", "desk", "modules", "blocking", "reason", "status", "decision"), allowed={"desk": get_args(Desk), "status": get_args(EscalationStatus)}),
    "evidence": RecordSchema(fields=("criterion", "feature", "checker", "artifact_rev", "result", "ref", "checked_at"), allowed={"result": get_args(EvidenceResult)}),
    "action": RecordSchema(fields=("kind", "target", "status", "receipt", "outcome_of"), allowed={"status": get_args(ActionStatus)}),
    "answered": RecordSchema(fields=("question", "decision", "status", "answered_by", "answered_at"), has_id=False),
    "corrected": RecordSchema(fields=("question", "decision", "replaces", "change", "answered_by", "answered_at"), allowed={"change": get_args(CorrectionChange)}, has_id=False),
    "escalated": RecordSchema(fields=("question", "escalation", "status", "answered_by", "answered_at"), has_id=False),
    HELD_STATUS: RecordSchema(fields=("question", "decision", "status", "answered_by", "answered_at"), allowed={"status": (HELD_STATUS,)}, has_id=False),
}
REQUIRED_VALUES = {
    "decision": ("modules", "desk", "decided_by", "status"),
    "question": ("from", "module", "kind", "priority", "status"),
    "escalation": ("question", "reason", "status"),
    "evidence": ("criterion", "checker", "artifact_rev", "result"),
    "action": ("kind", "target", "status"),
    "answered": ("question", "decision", "answered_by"),
    "corrected": ("decision", "replaces", "change"),
    "escalated": ("question", "escalation"),
    HELD_STATUS: ("question", "decision", "answered_by"),
}


def default_author() -> str:
    if OWNER_CHANNEL.get() is not None:
        return PANE_RECORDER
    return os.environ.get("HARNESS_AGENT", "claude-code")


def envelope(
    record_id: str | None, provenance: str, why: str | None = None, source: str | None = None, meeting: str | None = None, bottom_line: str | None = None,
) -> dict:
    """The §5 envelope a new record starts with; why, source, meeting and bottom_line only when given."""
    fields: dict = {"id": record_id} if record_id else {}
    fields.update({"recorded_at": utc_now(), "recorded_by": default_author(), "provenance": provenance})
    if why and why.strip():
        fields["why"] = why.strip()
    if source:
        fields["source"] = source
    if meeting:
        fields["meeting"] = meeting
    fields["legacy_ids"] = []
    if bottom_line:
        fields[BOTTOM_LINE_FIELD] = bottom_line
    return fields


def revised_fields(previous: dict, provenance: str, why: str | None, source: str | None = None, meeting: str | None = None) -> dict:
    """A new revision of a question: a fresh envelope for this write, then every other field of the previous one."""
    fields = envelope(previous.get("id"), provenance, why, source or previous.get("source"), meeting)
    del fields["legacy_ids"]
    if previous.get("supersedes"):
        fields["supersedes"] = previous["supersedes"]
    fields["legacy_ids"] = previous.get("legacy_ids") or []
    fields.update({key: value for key, value in previous.items() if key not in ENVELOPE_FIELDS and key not in PER_WRITE_FIELDS})
    return fields


def answer_provenance(answered_by: str) -> str:
    """Only a person's answer or decision is user-confirmed; a lead agent's or a loop-policy default is observed."""
    return "user-confirmed" if answered_by.startswith(OWNER_AUTHOR_PREFIX) else DEFAULT_PROVENANCE


def author_provenance(author: str, requested: str | None) -> str:
    """The author sets the ceiling: --provenance may lower it to observed or hypothesis, never raise an agent to user-confirmed."""
    if author == OWNER_AUTHOR_PREFIX:
        raise refuse(f"{OWNER_AUTHOR_PREFIX} needs a name, for example {OWNER}")
    derived = answer_provenance(author)
    if requested == "user-confirmed" and derived != "user-confirmed":
        raise refuse(f"provenance user-confirmed needs a human:* author, not {author!r}; an agent's or a default's record is observed")
    return requested or derived


def meeting_problem(meeting: object) -> str | None:
    if meeting is None or (isinstance(meeting, str) and MEETING_PATTERN.fullmatch(meeting)):
        return None
    return f"meeting {meeting!r} is not {MEETING_FORMAT}"


def require_meeting(meeting: str | None) -> None:
    problem = meeting_problem(meeting)
    if problem:
        raise refuse(f"--{problem}, for example <meeting dump>/transcript.md#00:47:18")


def envelope_problems(fields: dict, needs_id: bool) -> list[str]:
    required = ("id", "recorded_at", "recorded_by", "provenance") if needs_id else ("recorded_at", "recorded_by", "provenance")
    problems = [f"missing {name}" for name in required if not fields.get(name)]
    if fields.get("provenance") and fields["provenance"] not in get_args(Provenance):
        problems.append(f"provenance {fields['provenance']!r} not in {get_args(Provenance)}")
    if "meeting" in fields and meeting_problem(fields["meeting"]):
        problems.append(meeting_problem(fields["meeting"]))
    return problems


def record_problems(kind: str, fields: dict) -> list[str]:
    schema = RECORD_SCHEMAS[kind]
    problems = envelope_problems(fields, schema.has_id)
    problems.extend(f"missing {name}" for name in schema.fields if name not in fields)
    problems.extend(f"missing {name}" for name in REQUIRED_VALUES[kind] if name in fields and fields[name] in (None, "", []))
    for field_name, allowed in schema.allowed.items():
        if fields.get(field_name) and fields[field_name] not in allowed:
            problems.append(f"{field_name} {fields[field_name]!r} not in {allowed}")
    return problems


def refuse_invalid(kind: str, fields: dict, label: str) -> None:
    problems = record_problems(kind, fields)
    if problems:
        raise refuse(f"{label}: {'; '.join(problems)}")


def reason_text(why: str | None, *fallbacks: str | None) -> str:
    return next((text.strip() for text in (why, *fallbacks) if text and text.strip()), NO_REASON)


def attribution_text(provenance: str, decided_by: str | None = None, answered_by: str | None = None) -> str:
    attribution = f"provenance {provenance}"
    if decided_by:
        attribution += f", decided by {decided_by}"
    elif answered_by:
        attribution += f", answered by {answered_by}"
    return attribution


def feature_value(item_ids: list[str]) -> str | list[str] | None:
    if not item_ids:
        return None
    return item_ids[0] if len(item_ids) == 1 else item_ids


def question_module(question: RecordFile) -> str:
    return str(question.fields.get("from") or question.fields.get("module"))


def has_bottom_line(value: object) -> bool:
    """Only non-blank text counts: an older record has no key, and a hand edit may leave anything."""
    return isinstance(value, str) and bool(value.strip())


def zone_of(fields: dict) -> str | None:
    """The forbidden zone a question or decision touches (STANDARD §9), or None."""
    if fields.get("category") == "security":
        return "security"
    tags = [str(tag).strip().casefold() for tag in as_list(fields.get("tags"))]
    return next((tag[len(ZONE_TAG_PREFIX):] for tag in tags if tag.startswith(ZONE_TAG_PREFIX)), None)


def owners_zone(fields: dict) -> str | None:
    """What keeps a decision or a checklist with the owner: a forbidden zone, or money."""
    return zone_of(fields) or ("money" if fields.get("category") == "money" else None)


def is_persons_decision(decision_id: str) -> bool:
    return decision_id.startswith((f"{OWNER_PREFIX}-", f"{PRODUCT_PREFIX}-"))


def question_team(question_id: object) -> str | None:
    match = QUESTION_ID_PATTERN.fullmatch(str(question_id))
    return match.group(1) if match else None


def normalised_tags(fields: dict) -> set[str]:
    """The form filters match against: the stored form, fully case-folded."""
    return {tag.casefold() for tag in normalised_tag_list(fields.get("tags"))}


def lettered_options(record: RecordFile) -> dict[str, str]:
    """A question's or escalation's lettered options by letter, each on one line with its label, as a decision carries them."""
    section_name = {"Q": "Options the team sees", "E": "Options"}.get(record.record_id[0])
    if section_name is None:
        return {}
    section = HTML_COMMENT.sub("", record.section(section_name))  # a commented-out option is no option
    return {bullet.group(1): unmarked_option(bullet.group(0)) for bullet in OPTION_BULLET.finditer(section)}


def unmarked_option(text: str) -> str:
    """An option on one line, without its bullet or the bold around its label, as a decision carries it."""
    unmarked = text.strip().removeprefix("- ")
    if unmarked.startswith(BOLD_MARKER):
        unmarked = unmarked.removeprefix(BOLD_MARKER).replace(BOLD_MARKER, "", 1)
    return one_line(unmarked)


def labelled_option(text: str) -> LabelledOption:
    unmarked = unmarked_option(text)
    label = OPTION_LABEL.match(unmarked)
    return LabelledOption(letter=label.group(1), words=unmarked[label.end():]) if label else LabelledOption(letter=None, words=unmarked)
