"""A collection binds a query model to its rules when the app is built, so a query field no rule reads, or a sort value no
column orders, fails at start-up, which every test sees, rather than as a 500 to the first request that sends it."""

from __future__ import annotations

from typing import Literal

import pytest
from pydantic import ValidationError

from harness_control_plane.api.routes import CollectionBinding
from harness_control_plane.models import FrozenModel
from harness_control_plane.services.listing import ListingRules, SortColumn, module_is


class QueryWithAnUnreadField(FrozenModel):
    module: str | None = None
    colour: str | None = None


class QueryWithASortNoColumnOrders(FrozenModel):
    sort: Literal["title", "-title", "-size"] | None = None


def test_collection_binding__when_a_query_field_has_no_filter_rule__then_it_is_refused_naming_the_field():
    with pytest.raises(ValidationError, match="colour"):
        CollectionBinding(query_model=QueryWithAnUnreadField, rules=ListingRules(filters={"module": module_is}))


def test_collection_binding__when_a_sort_value_has_no_column__then_it_is_refused_naming_the_value():
    columns = {"title": SortColumn(key=lambda record: record.title)}
    with pytest.raises(ValidationError, match="-size"):
        CollectionBinding(query_model=QueryWithASortNoColumnOrders, rules=ListingRules(sorts=columns))
