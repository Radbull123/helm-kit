"""Checklist items that wait on a feature for the owner's answer: `harness ask --propose` puts them there, and
`harness answer --approve-items` settles them (STANDARD §6.10).

Each rule is entered by the real command in its own process, over a real git memory.
"""

from __future__ import annotations

from functools import partial

import pytest

from kit.tests.conversation_runs import memory_tree, record_tag, run_owner_answer, run_owner_call, run_owner_status
from kit.tests.helm_kit_runs import git_lines
from kit.tests.roadmap_runs import (
    ITERATION,
    MEMORY_FOLDER,
    MODULE,
    OWNER,
    checklist_project,
    decided,
    decision_file,
    feature_of,
    memory_commit_count,
    proposed,
    ran,
    run_writing_nothing,
)

FEATURE_ID = "BIL-001"
ROADMAP_FILE = f"modules/{MODULE}/roadmap.json"
QUESTION_ID = "Q-billing-0002"  # the next free number: memory_files holds Q-billing-0001
HELD = "AC-BIL-1: Numbers restart each year"
LOCKED = "A paid invoice is locked"
LATE = "A late invoice says so"
LOCKED_ITEM, LATE_ITEM = f"AC-BIL-2: {LOCKED}", f"AC-BIL-3: {LATE}"  # the ids the CLI gives beside HELD
REVISION = "a" * 40
EVIDENCE_FILE = f"modules/{MODULE}/evidence/EV-{MODULE}-0001.md"


def evidence_file(criterion: str) -> dict[str, str]:
    return {EVIDENCE_FILE: f"---\nid: EV-{MODULE}-0001\ncriterion: {criterion}\nresult: pass\nartifact_rev: {REVISION}\n---\n# EV-{MODULE}-0001\n"}


def owner_decision(title: str) -> dict[str, str]:
    return {"decisions/D-T-0002.md": decision_file("D-T-0002", MODULE, "", title)}


# Red when `new_items` reads one place fewer for the highest number, or `ask` writes the list in a commit of its own.
@pytest.mark.parametrize(("setup", "waiting", "first_number"), [
    pytest.param({"acceptance": ["AC-BIL-5: Numbers restart each year"]}, [], 6, id="an item on the checklist"),
    pytest.param({}, ["An earlier proposal"], 2, id="an item that waits"),
    pytest.param({"files": evidence_file("AC-BIL-7")}, [], 8, id="evidence"),
    pytest.param({"files": owner_decision("BIL-001 took AC-BIL-9 and drops it")}, [], 10, id="a decision"),
    pytest.param({"files": owner_decision("BIL-001 takes AC-BIL-5/6")}, [], 7, id="a decision's shorthand"),
])
def test_ask__when_it_proposes_items__then_one_commit_holds_the_question_and_each_item_under_an_id_nobody_used(tmp_path, git_environ, setup, waiting, first_number):
    project = checklist_project(tmp_path, git_environ, **setup)
    if waiting:
        proposed(project, git_environ, *waiting)
    before, commits_before = feature_of(project, FEATURE_ID), memory_commit_count(project, git_environ)

    asked = proposed(project, git_environ, LOCKED, LATE)

    assert asked.items == [f"AC-BIL-{first_number}: {LOCKED}", f"AC-BIL-{first_number + 1}: {LATE}"]
    waiting_now = [*before.get("proposed_acceptance", []), *({"item": item, "question": asked.question_id} for item in asked.items)]
    assert feature_of(project, FEATURE_ID) == {**before, "proposed_acceptance": waiting_now}
    assert memory_commit_count(project, git_environ) == commits_before + 1
    assert git_lines(project / MEMORY_FOLDER, git_environ, "show", "--name-only", "--format=", "HEAD") == [f"inbox/helm/{asked.question_id}.md", ROADMAP_FILE]


# Red when the check a case names is deleted.
@pytest.mark.parametrize(("setup", "flags", "refusal"), [
    pytest.param({"status": "done"}, ["--feature", FEATURE_ID], "BIL-001 is done, so its checklist takes no change", id="a done feature"),
    pytest.param({}, [], "--propose needs --feature with one feature id", id="no feature"),
    pytest.param({}, ["--feature", "BIL-001,BIL-002"], "--propose needs --feature with one feature id", id="two features"),
    pytest.param({}, ["Q-billing-0001", "--feature", FEATURE_ID], "--propose goes with a new question", id="an existing question"),
    pytest.param({}, ["--feature", FEATURE_ID, f"--propose={LOCKED}"], "BIL-001 already holds this text as AC-BIL-2", id="one text twice"),
    pytest.param({}, ["--feature", FEATURE_ID, "--category", "risk-accepted"], "a risk-accepted or authorization question takes no --propose", id="a question a click cannot settle"),
    pytest.param({}, ["--feature", FEATURE_ID, "--kind", "authorization"], "a risk-accepted or authorization question takes no --propose", id="a request for authorization"),
])
def test_ask__when_an_item_could_not_wait_or_be_settled__then_refused_and_nothing_is_written(tmp_path, git_environ, setup, flags, refusal):
    project = checklist_project(tmp_path, git_environ, acceptance=[HELD], **setup)
    ask = ["ask", MODULE, "--question", "Should it join?", "--priority", "P1", "--category", "product", "--bottom-line", "One item waits.", f"--propose={LOCKED}"]

    refused = run_writing_nothing(project, git_environ, [*ask, *flags])

    assert refused.exit_code == 1 and refusal in refused.stderr, refused


# Red when a waiting item is written to `acceptance`, or `complete` reads the waiting list.
def test_complete__when_an_item_waits_beside_a_finished_checklist__then_the_feature_still_completes(tmp_path, git_environ):
    project = checklist_project(tmp_path, git_environ, evidence_file("AC-BIL-1"), acceptance=[HELD], passes_review=True, artifact_rev=REVISION)
    shown_before = ran(project, git_environ, "complete", MODULE, FEATURE_ID)

    proposed(project, git_environ, LOCKED)

    assert ran(project, git_environ, "complete", MODULE, FEATURE_ID) == shown_before


# Red when `Roadmap.checklist_ids` leaves the waiting items out.
@pytest.mark.parametrize("arguments", [
    pytest.param(["feature", MODULE, FEATURE_ID, "--acceptance", "AC-BIL-2: Another item", "--decision", "D-T-0002"], id="a feature's item"),
    pytest.param(["iteration", MODULE, ITERATION, "--add-acceptance", "AC-BIL-2: Another item", "--artifact-rev", REVISION], id="an iteration's item"),
])
def test_acceptance__when_the_typed_id_belongs_to_a_waiting_item__then_refused_and_nothing_is_written(tmp_path, git_environ, arguments):
    project = checklist_project(tmp_path, git_environ, owner_decision("BIL-001 takes AC-BIL-1"), acceptance=[HELD])
    proposed(project, git_environ, LOCKED)

    refused = run_writing_nothing(project, git_environ, [*arguments, "--why", "the plan moved"])

    assert refused.exit_code == 1 and "AC-BIL-2 is already used" in refused.stderr, refused


def answer(question_id: str, decision_id: str, *flags: str, author: str = OWNER) -> list[str]:
    return ["answer", question_id, "--answer", "As decided.", "--answered-by", author, "--decision", decision_id, *flags]


# Red when `answered_items` keeps an item it should drop, drops one it should move, or refuses `none` on a closed feature.
@pytest.mark.parametrize(("choice", "author", "status", "joined"), [
    pytest.param("AC-BIL-3", OWNER, "pending", [LATE_ITEM], id="the owner names one"),
    pytest.param("all", "helm", "pending", [LOCKED_ITEM, LATE_ITEM], id="Helm takes all on a feature the owner agreed"),
    pytest.param("none", OWNER, "pending", [], id="none"),
    pytest.param("none", OWNER, "retired", [], id="none on a retired feature"),
])
def test_answer__when_it_says_which_items_it_approves__then_those_join_the_checklist_and_the_rest_leave_in_its_commit(tmp_path, git_environ, choice, author, status, joined):
    project = checklist_project(tmp_path, git_environ, acceptance=[HELD], decision_refs=["D-T-0001"])
    question_id, _ = proposed(project, git_environ, LOCKED, LATE)
    ran(project, git_environ, "claim", question_id)
    decision_id = decided(project, git_environ, "BIL-001 takes AC-BIL-2/3", author)
    if status != "pending":
        assert run_owner_status(project, git_environ, FEATURE_ID, status, "pending").status == "written"
    before, commits_before = feature_of(project, FEATURE_ID), memory_commit_count(project, git_environ)

    ran(project, git_environ, *answer(question_id, decision_id, f"--approve-items={choice}", author=author))

    del before["proposed_acceptance"]
    assert feature_of(project, FEATURE_ID) == {**before, "acceptance": [HELD, *joined]}
    assert memory_commit_count(project, git_environ) == commits_before + 1
    committed = git_lines(project / MEMORY_FOLDER, git_environ, "show", "--name-only", "--no-renames", "--format=", "HEAD")
    assert {ROADMAP_FILE, f"outbox/{MODULE}/{question_id}.answered.md", f"inbox/helm/archive/{question_id}.md"} <= set(committed), committed


# Red when `waiting_items` takes the items of another question.
def test_answer__when_another_questions_item_waits_too__then_that_item_stays(tmp_path, git_environ):
    project = checklist_project(tmp_path, git_environ, acceptance=[HELD])
    other, question = proposed(project, git_environ, LOCKED), proposed(project, git_environ, LATE)
    ran(project, git_environ, "claim", question.question_id)
    decision_id = decided(project, git_environ, "BIL-001 takes AC-BIL-3")

    ran(project, git_environ, *answer(question.question_id, decision_id, "--approve-items=all"))

    held = feature_of(project, FEATURE_ID)
    assert (held["acceptance"], held["proposed_acceptance"]) == ([HELD, LATE_ITEM], [{"item": LOCKED_ITEM, "question": other.question_id}])


# Red when the check a case names is deleted.
@pytest.mark.parametrize(("status", "asked", "decision", "flags", "author", "refusal"), [
    pytest.param("pending", True, "BIL-001 takes AC-BIL-2", [], OWNER, "proposes AC-BIL-2 for BIL-001's checklist; say which the answer approves", id="nothing said"),
    pytest.param("pending", True, "BIL-001 takes AC-BIL-2", ["--approve-items=,"], OWNER, "say which the answer approves", id="no id in the list"),
    pytest.param("pending", True, "BIL-001 takes AC-BIL-2", ["--approve-items=AC-BIL-9"], OWNER, "names AC-BIL-9, which Q-billing-0002 does not propose; it proposes AC-BIL-2", id="an id not proposed"),
    pytest.param("pending", False, "BIL-001 takes AC-BIL-2", ["--approve-items=all"], OWNER, "proposes no checklist items; drop --approve-items", id="a question without items"),
    pytest.param("pending", True, "Invoices are blue", ["--approve-items=all"], OWNER, "D-T-0002 does not name BIL-001, AC-BIL-2", id="a decision on another matter"),
    pytest.param("pending", True, "BIL-001 takes it", ["--approve-items=all"], OWNER, "D-T-0002 does not name AC-BIL-2", id="a decision without the item's id"),
    pytest.param("pending", True, "BIL-001 takes AC-BIL-2", ["--approve-items=all"], "helm", "in its decision_refs", id="Helm on a feature the owner never agreed"),
    pytest.param("pending", True, "BIL-001 takes AC-BIL-2", ["--approve-items=all"], "Billing (lead)", "is Billing (lead)'s decision, not Helm's", id="a lead's decision"),
    pytest.param("pending", True, "BIL-001 takes AC-BIL-2", ["--approve-items=none"], "Billing (lead)", "to withdraw a proposal, ask Helm", id="a lead's decision that drops the items"),
    pytest.param("pending", True, "BIL-001 takes AC-BIL-2", ["--approve-items=all", "--partial"], OWNER, "a --partial note settles nothing", id="a partial note"),
    pytest.param("retired", True, "BIL-001 takes AC-BIL-2", ["--approve-items=all"], OWNER, "BIL-001 is retired, so its checklist takes no change", id="a retired feature"),
])
def test_answer__when_it_leaves_an_item_unsettled_or_may_not_approve_it__then_refused_and_nothing_is_written(
    tmp_path, git_environ, status, asked, decision, flags, author, refusal
):
    project = checklist_project(tmp_path, git_environ, acceptance=[HELD])
    question_id = proposed(project, git_environ, *([LOCKED] if asked else [])).question_id
    ran(project, git_environ, "claim", question_id)
    decision_id = decided(project, git_environ, decision, author)
    if status != "pending":
        assert run_owner_status(project, git_environ, FEATURE_ID, status, "pending").status == "written"

    answered_by = OWNER if author == OWNER else "helm"
    refused = run_writing_nothing(project, git_environ, answer(question_id, decision_id, *flags, author=answered_by))

    assert refused.exit_code == 1 and refusal in refused.stderr, refused


P2P3_DEFAULT = "default:recommended (P2/P3 rule; not shown first)"
FOUR_HOUR_DEFAULT = "default:recommended (no owner answer)"


# Red when `refuse_misused_default` asks nothing about the items, or asks it only of the P2/P3 author.
@pytest.mark.parametrize("command", [
    pytest.param(["decide", MODULE, "--statement", "Add it.", "--decided-by", P2P3_DEFAULT, "--category", "product", "--question", QUESTION_ID, "--bottom-line", "It joins."], id="a P2/P3 default decided"),
    pytest.param(answer(QUESTION_ID, "D-T-0001", "--approve-items=none", author=FOUR_HOUR_DEFAULT), id="a 4-hour default answered"),
])
def test_default__when_the_question_proposes_items__then_refused_and_nothing_is_written(tmp_path, git_environ, command):
    project = checklist_project(tmp_path, git_environ, acceptance=[HELD])
    ran(project, git_environ, "claim", proposed(project, git_environ, LOCKED).question_id)

    refused = run_writing_nothing(project, git_environ, command)

    assert refused.exit_code == 1 and "Q-billing-0002 proposes checklist items, and no default settles those; Anna or Helm answers it" in refused.stderr, refused


# Red when `plan_owner_answer` stops asking for the items, or asks only once the write has begun.
@pytest.mark.parametrize(("words", "dry_run"), [(["--mode=approve"], True), (["--mode=answer", "--words=Add it."], False)], ids=["approve, previewed", "own words, sent"])
def test_owner_answer__when_the_question_proposes_items__then_refused_naming_the_page_with_the_buttons(tmp_path, git_environ, words, dry_run):
    project = checklist_project(tmp_path, git_environ, acceptance=[HELD])
    question_id = proposed(project, git_environ, LOCKED).question_id
    tag, tree = record_tag(project, git_environ, question_id), memory_tree(project)

    send = partial(run_owner_call, dry_run=True) if dry_run else run_owner_answer
    refused = send(project, git_environ, "answer", question_id, *words, f"--rec-tag={tag}")

    assert refused.status == "refused" and "proposes AC-BIL-2; approve or reject each on the page of BIL-001" in refused.reason, refused
    assert memory_tree(project) == tree


# Red when a note is refused too, or when the answer on a closed feature leaves its items waiting.
@pytest.mark.parametrize(("words", "status", "waiting"), [
    pytest.param(["--mode=partial", "--words=Ask me on Monday."], "pending", [LOCKED_ITEM], id="a note"),
    pytest.param(["--mode=approve"], "retired", [], id="an answer on a retired feature"),
])
def test_owner_answer__when_no_button_could_settle_it_here__then_written(tmp_path, git_environ, words, status, waiting):
    project = checklist_project(tmp_path, git_environ, acceptance=[HELD])
    question_id = proposed(project, git_environ, LOCKED).question_id
    if status != "pending":
        assert run_owner_status(project, git_environ, FEATURE_ID, status, "pending").status == "written"
    call = ["answer", question_id, *words, f"--rec-tag={record_tag(project, git_environ, question_id)}"]
    previewed = run_owner_call(project, git_environ, *call, dry_run=True)

    written = run_owner_answer(project, git_environ, *call)

    assert written.status == "written", written
    held = feature_of(project, FEATURE_ID)
    assert ([entry["item"] for entry in held.get("proposed_acceptance", [])], held["acceptance"]) == (waiting, [HELD])
    assert (ROADMAP_FILE in previewed.answer["preview"]["files"]) is (not waiting)
