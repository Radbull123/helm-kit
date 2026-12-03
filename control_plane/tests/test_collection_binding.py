"""A collection binds a query model to its rules when the app is built, so a query field no rule reads fails at start-up,
which every test sees, rather than as a 500 to the first request that sends it."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from harness_control_plane.api.listing import ListingRules, module_is
from harness_control_plane.api.routes import CollectionBinding
from harness_control_plane.models import FrozenModel


class QueryWithAnUnreadField(FrozenModel):
    module: str | None = None
    colour: str | None = None


def test_collection_binding__when_a_query_field_has_no_filter_rule__then_it_is_refused_naming_the_field():
    with pytest.raises(ValidationError, match="colour"):
        CollectionBinding(query_model=QueryWithAnUnreadField, rules=ListingRules(filters={"module": module_is}))
