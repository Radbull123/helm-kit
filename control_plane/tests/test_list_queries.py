"""How a list reads its URL: unknown values fall back, a sort value alone meets the other's default, repeated keys take their first non-blank value, retired work stays hidden."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from control_plane.tests.control_plane_runs import PUBLIC_PORT, control_plane_app
from harness_control_plane.layout import ProjectLocations

RETIRED_TASK = "BIL-005"
RETIRED_ITERATION = "retired"
UNKNOWN_VALUES = [
    pytest.param("/api/board/billing?status=finished&sort=size&dir=sideways&retired=maybe", "/api/board/billing", id="board"),
    pytest.param("/api/questions?module=nowhere&state=closed&priority=P7&blocking=perhaps&sort=size&dir=sideways", "/api/questions",
                 id="questions"),
    pytest.param("/api/decisions?status=lost&by=nobody&sort=size&dir=sideways&limit=some", "/api/decisions", id="decisions"),
    pytest.param("/api/waiting?type=gossip&module=nowhere&priority=P7&order=random&open=Q-none-0000", "/api/waiting", id="waiting"),
]


def view_of(locations: ProjectLocations, path: str) -> dict[str, object]:
    reply = TestClient(control_plane_app(locations), base_url=f"http://127.0.0.1:{PUBLIC_PORT}").get(path)
    assert reply.status_code == 200, reply.text
    return reply.json()["view"]


@pytest.mark.parametrize(("asked", "unfiltered"), UNKNOWN_VALUES)
def test_list__when_a_filter_value_is_unknown__then_the_list_is_the_one_its_default_gives(read_memory_project, asked, unfiltered):
    assert view_of(read_memory_project, asked) == view_of(read_memory_project, unfiltered)


@pytest.mark.parametrize(("query", "retired_shown"), [("", False), ("?retired=1", True)], ids=["not asked", "asked"])
def test_board__when_retired_tasks_are_or_are_not_asked_for__then_they_show_only_when_asked(read_memory_project, query, retired_shown):
    view = view_of(read_memory_project, f"/api/board/billing{query}")
    shown = {card["id"] for column in view["columns"] for card in column["cards"]}
    assert (RETIRED_TASK in shown, RETIRED_ITERATION in view["iterations"]) == (retired_shown, retired_shown)


SORT_VALUE_ALONE = [
    pytest.param("/api/questions?dir=desc", "priority", "desc",
                 ["Q-billing-0002", "Q-billing-0006", "Q-billing-0001", "Q-billing-0005", "Q-helm-0003"], id="questions: dir alone"),
    pytest.param("/api/decisions?sort=title", "title", "desc", ["D-CTO-0003", "D-P-0002", "D-T-0001", "D-CTO-0007"],
                 id="decisions: sort alone"),
    pytest.param("/api/board/billing?retired=1&dir=desc", "", "", ["BIL-002", "BIL-005", "BIL-001", "BIL-003", "BIL-004"],
                 id="board: dir alone keeps the default order"),
]


def listed_ids(view: dict[str, object]) -> list[str]:
    """A list's rows in order; a board's cards column by column."""
    if "rows" in view:
        return [row["id"] for row in view["rows"]]
    return [card["id"] for column in view["columns"] for card in column["cards"]]


@pytest.mark.parametrize(("path", "sort", "direction", "order"), SORT_VALUE_ALONE)
def test_list__when_one_sort_value_comes_alone__then_the_other_is_its_own_default(read_memory_project, path, sort, direction, order):
    view = view_of(read_memory_project, path)
    assert (view["sort"], view["direction"], listed_ids(view)) == (sort, direction, order)


@pytest.mark.parametrize("query", ["priority=&priority=P1", "priority=P1&priority=", "priority=P1&priority=P2"],
                         ids=["blank first", "blank last", "two values"])
def test_list__when_a_filter_is_given_twice__then_its_first_non_blank_value_counts(read_memory_project, query):
    view = view_of(read_memory_project, f"/api/questions?{query}")
    assert view["priority"] == "P1"
    assert {row["id"] for row in view["rows"]} == {"Q-billing-0001"}
