"""Turns a urlencoded owner form into one validated action, with the standard library's parse_qs (no python-multipart)."""

from __future__ import annotations

import re
from typing import Annotated, Literal, Self
from urllib.parse import parse_qs

from pydantic import AfterValidator, Field, StringConstraints, ValidationError, model_validator

from harness_control_plane.models import FrozenModel
from harness_control_plane.settings import ANY_FEATURE_PREFIX

QUESTION_ID = r"^Q-[a-z0-9][a-z0-9-]*-[0-9]{4,}$"
DECISION_ID = r"^D-(?:T|P|CTO|CEO)-[0-9]{4,}$"
REC_TAG = r"^rec:[0-9a-f]{8}$"
RECORD_ID = r"^[A-Z][A-Za-z0-9-]*$"  # no leading dash the CLI would read as a flag, and no slash
TURN_ID = r"^[0-9a-f]{32}$"
MODULE_NAME = r"^[a-z0-9][a-z0-9-]*$"
FEATURE_ID = rf"^{ANY_FEATURE_PREFIX}-[0-9]{{3,}}$"
ITEM_ID = r"^AC-[A-Za-z0-9._-]+$"
ITEM_TAG = r"^t[0-9a-f]{8}$"
ITEM_TEXT = r"^\S[^\x00-\x1f\x7f\x85\u2028\u2029]*$"  # harness's own rule: one line with no white space in front
MAX_WORDS = 2000
MAX_FORM_FIELDS = 12
CSRF_FIELD = "csrf"
CONFIRM_FIELD = "confirm"
CODE_FIELD = "code"
TOKEN_FIELDS = frozenset({CSRF_FIELD, CONFIRM_FIELD})
WORDLESS_CHOICES = frozenset({"approve", "ok"})
FeatureStatus = Literal["pending", "in_progress", "blocked", "done", "retired"]  # the CLI's FEATURE_STATUSES, which it checks again

WORD_CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def without_control_characters(words: str) -> str:
    """Tab, newline and the carriage return a textarea sends are text; every other C0 control and DEL is refused."""
    if WORD_CONTROL_CHARACTERS.search(words):
        raise ValueError("words hold a control character")
    return words


Words = Annotated[str, StringConstraints(max_length=MAX_WORDS), AfterValidator(without_control_characters)]


class FormRefused(Exception):
    """The body is not exactly one well-formed owner form."""


def require_words_rule(choice: str, words: str) -> None:
    if choice in WORDLESS_CHOICES and words:
        raise ValueError(f"{choice} carries no words")
    if choice not in WORDLESS_CHOICES and not words.strip():
        raise ValueError(f"{choice} needs words")


class AnswerAction(FrozenModel):
    kind: Literal["answer"]
    question_id: Annotated[str, StringConstraints(pattern=QUESTION_ID)]
    mode: Literal["approve", "answer", "partial"]
    rec_tag: Annotated[str, StringConstraints(pattern=REC_TAG)]
    words: Words = ""

    @model_validator(mode="after")
    def words_fit_the_mode(self) -> Self:
        require_words_rule(self.mode, self.words)
        return self

    @property
    def target_id(self) -> str:
        return self.question_id


class VerdictAction(FrozenModel):
    kind: Literal["verdict"]
    decision_id: Annotated[str, StringConstraints(pattern=DECISION_ID)]
    verdict: Literal["ok", "no", "clarify"]
    rec_tag: Annotated[str, StringConstraints(pattern=REC_TAG)]
    words: Words = ""

    @model_validator(mode="after")
    def words_fit_the_verdict(self) -> Self:
        require_words_rule(self.verdict, self.words)
        return self

    @property
    def target_id(self) -> str:
        return self.decision_id


class FeatureChange(FrozenModel):
    module: Annotated[str, StringConstraints(pattern=MODULE_NAME)]
    feature_id: Annotated[str, StringConstraints(pattern=FEATURE_ID)]

    @property
    def target_id(self) -> str:
        return self.feature_id


class StatusAction(FeatureChange):
    kind: Literal["status"]
    to: FeatureStatus
    from_status: FeatureStatus

    @model_validator(mode="after")
    def moves_somewhere(self) -> Self:
        if self.to == self.from_status:
            raise ValueError("a status change names a status other than the one shown")
        return self


class ItemAction(FeatureChange):
    kind: Literal["approve", "reject"]
    item_id: Annotated[str, StringConstraints(pattern=ITEM_ID)]
    tag: Annotated[str, StringConstraints(pattern=ITEM_TAG)]  # of the text the page showed, so a reworded item is not clicked


class AddItemAction(FeatureChange):
    kind: Literal["add"]
    text: Annotated[Words, StringConstraints(pattern=ITEM_TEXT)]


class CommentAction(FrozenModel):
    kind: Literal["comment"]
    record_id: Annotated[str, StringConstraints(pattern=RECORD_ID)]
    turn_id: Annotated[str, StringConstraints(pattern=TURN_ID)]  # the page's: harness writes one id once, so a comment sent again stays one
    text: Annotated[Words, StringConstraints(pattern=r"\S")]

    @property
    def target_id(self) -> str:
        return self.record_id


OwnerAction = Annotated[AnswerAction | VerdictAction, Field(discriminator="kind")]
# Every action harness owner is asked to run; previews and writes take OwnerAction alone.
CliAction = Annotated[AnswerAction | VerdictAction | StatusAction | CommentAction | ItemAction | AddItemAction, Field(discriminator="kind")]


class OwnerForm(FrozenModel):
    action: OwnerAction
    confirm: str = ""


class ChangeForm(FrozenModel):
    action: Annotated[StatusAction | CommentAction | ItemAction | AddItemAction, Field(discriminator="kind")]


def form_fields(body: bytes) -> dict[str, str]:
    """Strict urlencoded parsing: UTF-8 only, at most a few fields, and a field named twice is refused."""
    try:
        parsed = parse_qs(body.decode("utf-8"), keep_blank_values=True, strict_parsing=True, max_num_fields=MAX_FORM_FIELDS, errors="strict")
    except (UnicodeDecodeError, ValueError) as error:
        raise FormRefused("not a well-formed urlencoded form") from error
    if any(len(values) != 1 for values in parsed.values()):
        raise FormRefused("a field is given more than once")
    return {name: values[0] for name, values in parsed.items()}


def owner_form(fields: dict[str, str]) -> OwnerForm:
    action_fields = {name: value for name, value in fields.items() if name not in TOKEN_FIELDS}
    try:
        return OwnerForm.model_validate({"action": action_fields, "confirm": fields.get(CONFIRM_FIELD, "")})
    except ValidationError as error:
        raise FormRefused("the form does not describe one owner action") from error


def change_form(fields: dict[str, str]) -> ChangeForm:
    """Each kind of change takes its own fields alone: any other, a confirm token included, is an unknown field and refused as such."""
    try:
        return ChangeForm.model_validate({"action": {name: value for name, value in fields.items() if name != CSRF_FIELD}})
    except ValidationError as error:
        raise FormRefused("the form does not describe one change") from error


def unlock_code(fields: dict[str, str]) -> str:
    if set(fields) != {CODE_FIELD}:
        raise FormRefused("the unlock form holds exactly one field, code")
    return fields[CODE_FIELD]


class ChatForm(FrozenModel):
    """One chat turn as the owner sends it: his words, and whether they start a new conversation on the record."""

    text: Words
    new: bool = False

    @model_validator(mode="after")
    def words_are_given(self) -> Self:
        if not self.text.strip():
            raise ValueError("a chat turn needs words")
        return self


def chat_form(fields: dict[str, str]) -> ChatForm:
    try:
        return ChatForm.model_validate({name: value for name, value in fields.items() if name != CSRF_FIELD})
    except ValidationError as error:
        raise FormRefused("the form does not describe one chat turn") from error
