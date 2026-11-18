"""The one base every domain model shares, and the lenient base a screen's query is read through."""

from __future__ import annotations

from typing import Annotated, Any, TypeVar

from pydantic import BaseModel, ConfigDict, ValidationError, ValidatorFunctionWrapHandler, WrapValidator
from pydantic_core import PydanticUseDefault

LenientT = TypeVar("LenientT")


class FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


def default_when_invalid(value: Any, handler: ValidatorFunctionWrapHandler) -> Any:
    """A query value the field does not know is the field's default, never a 422."""
    try:
        return handler(value)
    except ValidationError as error:
        raise PydanticUseDefault() from error


# A TypeVar alias, not a PEP 695 `type`, so OpenAPI shows each field's own enum inline.
Lenient = Annotated[LenientT, WrapValidator(default_when_invalid)]


class ListQuery(FrozenModel):
    """A screen's query: unknown keys are ignored, and fields are filled by their URL names."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)
