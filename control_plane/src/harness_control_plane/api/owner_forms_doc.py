"""The owner POSTs' urlencoded forms, named for the API document only: each route reads its body by hand, after the session
check, so FastAPI is never handed these models. An action's form subclasses the action, so the two cannot drift."""

from __future__ import annotations

from typing import Any

from pydantic import TypeAdapter

from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.transport import FORM_TYPE

SCHEMA_REF = "#/components/schemas/{model}"
LOCK_FORM = "LockForm"
UNLOCK_FORM = "UnlockForm"


class LockForm(FrozenModel):
    csrf: str


class UnlockForm(FrozenModel):
    code: str


# Each form the document names, by its schema's name; a union's members are filed beside it under their own names.
FORM_ADAPTERS: dict[str, TypeAdapter[Any]] = {
    UNLOCK_FORM: TypeAdapter(UnlockForm),
    LOCK_FORM: TypeAdapter(LockForm),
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
