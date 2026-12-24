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
    ("held-default", "Q-billing-9002", None, "D-T-9001", "D-T-9001", DECISION, True),
    ("lead-answer", "Q-shipping-9003", None, "D-T-9002", "Q-shipping-9003", OWN, False),
    ("owner-question", "Q-billing-9003", None, None, None, None, False),  # held for a decision memory lacks, so no reply is offered
    ("owner-question", "Q-billing-9005", None, None, "Q-billing-9005", OWN, False),
    ("owner-question", "Q-shipping-9001", None, None, "Q-shipping-9001", OWN, False),
    ("owner-question", "Q-billing-9006", None, None, "Q-billing-9006", OWN, False),
    ("owner-question", "Q-billing-9008", None, None, "Q-billing-9008", OWN, False),
    ("owner-question", "Q-shipping-9002", None, None, "Q-shipping-9002", OWN, False),
    ("owner-question", "Q-billing-909", None, None, "Q-billing-909", OWN, False),
    ("owner-question", "Q-billing-9010", None, None, "Q-billing-9010", OWN, False),
    ("owner-question", "Q-helm-9002", None, None, "Q-helm-9002", OWN, False),
    ("helm-question", "Q-helm-9001", None, None, "Q-helm-9001", OWN, False),
    ("decision", "D-T-9003", None, None, "D-T-9003", DECISION, True),
]
WAITS_SINCE = {"Q-billing-9001": "2026-03-03T09:00:00Z",  # E-9001's, not the question's own 2026-03-01
               "Q-billing-9005": "2026-03-05T10:00:00Z", "D-T-9003": "2026-03-12T09:00:00Z", "Q-shipping-9002": None}


def items_of(reply) -> list[dict]:
    return reply.json().get("items", [])


def id_of(record: dict | None) -> str | None:
    return None if record is None else record["id"]


def entry_row(entry: dict) -> tuple:
    return (entry["reason"], entry["record"]["id"], id_of(entry["escalation"]), id_of(entry["held_answer"]),
            id_of(entry["bound"]), entry["bound_section"], entry["verdict"])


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


def test_waiting__when_listed__then_an_item_waits_since_its_escalation_s_created_time_else_its_own(waiting_project):
    items = items_of(api_client(waiting_project).get("/api/waiting"))
    assert {entry["record"]["id"]: entry["waits_since"] for entry in items if entry["record"]["id"] in WAITS_SINCE} == WAITS_SINCE


PROBLEM_422 = {"type": "about:blank", "title": "Unprocessable Entity", "status": 422}
PROBLEM_MEDIA_TYPE = "application/problem+json"
# The shown records' order with no sort: P0, P1, P2, P3, then none (P7 and no priority), each oldest wait first, undated last of its own group.
PRIORITY_ORDER = ["Q-billing-9002", "Q-billing-9001", "Q-billing-9005", "Q-shipping-9003", "Q-shipping-9001", "Q-billing-909",
                  "Q-billing-9010", "Q-shipping-9002", "Q-billing-9003", "E-9003", "Q-billing-9011", "Q-billing-9006", "Q-helm-9001",
                  "Q-helm-9002", "Q-billing-9008", "D-T-9003"]
NO_PRIORITY = ["Q-billing-9003", "E-9003", "Q-billing-9011", "Q-billing-9006", "Q-helm-9001", "Q-helm-9002", "Q-billing-9008",
               "D-T-9003"]


def record_ids(reply) -> list[str]:
    return [entry["record"]["id"] for entry in items_of(reply)]


FILTERED = [
    pytest.param({"reason": ["lead-answer", "decision"] * 5}, ["Q-shipping-9003", "D-T-9003"], id="two reasons, named ten times: the most"),
    pytest.param({"module": "shipping"}, ["Q-shipping-9003", "Q-shipping-9001", "Q-shipping-9002", "E-9003"],
                 id="a module, the shown record's and not its escalation's"),
    pytest.param({"priority": "none"}, NO_PRIORITY, id="none, which P7 and no priority fall in"),
    pytest.param({"module": "billing", "reason": "escalation"}, ["Q-billing-9001", "Q-billing-9011"], id="a module and a reason"),
    pytest.param({"label": "owner-only"}, ["Q-billing-9001", "Q-shipping-9001"],
                 id="a label the shown record carries and its escalation does not"),
]


@pytest.mark.parametrize(("params", "ids"), FILTERED)
def test_waiting__when_asked_with_filters__then_it_answers_exactly_the_entries_every_filter_keeps(waiting_project, params, ids):
    reply = api_client(waiting_project).get("/api/waiting", params=params)
    assert (reply.status_code, record_ids(reply)) == (200, ids)


SORTED = [
    pytest.param({}, PRIORITY_ORDER, id="no sort: priority group, then the oldest wait, the undated last"),
    pytest.param({"module": "shipping", "sort": "since"}, ["E-9003", "Q-shipping-9003", "Q-shipping-9001", "Q-shipping-9002"],
                 id="the oldest wait first, a tie by natural id, the undated last"),
    pytest.param({"module": "shipping", "sort": "-since"}, ["Q-shipping-9001", "E-9003", "Q-shipping-9003", "Q-shipping-9002"],
                 id="the newest wait first, the tie still by natural id, the undated still last"),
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
    pytest.param({"priority": "P7"}, id="a priority outside the groups"),
    pytest.param({"module": ""}, id="a blank module"),
    pytest.param({"label": "a_b"}, id="a label with an underscore"),
    pytest.param({"sort": "newest"}, id="the screen's order name, which is no sort"),
    pytest.param({"reason": ["escalation"] * 11}, id="eleven reasons, one past the most"),
]


@pytest.mark.parametrize("params", REFUSED)
def test_waiting__when_asked_with_a_parameter_its_query_does_not_take__then_it_answers_422_with_the_problem_body(
    waiting_project, params
):
    reply = api_client(waiting_project).get("/api/waiting", params=params)
    assert (reply.status_code, reply.headers["content-type"], reply.json()) == (422, PROBLEM_MEDIA_TYPE, PROBLEM_422)
