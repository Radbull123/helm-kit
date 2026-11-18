"""Each `/api` list reads its query by I14, the first non-blank value of a key, into its model, and documents it in OpenAPI.

No `from __future__ import annotations` here: FastAPI reads the dependency's annotation at run time, and it names a closure variable.
"""

from collections.abc import Callable
from typing import Annotated, get_origin

from fastapi import Depends, Query, Request

from harness_control_plane.models import ListQuery
from harness_control_plane.views.board import BoardQuery
from harness_control_plane.views.decisions import DecisionsQuery
from harness_control_plane.views.questions import QuestionsQuery
from harness_control_plane.views.search import SearchQuery
from harness_control_plane.views.waiting import WaitingQuery


def first_non_blank_values(request: Request, model: type[ListQuery]) -> dict[str, object]:
    """A key's first non-blank value counts; a list field keeps every non-blank value."""
    values: dict[str, object] = {}
    for name, field in model.model_fields.items():
        url_name = field.alias or name
        given = [value for value in request.query_params.getlist(url_name) if value]
        if get_origin(field.annotation) is list:
            values[url_name] = given
        elif given:
            values[url_name] = given[0]
    return values


def lenient_query[QueryT: ListQuery](model: type[QueryT]) -> Callable[..., QueryT]:
    def read(request: Request, documented: Annotated[model, Query()]) -> QueryT:
        """`documented` only lists the fields in OpenAPI: FastAPI fills it with the last value of a repeated key, and the first counts."""
        return model.model_validate(first_non_blank_values(request, model))

    return read


BoardQueryDep = Annotated[BoardQuery, Depends(lenient_query(BoardQuery))]
QuestionsQueryDep = Annotated[QuestionsQuery, Depends(lenient_query(QuestionsQuery))]
DecisionsQueryDep = Annotated[DecisionsQuery, Depends(lenient_query(DecisionsQuery))]
SearchQueryDep = Annotated[SearchQuery, Depends(lenient_query(SearchQuery))]
WaitingQueryDep = Annotated[WaitingQuery, Depends(lenient_query(WaitingQuery))]
