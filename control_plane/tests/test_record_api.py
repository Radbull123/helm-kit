"""A record kind's collection and record address, entered over HTTP through the real app on a real memory folder; every
expected reply is written by hand from the fixture's files, never computed by the code under test."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from control_plane.tests.control_plane_runs import MEMORY_FOLDER, api_client, memory_locations
from control_plane.tests.record_memory import (COMMITTED_AT, FIXED_DATE_ENVIRON, LONG_GOAL, LONG_TEXT, LONG_TITLE, MODULE,
                                               RECORD_MEMORY_FILES, ROADMAP, UNTITLED_STATEMENT, record_text)
from kit.tests.helm_kit_runs import git_lines, make_repo, write_files

TASK_FIELDS = {"iteration": "I1", "priority": 2, "depends_on": [], "decision_refs": ["D-T-9001"], "passes_review": False,
               "acceptance": ["Every invoice carries a yearly number"], "legacy_ids": [], "labels": None, "severity": None,
               "bottom_line": None,
               "iteration_goal": LONG_GOAL}
QUESTION_FIELDS = {"id": "Q-billing-9001", "status": "answered", "module": "billing", "priority": "P1", "blocking": "true",
                   "feature": "BIL-901", "tags": ["numbering", "invoices"], "recorded_at": "2026-03-01T09:00:00Z",
                   "recorded_by": "claude-code", "source": "chat 2026-03-01", "place": "archive"}
DECISION_FIELDS = {"id": "D-T-9001", "recorded_by": "claude-code", "source": "chat 2026-03-02",
                   "bottom_line": "Invoices carry a yearly number, starting at 1 each January.", "question": "Q-billing-9001",
                   "modules": ["billing"], "category": "domain", "desk": "owner", "decided_by": "human:owner",
                   "status": "active", "precedents": [], "tags": ["numbering"], "recorded_at": "2026-03-02T10:15:00Z"}
ESCALATION_FIELDS = {"id": "E-9001", "status": "open", "question": "Q-billing-9001", "module": "billing",
                     "recorded_at": "2026-03-01T12:00:00Z", "recorded_by": "claude-code", "source": "chat 2026-03-01"}
EVIDENCE_FIELDS = {"id": "EV-billing-9001", "feature": "BIL-901", "criterion": "Every invoice carries a yearly number",
                   "result": "pass", "recorded_at": "2026-03-03T08:00:00Z", "recorded_by": "claude-code",
                   "source": "noted while reading A-billing-9001"}
ACTION_FIELDS = {"id": "A-billing-9001", "kind": "deploy", "target": "staging", "status": "succeeded",
                 "recorded_at": "2026-03-04T08:00:00Z", "recorded_by": "claude-code", "source": "deploy log"}
UNTITLED_DECISION_FIELDS = {"id": "D-T-9002", "status": "pending-review", "category": "process", "decided_by": "lead",
                            "recorded_at": "2026-03-05T09:00:00Z", "recorded_by": "claude-code", "source": "chat 2026-03-05"}


def summary(record_id, kind, title, status, recorded_at, fields, created_at=None, created_source="recorded_at", statement=None, module="billing"):
    """A summary as a reply carries it; created_at is recorded_at unless the record is dated another way."""
    return {"id": record_id, "kind": kind, "module": module, "title": title, "statement": statement, "status": status,
            "recorded_at": recorded_at, "created_at": created_at or recorded_at, "created_source": created_source, "fields": fields,
            "settled_by": None}


TASK = summary("BIL-901", "task", LONG_TITLE, "in_progress", None, TASK_FIELDS, COMMITTED_AT, "git")
QUESTION = summary("Q-billing-9001", "question", "How are invoices numbered?", "answered", "2026-03-01T09:00:00Z", QUESTION_FIELDS,
                   COMMITTED_AT, "git")
DECISION = summary("D-T-9001", "decision", "Invoices are numbered per year", "active", "2026-03-02T10:15:00Z", DECISION_FIELDS,
                   statement="Number invoices per calendar year, as #12 does.")
UNTITLED_DECISION = summary("D-T-9002", "decision", None, "pending-review", "2026-03-05T09:00:00Z", UNTITLED_DECISION_FIELDS,
                            statement=UNTITLED_STATEMENT, module="")
ESCALATION = summary("E-9001", "escalation", "Which year starts the count?", "open", "2026-03-01T12:00:00Z", ESCALATION_FIELDS)
EVIDENCE = summary("EV-billing-9001", "evidence", None, None, "2026-03-03T08:00:00Z", EVIDENCE_FIELDS)
ACTION = summary("A-billing-9001", "action", None, "succeeded", "2026-03-04T08:00:00Z", ACTION_FIELDS)


def related(relation, record):
    return {"relation": relation, **record}


def ref(record_id, kind):
    return {"id": record_id, "kind": kind}


EXPECTED_REPLIES = {
    "/api/tasks/BIL-901": {**TASK, "sections": [], "answer": None,
        "related": [related("decisions", DECISION), related("evidence", EVIDENCE), related("questions", QUESTION)],
        "mentions": [ref("D-T-9001", "decision")], "acceptance_mentions": [], "prs": [], "checklist": None, "brief": None},
    "/api/questions/Q-billing-9001": {**QUESTION, "sections": [{"name": "Question", "text": "Per year or per customer?"}],
        "answer": {"decision": "D-T-9001", "replaced": None, "answered_by": "human:owner",
                   "answered_at": "2026-03-02T10:00:00Z", "text": LONG_TEXT},
        "related": [related("decisions", DECISION), related("escalations", ESCALATION), related("tasks", TASK)],
        "mentions": [ref("BIL-901", "task"), ref("D-T-9001", "decision")], "acceptance_mentions": [], "prs": [], "checklist": None, "brief": None},
    "/api/decisions/D-T-9001": {**DECISION,
        "sections": [{"name": None, "text": "Recorded from the billing review."},
                     {"name": "Decision", "text": "Number invoices per calendar year, as #12 does."},
                     {"name": "Why", "text": "Q-billing-9001 asked it."}, {"name": "Alternatives", "text": "none"},
                     {"name": "Notes", "text": LONG_TEXT}],
        "answer": None, "related": [related("questions", QUESTION), related("tasks", TASK)],
        "mentions": [ref("Q-billing-9001", "question")], "acceptance_mentions": [], "prs": [12], "checklist": None, "brief": None},
    "/api/decisions/D-T-9002": {**UNTITLED_DECISION, "sections": [{"name": "Decision", "text": UNTITLED_STATEMENT}], "answer": None,
        "related": [], "mentions": [], "acceptance_mentions": [], "prs": [], "checklist": None, "brief": None},
    "/api/escalations/E-9001": {**ESCALATION, "sections": [{"name": "Options", "text": "none"}, {"name": "Decision", "text": "Start counting in 2026."}],
                                "answer": None, "related": [related("questions", QUESTION)], "mentions": [ref("Q-billing-9001", "question")], "acceptance_mentions": [], "prs": [], "checklist": None, "brief": None},
    "/api/evidence/EV-billing-9001": {**EVIDENCE, "sections": [], "answer": None, "related": [related("tasks", TASK)],
        "mentions": [ref("A-billing-9001", "action"), ref("BIL-901", "task")], "acceptance_mentions": [], "prs": [], "checklist": None, "brief": None},
    "/api/actions/A-billing-9001": {**ACTION, "sections": [], "answer": None, "related": [], "mentions": [], "acceptance_mentions": [], "prs": [], "checklist": None, "brief": None},
}


@pytest.mark.parametrize("path", list(EXPECTED_REPLIES))
def test_record_resource__when_asked_at_its_address__then_it_answers_the_record_whole(record_project, path):
    reply = api_client(record_project).get(path)
    assert (reply.status_code, reply.json()) == (200, EXPECTED_REPLIES[path])


DECISION_ID = "D-T-9101"
DECISION_PATH = f"/api/decisions/{DECISION_ID}"
NO_DECISION_SECTION = "## Why\nQ-billing-9001 asked it.\n"
TITLE_CASES = [
    pytest.param("Invoices are numbered per year", "## Decision\nNumber invoices per calendar year.\n",
                 "Invoices are numbered per year", id="a title of its own"),
    pytest.param("Number invoices per calendar year.", "## Decision\nNumber invoices\nper  calendar year.\n",
                 None, id="its statement over two lines with a doubled space"),
    pytest.param("Number invoices per calendar year", "## Decision\nNumber invoices per calendar year.\n",
                 "Number invoices per calendar year", id="its statement without the final period"),
    pytest.param("Invoices are numbered per year", NO_DECISION_SECTION, "Invoices are numbered per year", id="no statement to repeat"),
]


def decision_client(tmp_path: Path, git_environ: dict[str, str], heading: str, body: str) -> TestClient:
    """A client of a memory holding one decision whose file writes this heading and body."""
    files = {"STANDARD.md": "# STANDARD\n",
             f"decisions/{DECISION_ID}.md": record_text({"id": DECISION_ID, "status": "active"}, f"# {DECISION_ID} · {heading}\n\n{body}")}
    workspace = tmp_path / "project"
    memory = make_repo(workspace / MEMORY_FOLDER, git_environ, files)
    return api_client(memory_locations(workspace, memory))


@pytest.mark.parametrize(("heading", "body", "title"), TITLE_CASES)
def test_decision_reply__when_its_heading_only_repeats_its_statement__then_title_is_null_else_it_is_the_heading_title(
    tmp_path: Path, git_environ: dict[str, str], heading: str, body: str, title: str | None
):
    reply = decision_client(tmp_path, git_environ, heading, body).get(DECISION_PATH)
    assert (reply.status_code, reply.json().get("title", "no such field")) == (200, title)


def test_decision_reply__when_it_has_no_decision_section__then_statement_is_null(tmp_path: Path, git_environ: dict[str, str]):
    reply = decision_client(tmp_path, git_environ, "Invoices are numbered per year", NO_DECISION_SECTION).get(DECISION_PATH)
    assert (reply.status_code, reply.json().get("statement", "no such field")) == (200, None)


@pytest.mark.parametrize(("project_fixture", "collection", "ids"),
                         [("record_project", "decisions", ["D-T-9001", "D-T-9002"]), ("memory_project", "escalations", []),
                          ("record_project", "tasks", ["BIL-901"])],
                         ids=["two of the kind and others", "a kind with no record", "a task, listed with no checklist as its address gives none"])
def test_collection__when_asked__then_it_lists_exactly_its_kind_each_as_its_own_address_answers_it(
    request, project_fixture, collection, ids
):
    client = api_client(request.getfixturevalue(project_fixture))
    listed = client.get(f"/api/{collection}").json()["items"]
    assert [item["id"] for item in listed] == ids
    assert listed == [client.get(f"/api/{collection}/{record_id}").json() for record_id in ids]


def test_record_resource__when_asked_under_another_kind_s_collection__then_it_redirects_permanently_to_its_own(record_project):
    client = api_client(record_project)
    moved = client.get("/api/tasks/D-T-9001", follow_redirects=False)
    unknown = client.get("/api/tasks/D-T-9999", follow_redirects=False)
    assert (moved.status_code, moved.headers.get("location"), moved.headers.get("cache-control")) == (
        308, "/api/decisions/D-T-9001", "no-store")
    assert (unknown.status_code, "location" in unknown.headers) == (404, False)


def test_record_mentions__when_an_id_starts_the_second_line_of_a_field_value__then_it_is_mentioned(
    tmp_path: Path, git_environ: dict[str, str]
):
    two_line_item = "Every invoice follows D-T-9002\nD-T-9001 numbers it per year"
    feature = {**ROADMAP["features"][0], "decision_refs": [], "acceptance": [two_line_item]}
    files = {**RECORD_MEMORY_FILES, f"modules/{MODULE}/roadmap.json": json.dumps({**ROADMAP, "features": [feature]}) + "\n"}
    workspace = tmp_path / "project"
    memory = make_repo(workspace / MEMORY_FOLDER, git_environ, files)
    reply = api_client(memory_locations(workspace, memory)).get("/api/tasks/BIL-901").json()
    assert reply["mentions"] == [ref("D-T-9001", "decision"), ref("D-T-9002", "decision")]


def test_record_mentions__when_a_text_names_a_question_or_decision_id_the_cli_writes__then_it_is_mentioned(
    tmp_path: Path, git_environ: dict[str, str]
):
    item = "Asks Q-shop-2-9101, follows D-CEO-9101, D-T-10000 and Q-billing-9101-followup"
    feature = {**ROADMAP["features"][0], "decision_refs": [], "acceptance": [item]}
    files = {**RECORD_MEMORY_FILES, f"modules/{MODULE}/roadmap.json": json.dumps({**ROADMAP, "features": [feature]}) + "\n",
             "inbox/helm/Q-shop-2-9101.md": asking_question("Q-shop-2-9101", "Which carrier ships it?"),
             "inbox/helm/Q-billing-9101.md": asking_question("Q-billing-9101", "Which year starts the count?"),
             "decisions/D-CEO-9101.md": record_text({"id": "D-CEO-9101", "status": "active", "recorded_at": "2026-03-06T09:00:00Z",
                                                     "recorded_by": "claude-code", "source": "chat 2026-03-06"},
                                                    "# D-CEO-9101 · Invoices go out on Mondays\n\n## Decision\nSend them on Mondays.\n"),
             "decisions/D-T-10000.md": record_text({"id": "D-T-10000", "status": "active", "recorded_at": "2026-03-06T10:00:00Z",
                                                    "recorded_by": "claude-code", "source": "chat 2026-03-06"},
                                                   "# D-T-10000 · Invoices carry a year\n\n## Decision\nNumber them per year.\n")}
    workspace = tmp_path / "project"
    memory = make_repo(workspace / MEMORY_FOLDER, git_environ, files)
    reply = api_client(memory_locations(workspace, memory)).get("/api/tasks/BIL-901").json()
    assert reply["mentions"] == [ref("D-CEO-9101", "decision"), ref("D-T-10000", "decision"), ref("Q-billing-9101", "question"), ref("Q-shop-2-9101", "question")]


SHIPPING = "shipping"


def acceptance_roadmap(module: str, holders: dict[str, list[str]]) -> str:
    """A module's roadmap whose tasks hold these acceptance items."""
    features = [{"id": task_id, "title": f"Task {task_id}", "status": "pending", "acceptance": items}
                for task_id, items in holders.items()]
    return json.dumps({"module": module, "features": features}) + "\n"


def asking_question(question_id: str, text: str) -> str:
    return record_text({"id": question_id, "status": "open", "module": MODULE, "recorded_at": "2026-03-01T09:00:00Z",
                        "recorded_by": "claude-code", "source": "chat 2026-03-01"},
                       f"# {question_id} · Which items does this touch?\n\n## Question\n{text}\n")


# Natural id order differs from plain order where it matters: BIL-9 before BIL-10, SHP-9 before SHP-10.
ACCEPTANCE_FILES = {
    "STANDARD.md": "# STANDARD\n",
    f"modules/{MODULE}/roadmap.json": acceptance_roadmap(MODULE, {
        "BIL-9": ["AC-TWO-1: Two billing tasks hold this item"],
        "BIL-10": ["AC-TWO-1: Two billing tasks hold this item"],
        "BIL-20": ["AC-ONE-1: A billing task and a shipping task hold this item"]}),
    f"modules/{SHIPPING}/roadmap.json": acceptance_roadmap(SHIPPING, {
        "AAA-1": ["AC-ONE-1: A billing task and a shipping task hold this item"],
        "SHP-1": ["AC-SHP-1: Every parcel carries a label"],
        "SHP-9": ["AC-NONE-1: Two shipping tasks hold this item"],
        "SHP-10": ["AC-NONE-1: Two shipping tasks hold this item"]}),
    "inbox/helm/Q-billing-9101.md": asking_question("Q-billing-9101", "Does the label rule (AC-SHP-1). still hold?"),
    "inbox/helm/Q-billing-9102.md": asking_question("Q-billing-9102", "Is AC-GONE-1 still wanted?"),
    "inbox/helm/Q-billing-9103.md": asking_question("Q-billing-9103", "Do AC-TWO-1, AC-ONE-1 and AC-NONE-1 still hold?"),
}


def acceptance_client(tmp_path: Path, git_environ: dict[str, str]) -> TestClient:
    """A client of a memory whose tasks in two modules hold acceptance items that three questions name."""
    workspace = tmp_path / "project"
    memory = make_repo(workspace / MEMORY_FOLDER, git_environ, ACCEPTANCE_FILES)
    return api_client(memory_locations(workspace, memory))


def test_record_mentions__when_a_text_names_an_acceptance_id_another_task_holds__then_the_reply_names_it_with_that_task(
    tmp_path: Path, git_environ: dict[str, str]
):
    reply = acceptance_client(tmp_path, git_environ).get("/api/questions/Q-billing-9101").json()
    assert reply["acceptance_mentions"] == [{"id": "AC-SHP-1", "task": "SHP-1"}]


@pytest.mark.parametrize("path", [
    pytest.param("/api/questions/Q-billing-9102", id="held by no task"),
    pytest.param("/api/tasks/SHP-1", id="held only by the record itself"),
])
def test_record_mentions__when_no_other_task_holds_a_named_acceptance_id__then_the_reply_leaves_it_out(
    tmp_path: Path, git_environ: dict[str, str], path: str
):
    reply = acceptance_client(tmp_path, git_environ).get(path)
    assert (reply.status_code, reply.json()["acceptance_mentions"]) == (200, [])


@pytest.mark.parametrize(("acceptance_id", "task"), [
    pytest.param("AC-TWO-1", "BIL-9", id="two holders in the record's module, the lower by natural id"),
    pytest.param("AC-ONE-1", "BIL-20", id="one holder in the module, though another sorts lower"),
    pytest.param("AC-NONE-1", "SHP-9", id="no holder in the module, the lowest by natural id"),
])
def test_record_mentions__when_several_tasks_hold_an_acceptance_id__then_the_holder_is_the_record_s_module_else_the_lowest_id(
    tmp_path: Path, git_environ: dict[str, str], acceptance_id: str, task: str
):
    reply = acceptance_client(tmp_path, git_environ).get("/api/questions/Q-billing-9103").json()
    assert [item["task"] for item in reply["acceptance_mentions"] if item["id"] == acceptance_id] == [task]


# Id, status and what outcome_of writes; "null" is how the action template writes a request.
SETTLING_ACTIONS = {
    "A-billing-9101": ("requested", "null"),
    "A-billing-9102": ("succeeded", "A-billing-9101"),  # settles 9101
    "A-billing-9103": ("requested", "null"),  # nothing names it (9104 names an id no record has, not this one)
    "A-billing-9104": ("failed", "A-billing-9999"),  # names an id no record has
    "A-billing-9105": ("requested", "null"),
    "A-billing-9106": ("uncertain", "A-billing-9105"),  # the harness shape: an outcome that is not final...
    "A-billing-9110": ("succeeded", "A-billing-9106"),  # ...settled by a later outcome that names it
    "A-billing-9107": ("requested", "null"),
    "A-billing-9108": ("failed", "[A-billing-9107]"),  # names 9107 only inside a list
    "A-billing-9109": ("requested", "A-billing-9109"),  # names itself
    "A-billing-9111": ("requested", "null"),
    "A-billing-9112": ("", "A-billing-9111"),  # names 9111 but writes no status
}


def action_text(action_id: str, status: str, outcome_of: str) -> str:
    return record_text({"id": action_id, "kind": "deploy", "target": "staging", "status": status, "outcome_of": outcome_of,
                        "recorded_at": "2026-03-04T08:00:00Z", "recorded_by": "claude-code", "why": "part of the BIL-901 release"}, "")


SETTLING_FILES = {
    "STANDARD.md": "# STANDARD\n",
    f"modules/{MODULE}/roadmap.json": acceptance_roadmap(MODULE, {"BIL-901": []}),
    **{f"modules/{MODULE}/actions/{action_id}.md": action_text(action_id, status, outcome_of)
       for action_id, (status, outcome_of) in SETTLING_ACTIONS.items()},
}


def settling_client(tmp_path: Path, git_environ: dict[str, str]) -> TestClient:
    """A client of a memory whose one task has twelve actions: a settled request and the malformed pairs around it."""
    workspace = tmp_path / "project"
    memory = make_repo(workspace / MEMORY_FOLDER, git_environ, SETTLING_FILES)
    return api_client(memory_locations(workspace, memory))


def task_row(client: TestClient, action_id: str) -> dict:
    """The action's row among its task's related records, as the task's page reads it."""
    return next(row for row in client.get("/api/tasks/BIL-901").json()["related"] if row["id"] == action_id)


def state_of(reply: dict) -> dict:
    return {"status": reply["status"], "settled_by": reply["settled_by"]}


def test_action_reply__when_another_action_s_outcome_of_names_it_while_requested__then_it_and_its_task_row_carry_that_action_s_status_and_name_it(
    tmp_path: Path, git_environ: dict[str, str]
):
    client = settling_client(tmp_path, git_environ)
    own = client.get("/api/actions/A-billing-9101")
    expected = {"status": "succeeded", "settled_by": ref("A-billing-9102", "action")}
    assert (own.status_code, state_of(own.json()), state_of(task_row(client, "A-billing-9101"))) == (200, expected, expected)


def test_action_reply__when_outcomes_chain_request_then_uncertain_then_succeeded__then_each_open_link_carries_the_last_status_and_names_the_last_action(
    tmp_path: Path, git_environ: dict[str, str]
):
    client = settling_client(tmp_path, git_environ)
    expected = {"status": "succeeded", "settled_by": ref("A-billing-9110", "action")}
    states = [state_of(client.get(f"/api/actions/{action_id}").json()) for action_id in ("A-billing-9105", "A-billing-9106")]
    assert states + [state_of(task_row(client, "A-billing-9105"))] == [expected, expected, expected]


@pytest.mark.parametrize(("action_id", "status"), [
    pytest.param("A-billing-9103", "requested", id="a request nothing names"),
    pytest.param("A-billing-9104", "failed", id="an outcome naming an unknown id"),
    pytest.param("A-billing-9107", "requested", id="a request named only inside a list"),
    pytest.param("A-billing-9109", "requested", id="a request whose outcome_of names itself"),
    pytest.param("A-billing-9111", "requested", id="a request named only by an outcome with no status"),
])
def test_action_reply__when_no_other_action_settles_it__then_it_and_its_task_row_carry_its_own_status_and_no_settler(
    tmp_path: Path, git_environ: dict[str, str], action_id: str, status: str
):
    client = settling_client(tmp_path, git_environ)
    own = client.get(f"/api/actions/{action_id}")
    expected = {"status": status, "settled_by": None}
    assert (own.status_code, state_of(own.json()), state_of(task_row(client, action_id))) == (200, expected, expected)


DATED_QUESTION = "Q-billing-9301"
DATED_PATH = f"/api/questions/{DATED_QUESTION}"
# Each later commit of the question: its day, the folder its file is in from then on, and its status.
LATER_COMMITS = [("2026-02-03", "", "open"), ("2026-02-04", "processing/", "open"), ("2026-02-05", "archive/", "answered")]


def dated_question(status: str, recorded_at: str) -> str:
    return record_text({"id": DATED_QUESTION, "status": status, "module": MODULE, "recorded_at": recorded_at},
                       f"# {DATED_QUESTION} · Who signs the invoices?\n\n## Question\nWho signs?\n")


def created_of(client: TestClient) -> tuple[str, str]:
    reply = client.get(DATED_PATH).json()
    return reply["created_at"], reply["created_source"]


def test_question_reply__when_later_commits_revise_and_move_it__then_created_at_stays_the_date_of_its_first_commit(
    tmp_path: Path, git_environ: dict[str, str]
):
    asked = {"STANDARD.md": "# STANDARD\n", f"inbox/helm/{DATED_QUESTION}.md": dated_question("open", "2026-02-01T07:00:00Z")}
    memory = make_repo(tmp_path / "project" / MEMORY_FOLDER, {**git_environ, **FIXED_DATE_ENVIRON}, asked)
    locations = memory_locations(tmp_path / "project", memory)
    open_page = api_client(locations)
    created = [created_of(open_page)]

    held = memory / "inbox" / "helm" / f"{DATED_QUESTION}.md"
    for day, folder, status in LATER_COMMITS:
        held.unlink()
        held = memory / "inbox" / "helm" / folder / f"{DATED_QUESTION}.md"
        held.parent.mkdir(exist_ok=True)
        held.write_text(dated_question(status, f"{day}T09:00:00Z"))
        moment = {"GIT_AUTHOR_DATE": f"{day}T09:00:00Z", "GIT_COMMITTER_DATE": f"{day}T09:00:00Z"}
        git_lines(memory, git_environ, "add", "--all")
        git_lines(memory, {**git_environ, **moment}, "commit", "--quiet", "-m", f"{day} {status}")
    created += [created_of(open_page), created_of(api_client(locations))]  # only the new commits read, then the whole history

    assert created == [(COMMITTED_AT, "git")] * 3


def test_question_reply__when_no_commit_holds_it_yet__then_created_at_is_its_recorded_at(tmp_path: Path, git_environ: dict[str, str]):
    memory = make_repo(tmp_path / "project" / MEMORY_FOLDER, git_environ, {"STANDARD.md": "# STANDARD\n"})
    write_files(memory, {f"inbox/helm/{DATED_QUESTION}.md": dated_question("open", "2026-02-01T07:00:00Z")})

    assert created_of(api_client(memory_locations(tmp_path / "project", memory))) == ("2026-02-01T07:00:00Z", "recorded_at")
