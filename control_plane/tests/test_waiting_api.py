"""GET /api/waiting, entered over HTTP through the real app on a real memory folder: which records wait for the owner and
why, what each entry rests on, what the filters keep, the order each sort gives and what is refused. Every expected value
is written by hand from waiting_memory.py and the waiting rule's table (spec §2.2), never computed by the code under test."""

from __future__ import annotations

import pytest

from control_plane.tests.control_plane_runs import api_client

OWN, RECOMMENDATION, DECISION = "What the team would do", "Recommendation", "Decision"
# (reason, record, escalation, held answer, bound, bound section, verdict) of every entry.
WAITING = [
    ("escalation", "Q-billing-9001", "E-9001", None, "E-9001", RECOMMENDATION, False),
    ("escalation", "E-9003", None, None, "E-9003", RECOMMENDATION, False),
    ("escalation", "Q-billing-9011", "E-9004", None, "E-9004", RECOMMENDATION, False),
    ("held-default", "Q-billing-9002", None, "D-L-9001", "D-L-9001", DECISION, True),
    ("lead-answer", "Q-shipping-9003", None, "D-L-9002", "Q-shipping-9003", OWN, False),
    ("owner-question", "Q-billing-9003", None, None, "Q-billing-9003", OWN, False),
    ("owner-question", "Q-billing-9005", None, None, "Q-billing-9005", OWN, False),
    ("owner-question", "Q-shipping-9001", None, None, "Q-shipping-9001", OWN, False),
    ("owner-question", "Q-billing-9006", None, None, "Q-billing-9006", OWN, False),
    ("owner-question", "Q-billing-9008", None, None, "Q-billing-9008", OWN, False),
    ("owner-question", "Q-shipping-9002", None, None, "Q-shipping-9002", OWN, False),
    ("owner-question", "Q-billing-909", None, None, "Q-billing-909", OWN, False),
    ("owner-question", "Q-billing-9010", None, None, "Q-billing-9010", OWN, False),
    ("owner-question", "Q-helm-9002", None, None, "Q-helm-9002", OWN, False),
    ("helm-question", "Q-helm-9001", None, None, "Q-helm-9001", OWN, False),
    ("decision", "D-L-9003", None, None, "D-L-9003", DECISION, True),
]
TWO_REASONS = {"Q-billing-9001": "escalation", "Q-billing-9011": "escalation", "Q-helm-9002": "owner-question"}
WAITS_SINCE = {"Q-billing-9001": "2026-03-03T09:00:00Z",  # E-9001's, not the question's own 2026-03-01
               "Q-billing-9005": "2026-03-05T10:00:00Z", "D-L-9003": "2026-03-12T09:00:00Z", "Q-shipping-9002": None}


def items_of(reply) -> list[dict]:
    return reply.json().get("items", [])


def id_of(record: dict | None) -> str | None:
    return None if record is None else record["id"]


def entry_row(entry: dict) -> tuple:
    return (entry["reason"], entry["record"]["id"], id_of(entry["escalation"]), id_of(entry["held_answer"]),
            entry["bound"]["id"], entry["bound_section"], entry["verdict"])


def by_record(rows: list[tuple]) -> list[tuple]:
    """By record id, so the comparison is about who waits and why; the order is the sort tests'."""
    return sorted(rows, key=lambda row: row[1])


def test_waiting__when_asked_with_no_parameter__then_it_lists_each_waiting_record_with_its_reason_and_the_records_it_rests_on(
    waiting_project
):
    client = api_client(waiting_project)
    reply = client.get("/api/waiting")
    escalated = next((entry for entry in items_of(reply) if entry["record"]["id"] == "Q-billing-9001"), {})
    assert (reply.status_code, by_record([entry_row(entry) for entry in items_of(reply)])) == (200, by_record(WAITING))
    assert [escalated.get("record"), escalated.get("escalation")] == [
        client.get("/api/questions/Q-billing-9001").json(), client.get("/api/escalations/E-9001").json()]


def test_waiting__when_two_reasons_hold_a_record__then_it_is_listed_once_under_the_earlier_one(waiting_project):
    items = items_of(api_client(waiting_project).get("/api/waiting"))
    listed = [(entry["record"]["id"], entry["reason"]) for entry in items if entry["record"]["id"] in TWO_REASONS]
    assert sorted(listed) == sorted(TWO_REASONS.items())


def test_waiting__when_listed__then_an_item_waits_since_its_escalation_s_created_time_else_its_own(waiting_project):
    items = items_of(api_client(waiting_project).get("/api/waiting"))
    assert {entry["record"]["id"]: entry["waits_since"] for entry in items if entry["record"]["id"] in WAITS_SINCE} == WAITS_SINCE


PROBLEM_422 = {"type": "about:blank", "title": "Unprocessable Entity", "status": 422}
PROBLEM_MEDIA_TYPE = "application/problem+json"
LONGEST_TEXT = "x" * 200  # FILTER_TEXT_MAX, written out
# The shown records' order with no sort: P0, P1, P2, P3, then none (P7 and no priority), each oldest wait first, undated last of its own group.
PRIORITY_ORDER = ["Q-billing-9002", "Q-billing-9001", "Q-billing-9005", "Q-shipping-9003", "Q-shipping-9001", "Q-billing-909",
                  "Q-billing-9010", "Q-shipping-9002", "Q-billing-9003", "E-9003", "Q-billing-9011", "Q-billing-9006", "Q-helm-9001",
                  "Q-helm-9002", "Q-billing-9008", "D-L-9003"]
NO_PRIORITY = ["Q-billing-9003", "E-9003", "Q-billing-9011", "Q-billing-9006", "Q-helm-9001", "Q-helm-9002", "Q-billing-9008",
               "D-L-9003"]


def record_ids(reply) -> list[str]:
    return [entry["record"]["id"] for entry in items_of(reply)]


FILTERED = [
    pytest.param({"reason": ["lead-answer", "decision"]}, ["Q-shipping-9003", "D-L-9003"], id="two reasons"),
    pytest.param({"reason": ["lead-answer", "decision"] * 5}, ["Q-shipping-9003", "D-L-9003"], id="ten reasons, the most"),
    pytest.param({"module": "shipping"}, ["Q-shipping-9003", "Q-shipping-9001", "Q-shipping-9002", "E-9003"],
                 id="a module, the shown record's and not its escalation's"),
    pytest.param({"priority": "P1"}, ["Q-billing-9001", "Q-billing-9005"], id="a priority"),
    pytest.param({"priority": "none"}, NO_PRIORITY, id="none, which P7 and no priority fall in"),
    pytest.param({"module": "billing", "reason": "escalation"}, ["Q-billing-9001", "Q-billing-9011"], id="a module and a reason"),
    pytest.param({"module": LONGEST_TEXT}, [], id="a module of the longest length, which nothing has"),
    pytest.param({"module": "../x"}, [], id="a module that looks like a path"),
    pytest.param({"label": "owner-only"}, ["Q-billing-9001", "Q-shipping-9001"],
                 id="a label the shown record carries and its escalation does not"),
    pytest.param({"priority": "P2"}, ["Q-shipping-9003"], id="a marked owner question left out by default"),
    pytest.param({"priority": "P2", "retired": True}, ["Q-shipping-9003", "Q-billing-9013"], id="the marked one kept when retired is true"),
]


@pytest.mark.parametrize(("params", "ids"), FILTERED)
def test_waiting__when_asked_with_filters__then_it_answers_exactly_the_entries_every_filter_keeps(waiting_project, params, ids):
    reply = api_client(waiting_project).get("/api/waiting", params=params)
    assert (reply.status_code, record_ids(reply)) == (200, ids)


SORTED = [
    pytest.param({}, PRIORITY_ORDER, id="no sort: priority group, then the oldest wait, the undated last"),
    pytest.param({"sort": "priority"}, PRIORITY_ORDER, id="priority, the same as no sort"),
    pytest.param({"module": "shipping", "sort": "since"}, ["E-9003", "Q-shipping-9003", "Q-shipping-9001", "Q-shipping-9002"],
                 id="the oldest wait first, a tie by natural id, the undated last"),
    pytest.param({"module": "shipping", "sort": "-since"}, ["Q-shipping-9001", "E-9003", "Q-shipping-9003", "Q-shipping-9002"],
                 id="the newest wait first, the tie still by natural id, the undated still last"),
    pytest.param({"reason": "owner-question", "priority": "P3"}, ["Q-shipping-9001", "Q-billing-909", "Q-billing-9010", "Q-shipping-9002"],
                 id="909 before 9010 on the same day, by natural id and not as text, the undated last"),
]


@pytest.mark.parametrize(("params", "ids"), SORTED)
def test_waiting__when_asked_with_a_sort__then_it_answers_in_that_order_with_undated_items_last_and_ties_by_natural_id(
    waiting_project, params, ids
):
    reply = api_client(waiting_project).get("/api/waiting", params=params)
    assert (reply.status_code, record_ids(reply)) == (200, ids)


REFUSED = [
    pytest.param({"colour": "red"}, id="a parameter it does not take"),
    pytest.param({"reason": "open-question"}, id="the record page's own type, which is no waiting reason"),
    pytest.param({"reason": "foo"}, id="a reason outside the six"),
    pytest.param({"priority": "P7"}, id="a priority outside the groups"),
    pytest.param({"sort": "newest"}, id="the screen's order name, which is no sort"),
    pytest.param({"sort": "-priority"}, id="priority descending, which the list never offered"),
    pytest.param({"module": ""}, id="a blank module"),
    pytest.param({"module": f"{LONGEST_TEXT}x"}, id="a module one past the longest"),
    pytest.param({"reason": ["escalation"] * 11}, id="eleven reasons, one past the most"),
    pytest.param({"label": "a_b"}, id="a label with an underscore"),
]


@pytest.mark.parametrize("params", REFUSED)
def test_waiting__when_asked_with_a_parameter_its_query_does_not_take__then_it_answers_422_with_the_problem_body(
    waiting_project, params
):
    reply = api_client(waiting_project).get("/api/waiting", params=params)
    assert (reply.status_code, reply.headers["content-type"], reply.json()) == (422, PROBLEM_MEDIA_TYPE, PROBLEM_422)
