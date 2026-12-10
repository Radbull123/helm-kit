"""What every /api router shares: the prefix, the reads router they start from, and the binding of a collection's query model
to its listing rules."""

from typing import Any, Literal, Self, get_args, get_origin

from fastapi import APIRouter
from pydantic import model_validator

from harness_control_plane.api.problems import PROBLEM_RESPONSES
from harness_control_plane.api.queries import DESCENDING_MARK
from harness_control_plane.api.responses import ScrubbedJSONResponse
from harness_control_plane.models import FrozenModel
from harness_control_plane.services.listing import SORT_FIELD, UNFILTERED_QUERY_FIELDS, ListingRules

API_PREFIX = "/api"


def literal_values(annotation: Any) -> tuple[Any, ...]:
    """The values a Literal allows, found inside a union such as `Literal[...] | None` too."""
    if get_origin(annotation) is Literal:
        return get_args(annotation)
    return tuple(value for member in get_args(annotation) for value in literal_values(member))


class CollectionBinding(FrozenModel):
    """What one collection route takes, and how its records are listed."""

    query_model: type[FrozenModel]
    rules: ListingRules

    @model_validator(mode="after")
    def every_field_has_a_rule(self) -> Self:
        """Checked as the app is built, so a field no rule reads, or a sort value no column orders, stops the start rather
        than failing its first request."""
        unread = set(self.query_model.model_fields) - UNFILTERED_QUERY_FIELDS - set(self.rules.filters)
        if unread:
            raise ValueError(f"{self.query_model.__name__} has fields no filter rule reads: {', '.join(sorted(unread))}")
        sort_field = self.query_model.model_fields.get(SORT_FIELD)
        sorts = literal_values(sort_field.annotation) if sort_field else ()
        unordered = [sort for sort in sorts if sort.removeprefix(DESCENDING_MARK) not in self.rules.sorts]
        if unordered:
            raise ValueError(f"{self.query_model.__name__} has sort values no column orders: {', '.join(unordered)}")
        return self


def reads_router() -> APIRouter:
    """A router for reads under /api. The reply class itself, not FastAPI's default placeholder: with the placeholder, FastAPI
    serialises by a path that never calls render."""
    return APIRouter(prefix=API_PREFIX, default_response_class=ScrubbedJSONResponse, responses=PROBLEM_RESPONSES)
