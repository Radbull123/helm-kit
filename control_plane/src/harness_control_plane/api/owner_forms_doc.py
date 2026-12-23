"""The owner POSTs' urlencoded forms, named for the API document only: each route reads its body by hand, after the session
check, so FastAPI is never handed these models. The preview's forms subclass the actions, so the two cannot drift."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import ConfigDict, Field, TypeAdapter

from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.forms import AddItemAction, AnswerAction, ChatForm, CommentAction, ItemAction, StatusAction, VerdictAction
from harness_control_plane.owner.transport import FORM_TYPE

SCHEMA_REF = "#/components/schemas/{model}"
LOCK_FORM = "LockForm"
UNLOCK_FORM = "UnlockForm"
PREVIEW_FORM = "PreviewForm"
WRITE_FORM = "WriteForm"
CHANGE_FORM = "ChangeForm"
CHAT_FORM = "ChatTurnForm"


class LockForm(FrozenModel):
    csrf: str


class UnlockForm(FrozenModel):
    code: str


def words_may_be_left_out(schema: dict[str, Any]) -> None:
    """A choice that takes no words posts no `words` field, as the pages' forms did; a default would make the generated type demand one."""
    schema["properties"]["words"].pop("default")


class AnswerForm(AnswerAction):
    model_config = ConfigDict(json_schema_extra=words_may_be_left_out)

    csrf: str


class VerdictForm(VerdictAction):
    model_config = ConfigDict(json_schema_extra=words_may_be_left_out)

    csrf: str


PreviewForm = Annotated[AnswerForm | VerdictForm, Field(discriminator="kind")]


class WriteAnswerForm(AnswerForm):
    confirm: str


class WriteVerdictForm(VerdictForm):
    confirm: str


WriteForm = Annotated[WriteAnswerForm | WriteVerdictForm, Field(discriminator="kind")]


class StatusForm(StatusAction):
    csrf: str


class CommentForm(CommentAction):
    csrf: str


class ItemForm(ItemAction):
    csrf: str


class AddItemForm(AddItemAction):
    csrf: str


ChangeForm = Annotated[StatusForm | CommentForm | ItemForm | AddItemForm, Field(discriminator="kind")]


class ChatTurnForm(ChatForm):
    csrf: str


# Each form the document names, by its schema's name; a union's members are filed beside it under their own names.
FORM_ADAPTERS: dict[str, TypeAdapter[Any]] = {
    UNLOCK_FORM: TypeAdapter(UnlockForm),
    LOCK_FORM: TypeAdapter(LockForm),
    PREVIEW_FORM: TypeAdapter(PreviewForm),
    WRITE_FORM: TypeAdapter(WriteForm),
    CHANGE_FORM: TypeAdapter(ChangeForm),
    CHAT_FORM: TypeAdapter(ChatTurnForm),
}


def form_body(form_name: str) -> dict[str, Any]:
    """A route's openapi_extra: its body is the named form, urlencoded."""
    return {"requestBody": {"required": True, "content": {FORM_TYPE: {"schema": {"$ref": SCHEMA_REF.format(model=form_name)}}}}}


def form_schemas() -> dict[str, Any]:
    """Every form's schema for components.schemas, so each reference form_body writes resolves."""
    schemas: dict[str, Any] = {}
    for name, adapter in FORM_ADAPTERS.items():
        schema = adapter.json_schema(ref_template=SCHEMA_REF)
        schemas.update(schema.pop("$defs", {}))
        schemas[name] = schema
    return schemas
