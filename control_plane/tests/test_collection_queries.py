"""Each collection's query parameters, entered over HTTP through the real app on a real memory folder: what every filter
keeps, the order every sort gives, what a limit cuts and what is refused. Every expected id is written by hand from
list_memory.py, never computed by the code under test."""

from __future__ import annotations

import pytest

from control_plane.tests.control_plane_runs import api_client

PROBLEM_422 = {"type": "about:blank", "title": "Unprocessable Entity", "status": 422}
PROBLEM_MEDIA_TYPE = "application/problem+json"
LONGEST_TEXT = "x" * 200  # FILTER_TEXT_MAX, written out
TEN_STATUSES = ["open", "partial", "answered", *(f"state-{number}" for number in range(7))]  # FILTER_VALUES_MAX, written out
ELEVEN_STATUSES = [*TEN_STATUSES, "state-7"]
COLLECTION_OF_KIND = {"task": "tasks", "question": "questions", "decision": "decisions", "escalation": "escalations",
                      "evidence": "evidence", "action": "actions"}
MEMORY_ORDER = ["BIL-901", "BIL-902", "BIL-903", "BIL-904", "BIL-905", "BIL-906", "BIL-907", "BIL-908", "BIL-9010", "SHP-901",
                "Q-billing-9001", "Q-billing-9002", "Q-billing-9003", "Q-billing-9004", "Q-billing-9005", "Q-shipping-9001",
                "Q-shipping-9002", "D-L-9001", "D-L-9002", "D-L-9003", "D-L-9004", "D-P-9001", "D-T-9001", "E-9001",
                "EV-billing-9001", "A-billing-9001"]


def ids_of(reply) -> list[str]:
    return [item["id"] for item in reply.json().get("items", [])]


def test_records__when_asked_with_no_parameter__then_it_lists_every_record_not_retired_in_memory_order_each_as_its_address_answers_it(
    list_project
):
    client = api_client(list_project)
    reply = client.get("/api/records")
    listed = reply.json().get("items", [])
    assert (reply.status_code, [item["id"] for item in listed]) == (200, MEMORY_ORDER)
    assert listed == [client.get(f"/api/{COLLECTION_OF_KIND[item['kind']]}/{item['id']}").json() for item in listed]


REFUSED = [
    pytest.param("/api/tasks", {"colour": "red"}, id="an unknown parameter"),
    pytest.param("/api/escalations", {"module": "billing"}, id="any parameter where a collection takes none"),
    pytest.param("/api/tasks", {"sort": "size"}, id="an unknown sort"),
    pytest.param("/api/tasks", {"sort": "-priority"}, id="a task sort the board never offered"),
    pytest.param("/api/questions", {"priority": "P7"}, id="a priority outside the groups"),
    pytest.param("/api/decisions", {"by": "someone"}, id="an author outside the groups"),
    pytest.param("/api/questions", {"blocking": "maybe"}, id="blocking that is no boolean"),
    pytest.param("/api/decisions", {"limit": "0"}, id="a limit below one"),
    pytest.param("/api/questions", {"q": f"{LONGEST_TEXT}x"}, id="words one past the longest"),
    pytest.param("/api/questions", {"status": ELEVEN_STATUSES}, id="one status past the most"),
    pytest.param("/api/tasks", {"module": ""}, id="a blank module"),
    pytest.param("/api/tasks", {"label": "Control Plane"}, id="a label in capitals with a space"),
    pytest.param("/api/questions", {"label": ""}, id="a blank label"),
    pytest.param("/api/decisions", {"label": f"{LONGEST_TEXT}x"}, id="a label one past the longest"),
]


@pytest.mark.parametrize(("path", "params"), REFUSED)
def test_collection__when_asked_with_a_parameter_its_query_does_not_take__then_it_answers_422_with_the_problem_body(
    list_project, path, params
):
    reply = api_client(list_project).get(path, params=params)
    assert (reply.status_code, reply.headers["content-type"], reply.json()) == (422, PROBLEM_MEDIA_TYPE, PROBLEM_422)


OPEN_OR_PARTIAL = ["Q-billing-9001", "Q-billing-9002", "Q-billing-9004", "Q-billing-9005", "Q-shipping-9001", "Q-shipping-9002"]
EVERY_QUESTION = ["Q-billing-9001", "Q-billing-9002", "Q-billing-9003", "Q-billing-9004", "Q-billing-9005", "Q-shipping-9001",
                  "Q-shipping-9002"]
FILTERED = [
    pytest.param("/api/tasks", {"module": "shipping"}, ["SHP-901"], id="tasks of a module"),
    pytest.param("/api/tasks", {"status": ["blocked", "done"]}, ["BIL-903", "BIL-904", "BIL-906", "BIL-907", "BIL-908"],
                 id="tasks in either of two statuses"),
    pytest.param("/api/tasks", {"iteration": "I1"}, ["BIL-901", "BIL-902", "BIL-905", "BIL-9010", "SHP-901"],
                 id="tasks of an iteration written as text, none without one"),
    pytest.param("/api/tasks", {"iteration": "3"}, ["BIL-907"], id="tasks of an iteration written as a number"),
    pytest.param("/api/tasks", {"retired": False},
                 ["BIL-901", "BIL-902", "BIL-903", "BIL-904", "BIL-905", "BIL-906", "BIL-907", "BIL-908", "BIL-9010", "SHP-901"],
                 id="tasks not retired: one in an iteration named retired and one with the four keys null among them"),
    pytest.param("/api/tasks", {"status": "done"}, ["BIL-904", "BIL-906"], id="done tasks, the marked one left out by default"),
    pytest.param("/api/tasks", {"status": "done", "retired": True}, ["BIL-904", "BIL-906", "BIL-911"],
                 id="done tasks with retired kept: the marked one comes back"),
    pytest.param("/api/tasks", {"iteration": "retired"}, ["BIL-906"], id="an iteration named retired retires nothing"),
    pytest.param("/api/questions", {"priority": "P0"}, ["Q-billing-9001"], id="a marked question left out by default"),
    pytest.param("/api/questions", {"priority": "P0", "retired": True}, ["Q-billing-9001", "Q-billing-9006"],
                 id="a marked question kept when retired is true"),
    pytest.param("/api/decisions", {"by": "lead", "retired": True}, ["D-L-9001", "D-L-9004", "D-L-9005"],
                 id="a decision with a partial mark kept when retired is true"),
    pytest.param("/api/records", {"id": "Q-billing-9006"}, [], id="a retired record asked by its id and no switch"),
    pytest.param("/api/records", {"id": "Q-billing-9006", "retired": True}, ["Q-billing-9006"], id="the same id with retired true"),
    pytest.param("/api/tasks", {"module": "billing", "status": "blocked"}, ["BIL-903", "BIL-907", "BIL-908"],
                 id="tasks of a module in a status"),
    pytest.param("/api/tasks", {"module": "billing", "status": "review"}, [], id="filters that match nothing"),
    pytest.param("/api/tasks", {"module": "shipping/../billing"}, [], id="a module that looks like a path"),
    pytest.param("/api/questions", {"module": "shipping"}, ["Q-shipping-9001", "Q-shipping-9002"], id="questions of a module"),
    pytest.param("/api/questions", {"status": ["open", "partial"]}, OPEN_OR_PARTIAL, id="open or partial questions"),
    pytest.param("/api/questions", {"priority": "P1"}, ["Q-billing-9002", "Q-shipping-9002"], id="questions of a priority"),
    pytest.param("/api/questions", {"priority": "none"}, ["Q-billing-9004", "Q-billing-9005"],
                 id="questions with P7 or no priority"),
    pytest.param("/api/questions", {"blocking": True}, ["Q-billing-9001", "Q-billing-9005", "Q-shipping-9002"],
                 id="blocking questions"),
    pytest.param("/api/questions", {"q": "bank invoices"}, ["Q-billing-9001"], id="two words apart in a title"),
    pytest.param("/api/questions", {"q": ".*"}, ["Q-billing-9004"], id="words that look like a pattern"),
    pytest.param("/api/questions", {"q": LONGEST_TEXT}, [], id="words of the longest length"),
    pytest.param("/api/questions", {"status": TEN_STATUSES}, EVERY_QUESTION, id="the most statuses"),
    pytest.param("/api/decisions", {"status": ["superseded", "revoked"]}, ["D-L-9002", "D-L-9003"], id="replaced decisions"),
    pytest.param("/api/decisions", {"by": "owner"}, ["D-T-9001"], id="decisions of the owner"),
    pytest.param("/api/decisions", {"by": "product"}, ["D-P-9001"], id="decisions of a product person"),
    pytest.param("/api/decisions", {"by": "lead"}, ["D-L-9001", "D-L-9004"], id="decisions of the lead, one with no author"),
    pytest.param("/api/decisions", {"by": "default"}, ["D-L-9002"], id="defaults"),
    pytest.param("/api/decisions", {"by": "inferred"}, ["D-L-9003"], id="inferred decisions"),
    pytest.param("/api/decisions", {"q": "fax"}, ["D-L-9003"], id="decisions by a word of the title"),
    pytest.param("/api/records", {"id": ["d-t-9001", "D-T-9001", "D-t-9001"]}, ["D-T-9001"], id="records of three spellings"),
    pytest.param("/api/records", {"id": "d-t-9001"}, [], id="a record id in lower case, which is not the id"),
    pytest.param("/api/tasks", {"label": "oauth2"}, ["BIL-901"], id="tasks whose labels carry a label"),
    pytest.param("/api/questions", {"label": "oauth2"}, ["Q-billing-9002", "Q-shipping-9001"],
                 id="questions whose tags carry it, one written in capitals and one as comma text"),
    pytest.param("/api/decisions", {"label": "oauth2"}, ["D-P-9001"], id="decisions whose tags carry it"),
    pytest.param("/api/tasks", {"label": "nothing-carries-this"}, [], id="a label no record carries"),
    pytest.param("/api/decisions", {"label": LONGEST_TEXT}, [], id="a label of the longest length, which nothing carries"),
    pytest.param("/api/questions", {"label": "strasse"}, [],
                 id="a tag that only case-folding would make the label, which the Label row never offers"),
    pytest.param("/api/tasks", {"label": "none"}, [],
                 id="a null item in a roadmap's labels, which the Label row never offers, so it is no label"),
    pytest.param("/api/tasks", {"label": "mailing"}, ["BIL-902"], id="a label beside a null item in the same list"),
]


@pytest.mark.parametrize(("path", "params", "ids"), FILTERED)
def test_collection__when_asked_with_filters__then_it_answers_exactly_the_records_every_filter_keeps(
    list_project, path, params, ids
):
    reply = api_client(list_project).get(path, params=params)
    assert (reply.status_code, ids_of(reply)) == (200, ids)


SORTED = [
    pytest.param("/api/tasks", {"module": "billing", "sort": "priority"},
                 ["BIL-901", "BIL-903", "BIL-902", "BIL-907", "BIL-904", "BIL-905", "BIL-906", "BIL-908", "BIL-9010"],
                 id="tasks by priority: numbers in number order (2 before 10), then text, then none"),
    pytest.param("/api/tasks", {"module": "billing", "sort": "created"},
                 ["BIL-901", "BIL-902", "BIL-903", "BIL-905", "BIL-906", "BIL-907", "BIL-908", "BIL-904", "BIL-9010"],
                 id="tasks by created day, the undated last"),
    pytest.param("/api/tasks", {"module": "billing", "sort": "-created"},
                 ["BIL-904", "BIL-901", "BIL-902", "BIL-903", "BIL-905", "BIL-906", "BIL-907", "BIL-908", "BIL-9010"],
                 id="tasks newest first, the undated still last"),
    pytest.param("/api/tasks", {"module": "billing", "sort": "id"},
                 ["BIL-901", "BIL-902", "BIL-903", "BIL-904", "BIL-905", "BIL-906", "BIL-907", "BIL-908", "BIL-9010"],
                 id="tasks by natural id, not text"),
    pytest.param("/api/questions", {"sort": "-blocking"},
                 ["Q-billing-9002", "Q-billing-9003", "Q-billing-9004", "Q-shipping-9001", "Q-billing-9001", "Q-billing-9005",
                  "Q-shipping-9002"], id="questions not blocking first"),
    pytest.param("/api/questions", {"sort": "-priority"},
                 ["Q-shipping-9001", "Q-billing-9003", "Q-billing-9002", "Q-shipping-9002", "Q-billing-9001", "Q-billing-9004",
                  "Q-billing-9005"], id="questions by priority, lowest first, P7 and none still last"),
    pytest.param("/api/questions", {"sort": "task"},
                 ["Q-billing-9003", "Q-billing-9002", "Q-billing-9001", "Q-billing-9004", "Q-billing-9005", "Q-shipping-9001",
                  "Q-shipping-9002"], id="questions by task, those with none last"),
    pytest.param("/api/decisions", {"sort": "-created"},
                 ["D-T-9001", "D-L-9001", "D-P-9001", "D-L-9003", "D-L-9002", "D-L-9004"], id="decisions newest first"),
    pytest.param("/api/decisions", {"sort": "by"},
                 ["D-L-9002", "D-T-9001", "D-P-9001", "D-L-9003", "D-L-9001", "D-L-9004"],
                 id="decisions by who decided, as written"),
]


@pytest.mark.parametrize(("path", "params", "ids"), SORTED)
def test_collection__when_asked_with_a_sort__then_it_answers_in_that_order_with_records_lacking_the_value_last(
    list_project, path, params, ids
):
    reply = api_client(list_project).get(path, params=params)
    assert (reply.status_code, ids_of(reply)) == (200, ids)


LIMITED = [
    pytest.param("/api/decisions", {"sort": "-created", "limit": 1}, ["D-T-9001"], id="a limit of one, after the sort"),
    pytest.param("/api/records", {"q": "payee", "limit": 3}, ["BIL-908", "Q-billing-9005", "D-P-9001"],
                 id="a limit equal to the records matched"),
]


@pytest.mark.parametrize(("path", "params", "ids"), LIMITED)
def test_collection__when_asked_with_a_limit__then_it_answers_only_the_first_records_of_its_ordered_list(
    list_project, path, params, ids
):
    reply = api_client(list_project).get(path, params=params)
    assert (reply.status_code, ids_of(reply)) == (200, ids)
