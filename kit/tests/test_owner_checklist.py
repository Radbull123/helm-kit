"""`harness owner checklist`: the owner approves, rejects or adds one item of a feature's checklist in the control plane, one
commit per click, and the click on a question's last item answers the question (STANDARD §6.10).

Each rule is entered by the real command in its own process, over a real git memory, with a proof made the way the
Control Plane makes one.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from harness_core import harness
from kit.tests.conversation_runs import (
    HOST_EDIT,
    SHORT_SHA_LENGTH,
    clicked,
    git_shim,
    head_sha,
    memory_of,
    memory_tree,
    owner_records_rows,
    read_memory_file,
    record_tag,
    run_owner_answer,
    run_owner_call,
    run_owner_checklist,
    run_owner_status,
    shown_tag,
)
from kit.tests.helm_kit_runs import git_lines
from kit.tests.roadmap_runs import (
    MODULE,
    OWNER,
    checklist_project,
    decided,
    decision_file,
    feature_of,
    memory_commit_count,
    proposed,
    ran,
    roadmap_path,
    run_writing_nothing,
)

FEATURE_ID = "BIL-001"
ROADMAP_FILE = f"modules/{MODULE}/roadmap.json"
QUESTION_ID = "Q-billing-0002"  # the next free number: memory_files holds Q-billing-0001
HELD = "AC-BIL-1: Numbers restart each year"
LOCKED = "A paid invoice is locked"
LATE = "A late invoice says so"
LOCKED_ITEM, LATE_ITEM = f"AC-BIL-2: {LOCKED}", f"AC-BIL-3: {LATE}"  # the ids the CLI gives beside HELD
SHELL_WORDS = '-x"; $(id) --seen=y'
LONGEST = "я" * 2000
REFUSING_COMMIT = '[ "$3" = "commit" ] && echo "fatal: no space left" >&2 && exit 128'
KILLING_COMMIT = '[ "$3" = "commit" ] && kill -9 $PPID && exit 1'
SETTLES_ONE_ITEM = "is Anna's click on one checklist item and settles that item only"


def owner_decisions(project: Path) -> list[str]:
    return sorted(path.name for path in (memory_of(project) / "decisions").glob("D-T-*.md"))


def section(record: str, heading: str) -> str:
    return record.partition(f"## {heading}\n")[2].partition("\n## ")[0].strip()


def answered_text(project: Path) -> str:
    return read_memory_file(project, f"outbox/{MODULE}/{QUESTION_ID}.answered.md").strip().splitlines()[-1]


# Red when a click writes in two commits, changes the item's text, or lets a lead's text into the title or Decision section.
@pytest.mark.parametrize(("verb", "clicked_item", "acceptance", "waiting", "title", "statement"), [
    pytest.param("approve", LOCKED_ITEM, [HELD, LOCKED_ITEM], [LATE_ITEM], f"AC-BIL-2 approved ({QUESTION_ID})",
                 f"approved → AC-BIL-2 joins BIL-001's checklist; {QUESTION_ID} proposed it", id="a waiting item approved"),
    pytest.param("reject", LOCKED_ITEM, [HELD], [LATE_ITEM], f"AC-BIL-2 rejected ({QUESTION_ID})",
                 f"rejected → AC-BIL-2 leaves BIL-001's checklist; {QUESTION_ID} proposed it", id="a waiting item rejected"),
    pytest.param("reject", HELD, [], [LOCKED_ITEM, LATE_ITEM], "AC-BIL-1 rejected", "rejected → AC-BIL-1 leaves BIL-001's checklist", id="an approved item rejected"),
    pytest.param("add", SHELL_WORDS, [HELD, f"AC-BIL-4: {SHELL_WORDS}"], [LOCKED_ITEM, LATE_ITEM], "AC-BIL-4 added",
                 f"added → AC-BIL-4 joins BIL-001's checklist: {SHELL_WORDS}", id="a text that looks like flags added"),
    pytest.param("add", LONGEST, [HELD, f"AC-BIL-4: {LONGEST}"], [LOCKED_ITEM, LATE_ITEM], "AC-BIL-4 added",
                 f"added → AC-BIL-4 joins BIL-001's checklist: {LONGEST}", id="the longest text added"),
])
def test_click__when_the_item_is_as_the_page_showed_it__then_one_commit_holds_the_owners_decision_and_the_change(
    tmp_path, git_environ, verb, clicked_item, acceptance, waiting, title, statement
):
    project = checklist_project(tmp_path, git_environ, acceptance=[HELD])
    proposed(project, git_environ, LOCKED, LATE)
    before, commits_before = feature_of(project, FEATURE_ID), memory_commit_count(project, git_environ)

    written = run_owner_checklist(project, git_environ, verb, clicked_item)

    head, words = head_sha(project, git_environ), title.partition(" (")[0]
    assert (written.result.exit_code, written.status, written.answer["refusal"], written.answer["answered"]) == (0, "written", "", []), written
    assert written.answer["records"] == [{"step": "checklist", "id": "D-T-0002", "commit": head}]
    assert written.answer["echo"] == f"Recorded via control plane: {words.replace(' ', f' of {FEATURE_ID} ', 1)} by D-T-0002"
    assert feature_of(project, FEATURE_ID) == {**before, "acceptance": acceptance, "proposed_acceptance": [{"item": item, "question": QUESTION_ID} for item in waiting]}
    assert memory_commit_count(project, git_environ) == commits_before + 1
    memory = memory_of(project)
    assert git_lines(memory, git_environ, "show", "--name-only", "--format=", "HEAD") == ["decisions/D-T-0002.md", "decisions/INDEX.md", ROADMAP_FILE]
    message = git_lines(memory, git_environ, "log", "-1", "--format=%B")
    assert message[0] == f"{MODULE}: {FEATURE_ID} checklist — {words}, D-T-0002"
    assert {"Record: decisions/D-T-0002.md", "Channel: control-pane", "Rec-Tag: rec:none"} <= set(message), message
    record = read_memory_file(project, "decisions/D-T-0002.md")
    assert f"# D-T-0002 · {FEATURE_ID}: {title}\n" in record and section(record, "Decision") == statement
    item = clicked_item if verb != "add" else acceptance[-1]
    assert section(record, "Context").startswith(f"The item: {item}\n") and f"Anna {words.split()[1]} this on {FEATURE_ID}'s checklist: " in record
    assert f"decided_by: {OWNER}\n" in record and "category: product\n" in record


# Red when the last click leaves the question open, answers it in a second commit, waits for another question's items, or an earlier one closes the escalation.
@pytest.mark.parametrize("state", ["unclaimed", "claimed", "escalated"])
def test_last_click__when_it_settles_a_questions_last_item__then_the_same_commit_answers_the_question(tmp_path, git_environ, state):
    project = checklist_project(tmp_path, git_environ, acceptance=[HELD])
    proposed(project, git_environ, LOCKED, LATE)
    if state != "unclaimed":
        ran(project, git_environ, "claim", QUESTION_ID)
    if state == "escalated":
        ran(project, git_environ, "escalate", MODULE, "--question", QUESTION_ID, "--reason", "adviser-conflict", "--title", "Two items", "--recommendation", "Add both.", "--bottom-line", "It waits.")
    others = proposed(project, git_environ, "An item of another question")
    clicked(project, git_environ, "approve", LOCKED_ITEM)
    assert state != "escalated" or "status: open" in read_memory_file(project, "escalations/E-0001.md")
    commits_before = memory_commit_count(project, git_environ)

    last = run_owner_checklist(project, git_environ, "reject", LATE_ITEM)

    assert (last.status, last.answer["answered"], len(last.answer["commits"])) == ("written", [QUESTION_ID], 1), last
    assert memory_commit_count(project, git_environ) == commits_before + 1
    committed = git_lines(memory_of(project), git_environ, "show", "--name-only", "--no-renames", "--format=", "HEAD")
    assert {ROADMAP_FILE, "decisions/D-T-0003.md", f"outbox/{MODULE}/{QUESTION_ID}.answered.md", f"inbox/helm/archive/{QUESTION_ID}.md"} <= set(committed), committed
    assert [path.parent.name for path in (memory_of(project) / "inbox").rglob(f"{QUESTION_ID}.md")] == ["archive"]
    assert feature_of(project, FEATURE_ID)["proposed_acceptance"] == [{"item": others.items[0], "question": others.question_id}]
    assert answered_text(project) == "approved: AC-BIL-2; rejected: AC-BIL-3"
    assert section(read_memory_file(project, "decisions/D-T-0003.md"), "Decision").endswith(f"{QUESTION_ID} proposed it and is now answered: approved: AC-BIL-2; rejected: AC-BIL-3")
    assert state != "escalated" or "status: closed" in read_memory_file(project, "escalations/E-0001.md")


# Red when `click_results` counts the clicks on another question's items.
def test_last_click__when_another_questions_item_was_clicked_too__then_the_answer_lists_its_own_questions_items(tmp_path, git_environ):
    project = checklist_project(tmp_path, git_environ, acceptance=[HELD])
    proposed(project, git_environ, LOCKED)
    clicked(project, git_environ, "approve", proposed(project, git_environ, LATE, "A third item").items[0])

    clicked(project, git_environ, "reject", LOCKED_ITEM)

    assert answered_text(project) == "rejected: AC-BIL-2"


# Red when the answer reads the checklist, or counts a click that no longer stands.
@pytest.mark.parametrize(("second_thought", "answer"), [
    pytest.param("rejected", "rejected: AC-BIL-2, AC-BIL-3", id="an approved item rejected before the last click"),
    pytest.param("revoked", "rejected: AC-BIL-3", id="a click's decision revoked"),
])
def test_last_click__when_an_earlier_click_no_longer_stands__then_the_answer_lists_each_item_by_its_latest_one(tmp_path, git_environ, second_thought, answer):
    project = checklist_project(tmp_path, git_environ, acceptance=[HELD])
    proposed(project, git_environ, LOCKED, LATE)
    approval = clicked(project, git_environ, "approve", LOCKED_ITEM)
    if second_thought == "rejected":
        clicked(project, git_environ, "reject", LOCKED_ITEM)
    else:
        decided(project, git_environ, "BIL-001 drops AC-BIL-2 after all", flags=["--revokes", approval])

    clicked(project, git_environ, "reject", LATE_ITEM)

    assert answered_text(project) == answer


# Red when a failed commit leaves a file changed.
def test_click__when_git_refuses_its_commit__then_the_memory_is_as_it_was_and_the_same_click_is_written_once(tmp_path, git_environ):
    project = checklist_project(tmp_path / "memory", git_environ, acceptance=[HELD])
    proposed(project, git_environ, LOCKED)
    tree, head = memory_tree(project), head_sha(project, git_environ)

    failed = run_owner_checklist(project, git_environ, "approve", LOCKED_ITEM, path_first=git_shim(tmp_path / "shim", git_environ, REFUSING_COMMIT))

    assert (failed.status, failed.answer["refusal"]) == ("refused", "other") and "the checklist commit failed" in failed.reason, failed
    assert (memory_tree(project), head_sha(project, git_environ)) == (tree, head)
    assert run_owner_checklist(project, git_environ, "approve", LOCKED_ITEM).answer["answered"] == [QUESTION_ID]
    assert owner_decisions(project) == ["D-T-0001.md", "D-T-0002.md"]


# Red when a click is judged over a leftover, or when only the roadmap is asked about.
@pytest.mark.parametrize(("undo", "decisions_left"), [
    pytest.param([], 2, id="nothing undone"),
    pytest.param([["checkout", "HEAD", "--", ROADMAP_FILE]], 2, id="only the roadmap undone"),
    pytest.param([["reset", "--quiet"], ["checkout", "--", "."]], 2, id="only the tracked files undone"),
    pytest.param([["reset", "--quiet", "--hard"]], 1, id="all undone"),
])
def test_click__when_an_earlier_one_was_killed_before_its_commit__then_it_is_written_only_once_nothing_of_that_one_is_left(tmp_path, git_environ, undo, decisions_left):
    project = checklist_project(tmp_path / "memory", git_environ, acceptance=[HELD])
    proposed(project, git_environ, LOCKED, LATE)
    run_owner_checklist(project, git_environ, "approve", LOCKED_ITEM, path_first=git_shim(tmp_path / "shim", git_environ, KILLING_COMMIT))
    for words in undo:
        git_lines(memory_of(project), git_environ, *words)
    assert len(owner_decisions(project)) == decisions_left

    again = run_owner_checklist(project, git_environ, "approve", LOCKED_ITEM)

    is_clean = decisions_left == 1
    assert (again.status == "written") is is_clean, again
    assert is_clean or all(part in again.reason for part in ("uncommitted in the memory: ", "commit or undo them together", "then click again")), again
    assert is_clean or again.answer["refusal"] == "other"
    assert owner_decisions(project) == ["D-T-0001.md", "D-T-0002.md"]


# Red when any uncommitted decision blocks a click.
def test_click__when_another_sessions_decision_is_uncommitted__then_the_click_is_written_without_it(tmp_path, git_environ):
    project = checklist_project(tmp_path, git_environ, acceptance=[HELD])
    unfinished = memory_of(project) / "decisions" / "D-T-0002.md"
    unfinished.write_text(decision_file("D-T-0002", MODULE, "", "Invoices are blue"))

    clicked(project, git_environ, "add", LOCKED)

    assert "?? decisions/D-T-0002.md" in git_lines(memory_of(project), git_environ, "status", "--porcelain")


# Red when `owner_decision_problem` takes a click's decision, or `checklist_problem` asks it only about removed and reworded ids.
@pytest.mark.parametrize(("clicked_first", "command", "refusal"), [
    pytest.param("rejection", ["feature", MODULE, FEATURE_ID, "--acceptance", LATE_ITEM], SETTLES_ONE_ITEM, id="the rejected item added back"),
    pytest.param("approval", ["feature", MODULE, FEATURE_ID, "--remove-acceptance", "AC-BIL-2"], SETTLES_ONE_ITEM, id="the approved item removed"),
    pytest.param("approval", ["feature", MODULE, FEATURE_ID, "--acceptance", "AC-BIL-2: Weaker words"], SETTLES_ONE_ITEM, id="the approved item reworded"),
    pytest.param("addition", ["answer", "Q-billing-0003", "--answer", "Yes.", "--answered-by", OWNER, "--approve-items=all"], SETTLES_ONE_ITEM, id="another question's item approved"),
    pytest.param("helms", ["feature", MODULE, FEATURE_ID, "--acceptance", "AC-BIL-9: Another"], "cites no decision by which Anna agreed BIL-001", id="cited by Helm as the owner's agreement"),
])
def test_clicks_decision__when_it_is_given_for_another_checklist_change__then_refused_and_nothing_is_written(tmp_path, git_environ, clicked_first, command, refusal):
    project = checklist_project(tmp_path, git_environ, acceptance=[HELD])
    proposed(project, git_environ, LOCKED, LATE)
    decisions = {"approval": clicked(project, git_environ, "approve", LOCKED_ITEM), "rejection": clicked(project, git_environ, "reject", LATE_ITEM)}
    ran(project, git_environ, "claim", proposed(project, git_environ, "A third item").question_id)
    decisions["addition"] = clicked(project, git_environ, "add", "The same as AC-BIL-4, but shorter")
    ran(project, git_environ, "feature", MODULE, FEATURE_ID, "--decision", decisions["approval"], "--why", "it joins the feature's decisions")
    decisions["helms"] = decided(project, git_environ, "BIL-001 takes AC-BIL-9", "helm", flags=["--precedents", decisions["approval"]])

    refused = run_writing_nothing(project, git_environ, [*command, "--decision", decisions[clicked_first], "--why", "the plan moved"])

    assert refused.exit_code == 1 and refusal in refused.stderr, refused


# Red when a click is known by its title, which the words of a verdict can take word for word.
def test_verdicts_decision__when_its_title_reads_like_a_clicks__then_it_still_removes_the_item_it_names(tmp_path, git_environ):
    project = checklist_project(tmp_path, git_environ, acceptance=[HELD])
    helms_own = decided(project, git_environ, "BIL-001 keeps its list", "helm")
    ran(project, git_environ, "digest", "build")
    verdict = run_owner_answer(
        project, git_environ, "verdict", helms_own, "--verdict=no", f"--rec-tag={record_tag(project, git_environ, helms_own)}", "--words=BIL-001: AC-BIL-1 rejected"
    )
    assert "# D-T-0002 · BIL-001: AC-BIL-1 rejected\n" in read_memory_file(project, "decisions/D-T-0002.md"), verdict

    ran(project, git_environ, "feature", MODULE, FEATURE_ID, "--remove-acceptance", "AC-BIL-1", "--decision", "D-T-0002", "--why", "the owner said no")

    assert feature_of(project, FEATURE_ID)["acceptance"] == []


# Red when the tag is not compared, or an Approve reads the checklist too.
@pytest.mark.parametrize(("verb", "shown", "reason", "tag_now"), [
    pytest.param("approve", "AC-BIL-2: Its words before", "AC-BIL-2 changed after the page showed it; reload the page", shown_tag(LOCKED_ITEM), id="other words now"),
    pytest.param("reject", LATE_ITEM, "AC-BIL-3 was settled after the page showed it; reload the page", "", id="settled meanwhile"),
    pytest.param("approve", HELD, "AC-BIL-1 was settled after the page showed it; reload the page", "", id="on the checklist already"),
])
def test_click__when_the_item_is_no_longer_as_shown__then_stale_with_its_tag_now_and_nothing_is_written(tmp_path, git_environ, verb, shown, reason, tag_now):
    project = checklist_project(tmp_path, git_environ, acceptance=[HELD])
    proposed(project, git_environ, LOCKED, LATE)
    clicked(project, git_environ, "reject", LATE_ITEM)
    tree, head = memory_tree(project), head_sha(project, git_environ)

    refused = run_owner_checklist(project, git_environ, verb, shown)

    assert (refused.status, refused.answer["refusal"], refused.reason, refused.answer["current_rec_tag"]) == ("refused", "stale", reason, tag_now), refused
    assert (memory_tree(project), head_sha(project, git_environ)) == (tree, head)


# Red when the write does not compare the roadmap with what the click read.
def test_click__when_another_writer_is_in_the_roadmap__then_busy_and_the_other_edit_stays(tmp_path, git_environ):
    project = checklist_project(tmp_path / "memory", git_environ, acceptance=[HELD])
    other_edit, marker = tmp_path / "other-edit", tmp_path / "edited"
    other_edit.write_text(HOST_EDIT)
    # A second writer adds a line the moment the command asks git for HEAD, which is between its read and its write.
    shim = git_shim(tmp_path / "shim", git_environ, f'[ "$3 $4" = "rev-parse HEAD" ] && [ ! -e "{marker}" ] && : > "{marker}" && cat "{other_edit}" >> "{roadmap_path(project)}"')
    text_before, head = roadmap_path(project).read_text(), head_sha(project, git_environ)

    refused = run_owner_checklist(project, git_environ, "add", LOCKED, path_first=shim)

    assert (refused.answer["refusal"], refused.reason) == ("busy", f"{ROADMAP_FILE} changed while the checklist was being written; try again"), refused
    assert (roadmap_path(project).read_text(), head_sha(project, git_environ)) == (text_before + HOST_EDIT, head)


UNREADABLE = 0o000
SEEN = f"--seen={shown_tag(LOCKED_ITEM)}"


# Red when the check a case names is deleted, or a refusal loses its kind.
@pytest.mark.parametrize(("setup", "words", "reason"), [
    pytest.param({"status": "done"}, ["--add=Another"], "BIL-001 is done, so its checklist takes no change", id="a done feature"),
    pytest.param({}, ["--add=Numbers restart each year"], "BIL-001 already holds this text as AC-BIL-1", id="a text on the checklist"),
    pytest.param({}, [f"--add={LOCKED}"], "BIL-001 already holds this text as AC-BIL-2", id="a text that waits"),
    pytest.param({}, ["--approve=AC-BIL-2 x", SEEN], "take an AC-<id>, and --seen the t<8 hex> tag the page showed, not 'AC-BIL-2 x'", id="an id outside its pattern"),
    pytest.param({}, ["--approve=AC-BIL-2"], "take an AC-<id>, and --seen the t<8 hex> tag the page showed, not 'AC-BIL-2' and None", id="no tag"),
    pytest.param({}, ["--add=Two\nlines"], "an item's text is one line of 1 to 2000 characters", id="two lines"),
    pytest.param({}, ["--add= A space first"], "no space in front", id="a space in front"),
    pytest.param({}, [f"--add={LONGEST}я"], "this one has 2001", id="one character too many"),
    pytest.param({"recategorised": True}, ["--approve=AC-BIL-2", SEEN], "is risk-accepted now, and its decision needs a revisit date", id="a question a click cannot settle"),
    pytest.param({"with_proof": False}, ["--approve=AC-BIL-2", SEEN], "owner proof missing", id="no proof"),
    pytest.param({"unreadable": "decisions/D-T-0001.md"}, ["--approve=AC-BIL-2", SEEN], "decisions/D-T-0001.md cannot be read", id="a decision file nobody may open"),
    pytest.param({"unreadable": f"inbox/helm/{QUESTION_ID}.md"}, ["--approve=AC-BIL-2", SEEN], f"inbox/helm/{QUESTION_ID}.md cannot be read", id="a question file nobody may open"),
])
def test_click__when_it_is_refused_for_any_other_reason__then_one_json_line_says_other_and_nothing_is_written(tmp_path, git_environ, setup, words, reason):
    project = checklist_project(tmp_path, git_environ, acceptance=[HELD])
    proposed(project, git_environ, LOCKED)
    if "status" in setup:
        assert run_owner_status(project, git_environ, FEATURE_ID, setup["status"], "pending").status == "written"
    if setup.get("recategorised"):
        ran(project, git_environ, "ask", MODULE, QUESTION_ID, "--question", "Should these join the checklist?", "--category", "risk-accepted", "--why", "it accepts a risk")
    tree, head = memory_tree(project), head_sha(project, git_environ)
    held_file = memory_of(project) / setup.get("unreadable", "decisions/D-T-0001.md")
    mode = held_file.stat().st_mode
    held_file.chmod(UNREADABLE if "unreadable" in setup else mode)

    try:
        refused = run_owner_call(project, git_environ, "checklist", MODULE, FEATURE_ID, *words, with_proof=setup.get("with_proof", True))
    finally:
        held_file.chmod(mode)

    assert len(refused.result.stdout.splitlines()) == 1, refused
    assert (refused.result.exit_code, refused.status, refused.answer.get("refusal")) == (1, "refused", "other") and reason in refused.reason, refused
    assert (memory_tree(project), head_sha(project, git_environ)) == (tree, head)


# Red when `is_pane_commit` or `PANE_STEP_KINDS` does not know the click, or a click carries a Status trailer.
def test_click__when_the_memorys_history_is_read__then_it_is_the_owners_write_and_no_status_move(tmp_path, git_environ):
    project = checklist_project(tmp_path, git_environ, acceptance=[HELD])
    proposed(project, git_environ, LOCKED)
    assert run_owner_status(project, git_environ, "BIL-002", "done", "pending").status == "written"
    since = head_sha(project, git_environ)

    decision_id = clicked(project, git_environ, "approve", LOCKED_ITEM)

    click_sha = head_sha(project, git_environ)
    log = json.loads(ran(project, git_environ, "pane-log", "--since", since, "--json"))
    assert ([commit["sha"] for commit in log["commits"]], log["flagged"]) == ([click_sha], [])
    rows = {row[0]: (row[2], row[4]) for row in owner_records_rows(project, git_environ)}
    assert {rows[decision_id], rows[QUESTION_ID]} == {("control-pane", click_sha[:SHORT_SHA_LENGTH])}, rows
    assert "done by the owner's status write" in ran(project, git_environ, "complete", MODULE, "BIL-002")


# Red when the tag folds spaces, drops a comment as `rec_tag_of` does, or raises. Each value is `shasum -a 256` of the text's bytes.
@pytest.mark.parametrize(("item", "tag"), [
    pytest.param(LOCKED_ITEM, "tf11aa505", id="an item"),
    pytest.param("", "te3b0c442", id="blank"),
    pytest.param("AC-BIL-2: A paid<!-- x --> invoice", "ta6e65ec3", id="a comment"),
    pytest.param("AC-BIL-2: A paid<!-- y --> invoice", "tb5956130", id="another comment"),
    pytest.param("AC-BIL-2: \udcff", "t42b99277", id="a lone surrogate"),
])
def test_item_tag__when_given_any_string__then_it_is_t_and_the_first_eight_hex_digits_of_its_hash(item, tag):
    assert harness.item_tag(item) == tag
