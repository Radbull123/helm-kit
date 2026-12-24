"""GET /api/waiting's ticket rule, entered over HTTP through the real app on a real memory folder: a waiting record is listed only
while a ticket it belongs to is live. Every expected value is written by hand from waiting_ticket_memory.py and the rule's table."""

from __future__ import annotations

from fastapi.testclient import TestClient

from control_plane.tests.control_plane_runs import api_client


def listing(client: TestClient, cases: dict[str, bool]) -> dict[str, bool]:
    """Whether Waiting for you lists each record of `cases`, by the id of the record its entry shows."""
    shown = {entry["record"]["id"] for entry in client.get("/api/waiting").json()["items"]}
    return {record_id: record_id in shown for record_id in cases}


# True: listed.
BY_STATUS = {
    "Q-billing-9101": True,  # a question on a feature in progress
    "Q-billing-9102": True,  # blocked
    "Q-billing-9103": True,  # done
    "Q-billing-9104": False,  # pending
    "Q-billing-9105": False,  # retired
    "Q-billing-9106": True,  # in progress inside an iteration named retired: the status alone decides
    "Q-shipping-9102": False,  # a question of shipping on a pending feature of billing's roadmap: task ids are global
    "Q-billing-9107": False,  # shown for E-9101, an escalation whose question is on a pending feature
    "D-T-9103": True,  # a decision whose question is on a feature in progress
    "Q-billing-9109": False,  # a held default on a pending feature
}
NO_TICKET = {
    "Q-billing-9111": False,  # an owner question with no feature field
    "Q-billing-9123": False,  # a feature field holding blank text
    "D-T-9106": False,  # a decision awaiting a verdict, with no question
    "D-T-9110": False,  # a decision whose question field holds blank text
    "E-9102": False,  # an open escalation with no question
}
UNRESOLVED = {
    "Q-billing-9118": True,  # an id in a roadmap that is half-written
    "Q-billing-9120": True,  # a feature whose status is none of the five
    "D-T-9107": True,  # a decision whose question memory does not hold
    "E-9103": True,  # an escalation whose question memory does not hold, so it shows itself
    "Q-billing-9119": True,  # an iteration the roadmap holds that has no feature
}
BY_LIST = {
    "Q-billing-9114": True,  # a pending feature and one in progress
    "Q-billing-9115": False,  # a pending feature and a retired one
    "Q-billing-9121": False,  # a task and an iteration, both on hold: every id is resolved, not only the first
}
BY_ITERATION = {
    "Q-billing-9112": True,  # billing's iteration one holds a feature in progress
    "Q-shipping-9101": False,  # shipping's iteration one holds only a pending one: each module is read apart
    "Q-billing-9113": False,  # an iteration the roadmap writes as the number 3, whose one feature is pending
    "D-T-9109": True,  # a shipping decision whose billing question names iteration one: the question's module decides
}
BY_DECISION_REFS = {
    "D-T-9101": True,  # a feature in progress names it, and it names no question
    "D-T-9102": False,  # only a pending feature names it
    "D-T-9108": True,  # a pending feature and one in progress both name it
}
BY_EITHER_RECORD = {
    "Q-billing-9110": True,  # a held default on a pending feature, whose decision a feature in progress names
    "Q-billing-9122": True,  # a held default on a feature in progress, whose decision names no ticket
}
DECIDES = {
    "E-9101": True,  # an escalation Waiting for you leaves out: its question is on a pending feature
    "D-T-9105": True,  # the decision a hidden held default binds to
    "Q-billing-9116": True,  # an open question no waiting reason holds, to which a reply binds itself
    "Q-billing-9108": False,  # an answered question
    "Q-billing-9999": False,  # an id memory does not hold: a plain no, never a 404
}
HIDDEN_FROM_WAITING = {"Q-billing-9107": False, "Q-billing-9109": False}  # as BY_STATUS says: how E-9101 and the held default show


def test_waiting__when_records_name_tickets_in_each_status__then_only_those_with_a_ticket_neither_pending_nor_retired_are_listed(
    ticket_project
):
    assert listing(api_client(ticket_project), BY_STATUS) == BY_STATUS


def test_waiting__when_a_record_names_no_ticket__then_it_is_not_listed(ticket_project):
    assert listing(api_client(ticket_project), NO_TICKET) == NO_TICKET


def test_waiting__when_a_named_ticket_or_question_cannot_be_found__then_the_record_stays_listed(ticket_project):
    assert listing(api_client(ticket_project), UNRESOLVED) == UNRESOLVED


def test_waiting__when_a_record_names_several_ids__then_it_is_listed_when_any_one_qualifies(ticket_project):
    assert listing(api_client(ticket_project), BY_LIST) == BY_LIST


def test_waiting__when_a_record_names_an_iteration__then_each_feature_of_that_iteration_in_its_own_module_counts(ticket_project):
    assert listing(api_client(ticket_project), BY_ITERATION) == BY_ITERATION


def test_waiting__when_a_feature_names_a_decision_in_its_decision_refs__then_the_decision_belongs_to_that_feature(ticket_project):
    assert listing(api_client(ticket_project), BY_DECISION_REFS) == BY_DECISION_REFS


def test_waiting__when_the_record_shown_or_the_record_a_reply_binds_to_is_on_a_live_ticket__then_the_item_is_listed(ticket_project):
    assert listing(api_client(ticket_project), BY_EITHER_RECORD) == BY_EITHER_RECORD


def test_waiting_decides__when_asked_of_a_record__then_it_says_yes_exactly_when_an_owner_reply_binds_to_it_whether_or_not_waiting_lists_it(
    ticket_project
):
    client = api_client(ticket_project)
    assert listing(client, HIDDEN_FROM_WAITING) == HIDDEN_FROM_WAITING

    replies = {record_id: client.get(f"/api/waiting/decides/{record_id}") for record_id in DECIDES}
    answered = {record_id: (reply.status_code, reply.json()) for record_id, reply in replies.items()}
    assert answered == {record_id: (200, {"decides": decides}) for record_id, decides in DECIDES.items()}
