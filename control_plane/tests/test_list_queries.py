"""How a list reads its URL (unknown values fall back, a sort value alone meets the other's default, repeated keys take their
first non-blank value, retired work stays hidden), and the rules it lists by: sorts and ties, chips and filters, the limit,
and the opened item's neighbours."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from starlette.testclient import TestClient

from control_plane.tests.control_plane_runs import PUBLIC_PORT, control_plane_app
from control_plane.tests.read_memory import memory_locations, record_text
from harness_control_plane.layout import ProjectLocations
from harness_control_plane.memory.created import UTC_TIMESTAMP_FORMAT
from harness_control_plane.views.lists import ListEngine, SortColumn

RETIRED_TASK = "BIL-005"
RETIRED_ITERATION = "retired"
UNKNOWN_VALUES = [
    pytest.param("/api/modules/billing/board?status=finished&sort=size&dir=sideways&retired=maybe", "/api/modules/billing/board", id="board"),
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
    view = view_of(read_memory_project, f"/api/modules/billing/board{query}")
    shown = {card["id"] for column in view["columns"] for card in column["cards"]}
    assert (RETIRED_TASK in shown, RETIRED_ITERATION in view["iterations"]) == (retired_shown, retired_shown)


SORT_VALUE_ALONE = [
    pytest.param("/api/questions?dir=desc", "priority", "desc",
                 ["Q-billing-0002", "Q-billing-0006", "Q-billing-0001", "Q-billing-0005", "Q-helm-0003"], id="questions: dir alone"),
    pytest.param("/api/decisions?sort=title", "title", "desc", ["D-CTO-0003", "D-P-0002", "D-T-0001", "D-CTO-0007"],
                 id="decisions: sort alone"),
    pytest.param("/api/modules/billing/board?retired=1&dir=desc", "", "", ["BIL-002", "BIL-005", "BIL-001", "BIL-003", "BIL-004"],
                 id="board: dir alone keeps the default order"),
]


def listed_ids(view: dict[str, object]) -> list[str]:
    """A list's rows in order; a board's cards column by column; Waiting's items."""
    if "rows" in view:
        return [row["id"] for row in view["rows"]]
    if "items" in view:
        return [item["id"] for item in view["items"]]
    return [card["id"] for column in view["columns"] for card in column["cards"]]


@pytest.mark.parametrize(("path", "sort", "direction", "order"), SORT_VALUE_ALONE)
def test_list__when_one_sort_value_comes_alone__then_the_other_is_its_own_default(read_memory_project, path, sort, direction, order):
    view = view_of(read_memory_project, path)
    assert (view["sort"], view["direction"], listed_ids(view)) == (sort, direction, order)


GIVEN_TWICE = [
    pytest.param("/api/questions?priority=&priority=P1", "priority", "P1", id="blank first"),
    pytest.param("/api/questions?priority=P1&priority=", "priority", "P1", id="blank last"),
    pytest.param("/api/questions?priority=P1&priority=P2", "priority", "P1", id="two values"),
    pytest.param("/api/search?q=&q=bil-001", "go_to", {"id": "BIL-001", "kind": "task"}, id="search: blank first"),
    pytest.param("/api/search?q=bil-001&q=invoice", "go_to", {"id": "BIL-001", "kind": "task"}, id="search: two values"),
    pytest.param("/api/waiting?type=decision&type=escalation", "chosen", ["escalation", "decision"], id="waiting: type keeps both, in precedence order"),
]


@pytest.mark.parametrize(("path", "field", "honoured"), GIVEN_TWICE)
def test_list__when_a_key_is_given_twice__then_its_first_non_blank_value_counts_unless_the_key_is_a_list(read_memory_project, path, field, honoured):
    assert view_of(read_memory_project, path)[field] == honoured


# Worked out by hand from list_memory.py, never from the code under test.
LIST_ORDERS = [
    pytest.param("/api/questions?state=all", ["Q-pay-0004", "Q-pay-8999", "Q-pay-10000", "Q-pay-0003", "Q-pay-0002"], id="questions: default"),
    pytest.param("/api/questions?state=all&sort=id&dir=asc", ["Q-pay-0002", "Q-pay-0003", "Q-pay-0004", "Q-pay-8999", "Q-pay-10000"], id="questions: id asc"),
    pytest.param("/api/questions?state=all&sort=id&dir=desc", ["Q-pay-10000", "Q-pay-8999", "Q-pay-0004", "Q-pay-0003", "Q-pay-0002"], id="questions: id desc"),
    pytest.param("/api/questions?state=all&sort=status&dir=asc", ["Q-pay-0003", "Q-pay-0004", "Q-pay-8999", "Q-pay-10000", "Q-pay-0002"],
                 id="questions: status asc"),
    pytest.param("/api/questions?state=all&sort=status&dir=desc", ["Q-pay-0002", "Q-pay-0004", "Q-pay-8999", "Q-pay-10000", "Q-pay-0003"],
                 id="questions: status desc"),
    pytest.param("/api/questions?state=all&sort=created&dir=asc", ["Q-pay-0003", "Q-pay-8999", "Q-pay-10000", "Q-pay-0004", "Q-pay-0002"],
                 id="questions: created asc"),
    pytest.param("/api/questions?state=all&sort=created&dir=desc", ["Q-pay-0004", "Q-pay-8999", "Q-pay-10000", "Q-pay-0003", "Q-pay-0002"],
                 id="questions: created desc"),
    pytest.param("/api/questions?state=all&sort=priority&dir=asc", ["Q-pay-0004", "Q-pay-8999", "Q-pay-10000", "Q-pay-0003", "Q-pay-0002"],
                 id="questions: priority asc"),
    pytest.param("/api/questions?state=all&sort=priority&dir=desc", ["Q-pay-0003", "Q-pay-8999", "Q-pay-10000", "Q-pay-0004", "Q-pay-0002"],
                 id="questions: priority desc"),
    pytest.param("/api/questions?state=all&sort=blocking&dir=asc", ["Q-pay-0002", "Q-pay-8999", "Q-pay-0003", "Q-pay-0004", "Q-pay-10000"],
                 id="questions: blocking asc"),
    pytest.param("/api/questions?state=all&sort=blocking&dir=desc", ["Q-pay-0003", "Q-pay-0004", "Q-pay-10000", "Q-pay-0002", "Q-pay-8999"],
                 id="questions: blocking desc"),
    pytest.param("/api/questions?state=all&sort=module&dir=asc", ["Q-pay-0002", "Q-pay-0003", "Q-pay-0004", "Q-pay-8999", "Q-pay-10000"],
                 id="questions: module asc"),
    pytest.param("/api/questions?state=all&sort=module&dir=desc", ["Q-pay-0004", "Q-pay-8999", "Q-pay-10000", "Q-pay-0002", "Q-pay-0003"],
                 id="questions: module desc"),
    pytest.param("/api/questions?state=all&sort=task&dir=asc", ["Q-pay-0004", "Q-pay-0003", "Q-pay-10000", "Q-pay-8999", "Q-pay-0002"],
                 id="questions: task asc"),
    pytest.param("/api/questions?state=all&sort=task&dir=desc", ["Q-pay-8999", "Q-pay-10000", "Q-pay-0003", "Q-pay-0004", "Q-pay-0002"],
                 id="questions: task desc"),
    pytest.param("/api/questions?state=all&sort=title&dir=asc", ["Q-pay-10000", "Q-pay-8999", "Q-pay-0002", "Q-pay-0003", "Q-pay-0004"],
                 id="questions: title asc"),
    pytest.param("/api/questions?state=all&sort=title&dir=desc", ["Q-pay-0004", "Q-pay-0003", "Q-pay-0002", "Q-pay-8999", "Q-pay-10000"],
                 id="questions: title desc"),
    pytest.param("/api/decisions", ["D-P-0002", "D-CTO-0001", "D-T-8999", "D-T-10000", "D-CTO-0006", "D-CTO-0005", "D-CTO-0010"], id="decisions: default"),
    pytest.param("/api/decisions?sort=id&dir=asc", ["D-CTO-0001", "D-CTO-0005", "D-CTO-0006", "D-CTO-0010", "D-P-0002", "D-T-8999", "D-T-10000"],
                 id="decisions: id asc"),
    pytest.param("/api/decisions?sort=id&dir=desc", ["D-T-10000", "D-T-8999", "D-P-0002", "D-CTO-0010", "D-CTO-0006", "D-CTO-0005", "D-CTO-0001"],
                 id="decisions: id desc"),
    pytest.param("/api/decisions?sort=status&dir=asc", ["D-CTO-0010", "D-CTO-0001", "D-CTO-0005", "D-T-8999", "D-T-10000", "D-CTO-0006", "D-P-0002"],
                 id="decisions: status asc"),
    pytest.param("/api/decisions?sort=status&dir=desc", ["D-P-0002", "D-CTO-0006", "D-CTO-0001", "D-CTO-0005", "D-T-8999", "D-T-10000", "D-CTO-0010"],
                 id="decisions: status desc"),
    pytest.param("/api/decisions?sort=created&dir=asc", ["D-CTO-0005", "D-CTO-0006", "D-T-8999", "D-T-10000", "D-CTO-0001", "D-P-0002", "D-CTO-0010"],
                 id="decisions: created asc"),
    pytest.param("/api/decisions?sort=created&dir=desc", ["D-P-0002", "D-CTO-0001", "D-T-8999", "D-T-10000", "D-CTO-0006", "D-CTO-0005", "D-CTO-0010"],
                 id="decisions: created desc"),
    pytest.param("/api/decisions?sort=by&dir=asc", ["D-CTO-0001", "D-CTO-0005", "D-T-8999", "D-T-10000", "D-P-0002", "D-CTO-0006", "D-CTO-0010"],
                 id="decisions: by asc"),
    pytest.param("/api/decisions?sort=by&dir=desc", ["D-CTO-0006", "D-P-0002", "D-T-8999", "D-T-10000", "D-CTO-0005", "D-CTO-0001", "D-CTO-0010"],
                 id="decisions: by desc"),
    pytest.param("/api/decisions?sort=question&dir=asc", ["D-CTO-0001", "D-CTO-0006", "D-T-8999", "D-P-0002", "D-CTO-0005", "D-CTO-0010", "D-T-10000"],
                 id="decisions: question asc"),
    pytest.param("/api/decisions?sort=question&dir=desc", ["D-P-0002", "D-T-8999", "D-CTO-0006", "D-CTO-0001", "D-CTO-0005", "D-CTO-0010", "D-T-10000"],
                 id="decisions: question desc"),
    pytest.param("/api/decisions?sort=title&dir=asc", ["D-CTO-0005", "D-T-10000", "D-CTO-0006", "D-P-0002", "D-CTO-0010", "D-CTO-0001", "D-T-8999"],
                 id="decisions: title asc"),
    pytest.param("/api/decisions?sort=title&dir=desc", ["D-T-8999", "D-CTO-0001", "D-CTO-0010", "D-P-0002", "D-CTO-0006", "D-T-10000", "D-CTO-0005"],
                 id="decisions: title desc"),
    pytest.param("/api/modules/pay/board", ["PAY-005", "PAY-10", "PAY-1000", "PAY-999", "PAY-1001", "PAY-007"], id="board: default, priority 0 first"),
    pytest.param("/api/modules/pay/board?sort=ticket&dir=asc", ["PAY-005", "PAY-007", "PAY-10", "PAY-999", "PAY-1000", "PAY-1001"], id="board: ticket asc"),
    pytest.param("/api/modules/pay/board?sort=ticket&dir=desc", ["PAY-1001", "PAY-1000", "PAY-999", "PAY-10", "PAY-007", "PAY-005"], id="board: ticket desc"),
    pytest.param("/api/modules/pay/board?sort=created&dir=asc", ["PAY-999", "PAY-1000", "PAY-005", "PAY-10", "PAY-007", "PAY-1001"], id="board: created asc"),
    pytest.param("/api/modules/pay/board?sort=created&dir=desc", ["PAY-10", "PAY-005", "PAY-1000", "PAY-999", "PAY-007", "PAY-1001"], id="board: created desc"),
    pytest.param("/api/waiting", ["Q-pay-0004", "Q-pay-8999", "Q-pay-10000", "D-CTO-0005", "D-CTO-0001", "D-T-8999", "D-T-10000", "Q-pay-0002"],
                 id="waiting: default, priority"),
    pytest.param("/api/waiting?order=oldest", ["D-CTO-0005", "D-CTO-0001", "D-T-8999", "D-T-10000", "Q-pay-8999", "Q-pay-10000", "Q-pay-0004", "Q-pay-0002"],
                 id="waiting: oldest"),
    pytest.param("/api/waiting?order=newest", ["Q-pay-0004", "D-CTO-0001", "D-T-8999", "D-T-10000", "Q-pay-8999", "Q-pay-10000", "D-CTO-0005", "Q-pay-0002"],
                 id="waiting: newest"),
]


@pytest.mark.parametrize(("path", "order"), LIST_ORDERS)
def test_list__when_sorted_by_a_column_either_way__then_ties_go_by_natural_id_and_blanks_go_last(list_memory_project, path, order):
    assert listed_ids(view_of(list_memory_project, path)) == order


PENDING_REVIEW_OLDEST_FIRST = ["D-CTO-0005", "D-T-8999", "D-T-10000", "D-CTO-0001"]
DECISION_CHIPS = [
    pytest.param("status=waiting", {"D-CTO-0001", "D-CTO-0005", "D-T-8999", "D-T-10000"}, id="waiting: pending-review"),
    pytest.param("status=active", {"D-CTO-0010"}, id="active"),
    pytest.param("status=replaced", {"D-P-0002", "D-CTO-0006"}, id="replaced: superseded and revoked"),
    pytest.param("by=owner", {"D-T-8999", "D-T-10000"}, id="owner: D-T"),
    pytest.param("by=product", {"D-P-0002"}, id="product: a person"),
    pytest.param("by=lead", {"D-CTO-0001", "D-CTO-0010"}, id="lead: an agent's session"),
    pytest.param("by=default", {"D-CTO-0005"}, id="default"),
    pytest.param("by=inferred", {"D-CTO-0006"}, id="inferred"),
    pytest.param("status=waiting&by=owner&q=cards", {"D-T-8999"}, id="chips and words together"),
]


@pytest.mark.parametrize(("query", "chosen"), DECISION_CHIPS)
def test_decisions__when_a_chip_is_chosen__then_rows_are_its_standard_bucket_and_the_waiting_list_stays_whole(list_memory_project, query, chosen):
    view = view_of(list_memory_project, f"/api/decisions?{query}")
    assert ({row["id"] for row in view["rows"]}, [row["id"] for row in view["waiting"]]) == (chosen, PENDING_REVIEW_OLDEST_FIRST)


def test_record__when_related_records_were_written_in_the_same_second__then_they_list_newest_first_and_ties_by_natural_id(list_memory_project):
    groups = view_of(list_memory_project, "/api/tasks/PAY-10")["related"]
    evidence = next(group for group in groups if group["relation"] == "evidence")
    assert [item["id"] for item in evidence["items"]] == ["EV-pay-999", "EV-pay-1000", "EV-pay-1001", "EV-pay-0001"]


def test_waiting__when_two_held_questions_bind_one_decision__then_its_page_replies_with_the_lowest_natural_id(list_memory_project):
    reply = view_of(list_memory_project, "/api/decisions/D-CTO-0010")["reply"]
    assert (reply["type"], reply["id"], reply["bound_id"]) == ("held-default", "Q-pay-8999", "D-CTO-0010")


DECISIONS_SHOWN_AT_MOST = 200


FIRST_DECISION_MOMENT = datetime(2026, 11, 1, tzinfo=UTC)


def decision_files(count: int) -> dict[str, str]:
    """`count` decisions, each a minute newer than the one before."""
    return {"STANDARD.md": "# STANDARD\n"} | {
        f"decisions/D-CTO-{number:04d}.md": record_text(
            {"id": f"D-CTO-{number:04d}", "status": "active", "recorded_at": (FIRST_DECISION_MOMENT + timedelta(minutes=number)).strftime(UTC_TIMESTAMP_FORMAT)},
            f"D-CTO-{number:04d} · Decision {number}", {"Decision": "This way."})
        for number in range(1, count + 1)
    }


@pytest.mark.parametrize(("count", "query", "shown", "matched"), [
    pytest.param(DECISIONS_SHOWN_AT_MOST, "", DECISIONS_SHOWN_AT_MOST, DECISIONS_SHOWN_AT_MOST, id="200: all shown"),
    pytest.param(DECISIONS_SHOWN_AT_MOST + 1, "", DECISIONS_SHOWN_AT_MOST, DECISIONS_SHOWN_AT_MOST + 1, id="201: one hidden, still counted"),
    pytest.param(DECISIONS_SHOWN_AT_MOST + 1, "?limit=all", DECISIONS_SHOWN_AT_MOST + 1, DECISIONS_SHOWN_AT_MOST + 1, id="201 with limit=all"),
])
def test_decisions__when_more_match_than_the_limit__then_at_most_200_show_unless_all_are_asked_and_every_match_counts(
    tmp_path, git_environ, count, query, shown, matched
):
    view = view_of(memory_locations(tmp_path, git_environ, decision_files(count)), f"/api/decisions{query}")
    assert (len(view["rows"]), view["matched"]) == (shown, matched)


TYPES_WITHOUT_QUESTIONS_ALONE = "/api/waiting?type=escalation&type=held-default&type=decision"


@pytest.mark.parametrize(("open_id", "opened", "previous", "following"), [
    pytest.param("Q-billing-0002", "Q-billing-0002", "Q-billing-0001", "D-CTO-0007", id="in the middle"),
    pytest.param("D-CTO-0003", "Q-billing-0002", "Q-billing-0001", "D-CTO-0007", id="by its held decision's id"),
    pytest.param("Q-billing-0001", "Q-billing-0001", "", "Q-billing-0002", id="first"),
    pytest.param("D-CTO-0007", "D-CTO-0007", "Q-billing-0002", "", id="last"),
    pytest.param("Q-billing-0005", "", "", "", id="filtered out"),
])
def test_waiting__when_an_item_is_opened__then_its_neighbours_are_those_of_the_filtered_order(read_memory_project, open_id, opened, previous, following):
    view = view_of(read_memory_project, f"{TYPES_WITHOUT_QUESTIONS_ALONE}&open={open_id}")
    assert (view["open_id"], view["previous_id"], view["next_id"]) == (opened, previous, following)


@pytest.mark.parametrize(("module", "items"), [
    pytest.param("ops", ["Q-pay-0002"], id="ops"),
    pytest.param("pay", ["Q-pay-0004", "Q-pay-8999", "Q-pay-10000"], id="pay"),
])
def test_waiting__when_filtered_by_a_module__then_only_that_modules_items_are_listed(list_memory_project, module, items):
    view = view_of(list_memory_project, f"/api/waiting?module={module}")
    assert (view["module"], listed_ids(view)) == (module, items)


def test_questions__when_open_ones_are_listed__then_a_partial_question_counts_and_an_answered_one_does_not(list_memory_project):
    view = view_of(list_memory_project, "/api/questions?state=open")
    assert ({row["id"] for row in view["rows"]}, view["state_counts"]["open"]) == ({"Q-pay-0002", "Q-pay-0004", "Q-pay-8999", "Q-pay-10000"}, 4)


@pytest.mark.parametrize(("columns", "sort_values"), [
    pytest.param({"id": SortColumn(key=str)}, ("id", "title"), id="a sort value with no column"),
    pytest.param({"id": SortColumn(key=str), "title": SortColumn(key=str)}, ("id",), id="a column no sort value names"),
])
def test_list_engine__when_its_columns_and_sort_values_differ__then_it_refuses_to_be_built(columns, sort_values):
    with pytest.raises(ValueError, match="title"):
        ListEngine(columns, tie_key=str, sort_values=sort_values)
