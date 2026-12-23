"""A task's checklist, worked out by the rule harness complete uses: the real harness CLI and the real app over HTTP on one real
memory, every expected verdict written by hand from the fixture's files, never computed by the code under test."""

from __future__ import annotations

import logging
from http import HTTPStatus
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from control_plane.tests.control_plane_runs import MEMORY_FOLDER, api_client, memory_locations
from control_plane.tests.record_memory import record_text
from kit.tests.roadmap_runs import MODULE, feature, harness_project, roadmap, roadmap_text, run_harness

FEATURE_ID = "BIL-971"
# Invented 40-hex revisions: the feature's head, and two it moved on from.
HEAD_REV, OLD_REV, OLDER_REV = "aa11" * 10, "bb22" * 10, "cc33" * 10
# The last item has no id, so neither harness complete nor the page gives it a verdict or a row.
ITEMS = [*(f"AC-BIL-{number}: The invoice keeps rule {number}" for number in range(1, 8)), "The invoice keeps its own currency"]
# EV number, criterion, artifact_rev, result: one item per state, in the order harness complete reads them. AC-BIL-6 and
# AC-BIL-7 each hold a pass and a fail at the head, in opposite orders, so only "the latest decides" gives both verdicts.
EVIDENCE = [(9701, "AC-BIL-1", OLD_REV, "fail"), (9702, "AC-BIL-1", HEAD_REV, "pass"), (9703, "AC-BIL-2", HEAD_REV, "fail"),
            (9704, "AC-BIL-3", HEAD_REV, "inconclusive"), (9705, "AC-BIL-5", OLDER_REV, "pass"), (9706, "AC-BIL-5", OLD_REV, "fail"),
            (9707, "AC-BIL-6", HEAD_REV, "fail"), (9708, "AC-BIL-6", HEAD_REV, "pass"), (9710, "AC-BIL-7", HEAD_REV, "pass"),
            (9711, "AC-BIL-7", HEAD_REV, "fail")]
PROPOSED = {"item": "AC-BIL-8: A paid invoice is locked", "question": "Q-billing-9130"}
SIBLING_ID = "BIL-972"
# Harness counts evidence by its criterion alone, so this record names the sibling and still decides AC-BIL-1.
FILED_UNDER_SIBLING = 9702
CHECKLIST_FEATURE = feature(FEATURE_ID, status="in_progress", artifact_rev=HEAD_REV, acceptance=ITEMS)
CHECKLIST_FILES = {
    "STANDARD.md": "# STANDARD\n",
    f"modules/{MODULE}/roadmap.json": roadmap_text(roadmap([CHECKLIST_FEATURE])),
    **{f"modules/{MODULE}/evidence/EV-{MODULE}-{number}.md": record_text(
        {"id": f"EV-{MODULE}-{number}", "feature": SIBLING_ID if number == FILED_UNDER_SIBLING else FEATURE_ID, "criterion": criterion,
         "artifact_rev": revision, "result": result}, "")
       for number, criterion, revision, result in EVIDENCE},
}
# What harness complete prints for the feature, byte for byte: its lists' order and the "<id> (<result>)" form included.
COMPLETE_REPORT = (
    "passed: ['AC-BIL-1', 'AC-BIL-6']\n"
    "missing: ['AC-BIL-4', 'AC-BIL-5']\n"
    "failing: ['AC-BIL-2 (fail)', 'AC-BIL-3 (inconclusive)', 'AC-BIL-7 (fail)']\n"
    "passes_review: false\n"
    "status: in_progress\n"
)
NOT_COMPLETE_EXIT = 1
# Each item's state and the evidence that decides it, by hand from EVIDENCE: the latest at the head, none for a missing item.
EXPECTED_ROWS = [("AC-BIL-1", "pass", "EV-billing-9702"), ("AC-BIL-2", "fail", "EV-billing-9703"), ("AC-BIL-3", "inconclusive", "EV-billing-9704"),
                 ("AC-BIL-4", "missing", None), ("AC-BIL-5", "missing", None), ("AC-BIL-6", "pass", "EV-billing-9708"),
                 ("AC-BIL-7", "fail", "EV-billing-9711")]
# Each item's other evidence, newest first, as (id, revision, result), by hand from EVIDENCE.
EXPECTED_FOLDS = {"AC-BIL-1": [("EV-billing-9701", OLD_REV, "fail")], "AC-BIL-2": [], "AC-BIL-3": [], "AC-BIL-4": [],
                  "AC-BIL-5": [("EV-billing-9706", OLD_REV, "fail"), ("EV-billing-9705", OLDER_REV, "pass")],
                  "AC-BIL-6": [("EV-billing-9707", HEAD_REV, "fail")], "AC-BIL-7": [("EV-billing-9710", HEAD_REV, "pass")]}
SHIPPING = "shipping"  # sorts after billing, so the reversed search reads its roadmap first
LOCKED_MODE = 0o000  # a folder no one may list or enter, so harness cannot tell whether it holds a roadmap
NO_FRONT_MATTER = {f"modules/{MODULE}/evidence/EV-{MODULE}-9709.md": "A note with no front matter.\n"}
NO_FRONT_MATTER_ERROR = "SystemExit"  # harness refuses the file by name, by hand from Memory.record
NO_FRONT_MATTER_MESSAGE = "has no frontmatter"


def checklist_of(client: TestClient, feature_id: str) -> list[dict] | None:
    reply = client.get(f"/api/tasks/{feature_id}", params={"checklist": "true"})
    assert reply.status_code == HTTPStatus.OK, reply.text
    return reply.json()["checklist"]


def rows_of(client: TestClient, feature_id: str) -> list[tuple] | None:
    checklist = checklist_of(client, feature_id)
    return None if checklist is None else [(row["id"], row["state"], row["deciding"] and row["deciding"]["id"]) for row in checklist]


def page_client(project: Path) -> TestClient:
    return api_client(memory_locations(project, project / MEMORY_FOLDER))


def test_task_checklist__when_its_items_are_in_every_state__then_the_page_and_harness_complete_give_the_same_verdicts(
    tmp_path: Path, git_environ: dict[str, str]
):
    project = harness_project(tmp_path, git_environ, CHECKLIST_FILES)

    completed = run_harness(project, git_environ, ["complete", MODULE, FEATURE_ID])
    rows = rows_of(page_client(project), FEATURE_ID)

    assert (completed.exit_code, completed.stdout) == (NOT_COMPLETE_EXIT, COMPLETE_REPORT), completed.stderr
    assert rows == EXPECTED_ROWS


def test_task_checklist__when_an_item_has_other_evidence__then_its_fold_holds_it_newest_first_with_revision_and_result(
    tmp_path: Path, git_environ: dict[str, str]
):
    checklist = checklist_of(page_client(harness_project(tmp_path, git_environ, CHECKLIST_FILES)), FEATURE_ID)

    assert {row["id"]: [(run["id"], run["artifact_rev"], run["result"]) for run in row["older"]] for row in checklist} == EXPECTED_FOLDS


def test_task_checklist__when_an_item_is_proposed__then_it_is_the_last_row_with_no_verdict_and_the_other_rows_keep_theirs(
    tmp_path: Path, git_environ: dict[str, str]
):
    proposing = roadmap([{**CHECKLIST_FEATURE, "proposed_acceptance": [PROPOSED]}])
    project = harness_project(tmp_path, git_environ, {**CHECKLIST_FILES, f"modules/{MODULE}/roadmap.json": roadmap_text(proposing)})

    assert rows_of(page_client(project), FEATURE_ID) == [*EXPECTED_ROWS, ("AC-BIL-8", None, None)]


@pytest.mark.parametrize(("extra_files", "locked_folders", "expected"), [
    pytest.param(NO_FRONT_MATTER, [], {FEATURE_ID: None}, id="an evidence file with no front matter"),
    pytest.param({f"modules/{MODULE}/roadmap.json": roadmap_text(roadmap([CHECKLIST_FEATURE, feature(SIBLING_ID, acceptance=[9])]))}, [],
                 {SIBLING_ID: None, FEATURE_ID: EXPECTED_ROWS}, id="a number as a sibling's acceptance item"),
    pytest.param({f"modules/{SHIPPING}/roadmap.json": "{not json\n"}, [], {FEATURE_ID: EXPECTED_ROWS},
                 id="a roadmap that is not JSON in a module searched first"),
    pytest.param({f"modules/{SHIPPING}/roadmap.json": "{not json\n"}, [f"modules/{SHIPPING}"], {FEATURE_ID: None},
                 id="a module folder harness cannot read"),
])
def test_task_checklist__when_harness_cannot_work_through_some_records__then_only_the_features_they_reach_have_none(
    tmp_path: Path, git_environ: dict[str, str], extra_files: dict[str, str], locked_folders: list[str],
    expected: dict[str, list[tuple] | None]
):
    project = harness_project(tmp_path, git_environ, {**CHECKLIST_FILES, **extra_files})
    for folder in locked_folders:
        (project / MEMORY_FOLDER / folder).chmod(LOCKED_MODE)
    client = page_client(project)

    assert {feature_id: rows_of(client, feature_id) for feature_id in expected} == expected


def test_task_checklist__when_harness_cannot_work_through_a_feature__then_the_log_names_the_error_type_and_not_its_message(
    tmp_path: Path, git_environ: dict[str, str], caplog: pytest.LogCaptureFixture
):
    client = page_client(harness_project(tmp_path, git_environ, {**CHECKLIST_FILES, **NO_FRONT_MATTER}))

    with caplog.at_level(logging.WARNING):
        checklist = checklist_of(client, FEATURE_ID)
    logged = "\n".join(record.getMessage() for record in caplog.records if record.levelno == logging.WARNING)

    assert (checklist, NO_FRONT_MATTER_ERROR in logged, NO_FRONT_MATTER_MESSAGE in logged) == (None, True, False), logged
