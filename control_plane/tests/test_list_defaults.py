"""The front end leaves a filter out of the URL while it holds its default, so its defaults must be the values the API takes for a missing filter."""

from __future__ import annotations

import json

import pytest

from control_plane.tests.control_plane_runs import REPOSITORY_ROOT
from harness_control_plane.models import ListQuery
from harness_control_plane.views.board import BoardQuery
from harness_control_plane.views.decisions import DecisionsQuery
from harness_control_plane.views.questions import QuestionsQuery
from harness_control_plane.views.waiting import WaitingQuery

LIST_DEFAULTS = REPOSITORY_ROOT / "control_plane" / "web" / "src" / "composables" / "listDefaults.json"
LIST_QUERIES: dict[str, type[ListQuery]] = {"board": BoardQuery, "questions": QuestionsQuery, "decisions": DecisionsQuery, "waiting": WaitingQuery}


@pytest.mark.parametrize("list_name", list(LIST_QUERIES))
def test_list_defaults__when_the_front_end_leaves_a_filter_out__then_the_api_takes_the_same_value(list_name):
    fields = LIST_QUERIES[list_name].model_fields
    api_defaults = {field.alias or name: field.get_default(call_default_factory=True) for name, field in fields.items()}
    assert json.loads(LIST_DEFAULTS.read_text(encoding="utf-8"))[list_name] == api_defaults
