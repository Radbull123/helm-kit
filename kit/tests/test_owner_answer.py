"""`harness owner answer|verdict`: what the owner sent and what is written are the same, once.

Each rule is entered by the real command in its own process, over a real git memory, with a proof made the way the
Control Plane makes one.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pytest

from kit.tests.conversation_runs import (
    ESCALATION_ID,
    ESCALATION_TEXT,
    QUESTION_ID,
    QUESTION_TEXT,
    RECORD_FILES,
    SLOWER_THAN_THE_TIMEOUT_SECONDS,
    Converse,
    conversation_project,
    git_shim,
    head_sha,
    memory_of,
    record_tag,
    run_owner_answer,
    run_owner_call,
    shown_flag,
)
from kit.tests.helm_kit_runs import git_lines
from kit.tests.roadmap_runs import MODULE, checklist_project, decided, ran

OPTION_B = "B. Count from the year the ledger opened. It is 2019. Sales agrees. The first report shows it."  # its short line drops the fourth sentence
OPTIONS = f"- A. Count from the first invoice.\n- {OPTION_B}"
RECOMMENDATION = "B. The ledger is the record."
WOULD_DO = "Count from the first invoice's year, because every later report agrees with it."
LANDS_TOO_LATE = {"HARNESS_GIT_TIMEOUT_SECONDS": "3"}  # long enough for each quick call on a loaded machine, shorter than the slow one
INBOX_FILE = f"inbox/helm/{QUESTION_ID}.md"
LETTER_B = ["answer", QUESTION_ID, "--mode=answer", "--words=B"]
APPROVE = ["answer", QUESTION_ID, "--mode=approve"]


def with_options(text: str, heading: str, before: str) -> str:
    return text.replace(f"## {before}", f"## {heading}\n{OPTIONS}\n\n## {before}")


def answer_project(tmp_path: Path, environ: Mapping[str, str], question_file: str = RECORD_FILES[QUESTION_ID], escalated: bool = False) -> Path:
    """A memory with one open question that offers A and B and recommends B; an escalation of it, when there is one, recommends in other words."""
    question = with_options(QUESTION_TEXT, "Options the team sees", "What the team would do").replace(WOULD_DO, RECOMMENDATION).replace("status: open", "status: open\ntags: []")
    escalation = with_options(ESCALATION_TEXT, "Options", "Recommendation")
    files = {f"modules/{MODULE}/dossier.md": f"# {MODULE}\n", RECORD_FILES[ESCALATION_ID]: escalation if escalated else escalation.replace("status: open", "status: closed")}
    project = conversation_project(tmp_path, environ, {**files, RECORD_FILES[QUESTION_ID]: question})
    if question_file != RECORD_FILES[QUESTION_ID]:
        ran(project, environ, "claim", QUESTION_ID, "--release", "--why", "back to the inbox")
    return project


def reword_option_b(project: Path, environ: Mapping[str, str], option: str) -> None:
    ran(project, environ, "ask", MODULE, QUESTION_ID, "--question", "Year the count starts", "--reword", "--option", "A. Count from the first invoice.",
        "--option", option, "--why", "the ledger is lost")


def pane_decisions(project: Path) -> list[str]:
    decisions = (memory_of(project) / "decisions").glob("D-T-*.md")
    return sorted(decision.stem for decision in decisions if "recorded_by: control-pane" in decision.read_text())


def slow_after_the_decision(folder: Path, environ: Mapping[str, str]) -> Path:
    """A git whose commit of a decision lands and then outlasts the timeout, as a slow post-commit hook makes it."""
    return git_shim(folder, environ, f'[ "$3" = "commit" ] && case "$*" in *decisions/*) "$REAL_GIT" "$@"; sleep {SLOWER_THAN_THE_TIMEOUT_SECONDS}; exit;; esac')


def sent_and_landed_late(tmp_path: Path, environ: Mapping[str, str], project: Path, bound_id: str, call: list[str], shim: str = "shim") -> Converse:
    path_first = slow_after_the_decision(tmp_path / shim, environ)
    return run_owner_answer(project, {**environ, **LANDS_TOO_LATE}, *call, f"--rec-tag={record_tag(project, environ, bound_id)}", path_first=path_first)


# Red when a step that is not guarded is told only that its commit failed.
@pytest.mark.parametrize(("question_file", "status"), [(RECORD_FILES[QUESTION_ID], "refused"), (INBOX_FILE, "stopped")],
                         ids=["the first commit", "a commit after the claim"])
def test_owner_answer__when_git_commits_and_then_times_out__then_it_says_the_answer_may_be_written(tmp_path, git_environ, question_file, status):
    project = answer_project(tmp_path / "memory", git_environ, question_file)

    stopped = sent_and_landed_late(tmp_path, git_environ, project, QUESTION_ID, LETTER_B)

    assert (stopped.status, len(pane_decisions(project))) == (status, 1), stopped
    assert all(named in stopped.reason for named in ("timed out", "may be written", "read the record")), stopped.reason
    assert "run the same call again" not in stopped.reason, stopped.reason


# Red when a git that fails before the next step's commit ends the call with a traceback.
def test_owner_answer__when_git_fails_after_the_decision_was_written__then_it_stops_naming_the_decision_and_what_to_do(tmp_path, git_environ):
    project = answer_project(tmp_path / "memory", git_environ)
    landed, read = tmp_path / "landed", tmp_path / "read"
    shim = git_shim(tmp_path / "shim", git_environ, (
        f'[ "$3" = "commit" ] && case "$*" in *decisions/*) "$REAL_GIT" "$@"; code=$?; touch "{landed}"; exit $code;; esac\n'
        f'if [ -f "{landed}" ] && [ "$3 $4" = "rev-parse HEAD" ]; then [ -f "{read}" ] && echo "fatal: no repository today" >&2 && exit 128; touch "{read}"; fi'
    ))

    stopped = run_owner_answer(project, git_environ, *LETTER_B, f"--rec-tag={record_tag(project, git_environ, QUESTION_ID)}", path_first=shim)

    assert (stopped.status, [record["id"] for record in stopped.answer["records"]]) == ("stopped", pane_decisions(project)), stopped
    assert all(named in stopped.reason for named in ("no repository today", "run the same call again to finish")), stopped.reason


# Red when the stopped run's decision is looked for by the tag this call carries, or when one of the two tags is refused.
@pytest.mark.parametrize("bound_id", [QUESTION_ID, ESCALATION_ID], ids=["the page as it is now", "the same page sent again"])
def test_owner_answer__when_an_escalated_question_is_answered_again_after_its_decision_landed__then_that_decision_answers_it(tmp_path, git_environ, bound_id):
    project = answer_project(tmp_path / "memory", git_environ, escalated=True)
    sent_and_landed_late(tmp_path, git_environ, project, ESCALATION_ID, LETTER_B)
    [landed] = pane_decisions(project)

    # the escalation closed with the decision, so the page now shows the question's own tag, and before it showed the escalation's
    again = run_owner_answer(project, git_environ, *LETTER_B, f"--rec-tag={record_tag(project, git_environ, bound_id)}")

    assert (again.status, [record["step"] for record in again.answer["records"]]) == ("written", ["answer"]), again
    assert pane_decisions(project) == [landed]
    assert f"decision: {landed}" in (memory_of(project) / "outbox" / MODULE / f"{QUESTION_ID}.answered.md").read_text()


# Red when an escalation opened since the decision is not taken as a new ask, or when the older of two landed decisions is taken.
def test_owner_answer__when_two_escalations_were_each_answered_and_landed_late__then_the_newer_decision_answers_the_question(tmp_path, git_environ):
    project = answer_project(tmp_path / "memory", git_environ, escalated=True)
    sent_and_landed_late(tmp_path, git_environ, project, ESCALATION_ID, LETTER_B)
    ran(project, git_environ, "escalate", MODULE, "--question", QUESTION_ID, "--title", "The ledger is lost", "--reason", "adviser-conflict",
        "--option", "A. Count from the first invoice.", "--option", "B. Count from last year.", "--recommendation", "Count from last year.",
        "--why", "the ledger is lost", "--bottom-line", "The ledger is lost, so the count needs another year.")
    sent_and_landed_late(tmp_path, git_environ, project, "E-0002", LETTER_B, shim="second-shim")
    [older, newer] = pane_decisions(project)

    again = run_owner_answer(project, git_environ, *LETTER_B, f"--rec-tag={record_tag(project, git_environ, QUESTION_ID)}")

    assert (again.status, pane_decisions(project)) == ("written", [older, newer]), again
    assert f"decision: {newer}" in (memory_of(project) / "outbox" / MODULE / f"{QUESTION_ID}.answered.md").read_text()


# Red when a question whose earlier answer still stands is refused only after a new decision was written, or when a note on it is refused too.
def test_owner_answer__when_the_question_was_answered_before_and_reopened__then_only_a_note_is_written_and_an_answer_is_refused_naming_that_decision(tmp_path, git_environ):
    project = answer_project(tmp_path, git_environ)
    assert run_owner_answer(project, git_environ, *LETTER_B, f"--rec-tag={record_tag(project, git_environ, QUESTION_ID)}").status == "written"
    [earlier] = pane_decisions(project)
    ran(project, git_environ, "ask", MODULE, QUESTION_ID, "--question", "Year the count starts", "--reopen", "--why", "the ledger is lost")
    head_before = head_sha(project, git_environ)

    tag = f"--rec-tag={record_tag(project, git_environ, QUESTION_ID)}"

    refused = run_owner_answer(project, git_environ, *LETTER_B, tag)
    head_after = head_sha(project, git_environ)
    noted = run_owner_answer(project, git_environ, "answer", QUESTION_ID, "--mode=partial", "--words=Wait for the ledger.", tag)

    assert refused.status == "refused" and earlier in refused.reason and "Helm's chat" in refused.reason, refused
    assert head_after == head_before
    assert noted.status == "written", noted


# Red when the short line of an answer that finishes is made anew, and not read from the decision it finishes with.
def test_owner_answer__when_an_option_was_reworded_after_its_decision_landed__then_the_preview_shows_the_short_line_already_saved(tmp_path, git_environ):
    project = answer_project(tmp_path / "memory", git_environ)
    sent_and_landed_late(tmp_path, git_environ, project, QUESTION_ID, APPROVE)
    reword_option_b(project, git_environ, "B. Count from last year.")

    again = run_owner_call(project, git_environ, *APPROVE, f"--rec-tag={record_tag(project, git_environ, QUESTION_ID)}", dry_run=True)

    assert "approved option B: Count from the year the ledger opened." in again.answer["preview"]["bottom_line"], again


# Red when the digest is not compared, or leaves out the statement (a letter) or the bottom line (an approval).
@pytest.mark.parametrize(("call", "reworded_option"), [(LETTER_B, OPTION_B.replace("first report", "last report")), (APPROVE, "B. Count from last year.")],
                         ids=["only the statement holds the change", "only the bottom line holds the change"])
def test_owner_answer__when_the_words_to_write_changed_after_the_preview__then_refused_as_stale_and_nothing_is_written(tmp_path, git_environ, call, reworded_option):
    project = answer_project(tmp_path, git_environ)
    tokens = [*call, f"--rec-tag={record_tag(project, git_environ, QUESTION_ID)}"]
    seen = run_owner_call(project, git_environ, *tokens, dry_run=True)
    reword_option_b(project, git_environ, reworded_option)
    head_before = head_sha(project, git_environ)

    refused = run_owner_call(project, git_environ, *tokens, shown_flag(seen))

    assert (refused.status, refused.answer["refusal"]) == ("refused", "stale"), refused
    assert head_sha(project, git_environ) == head_before


# Red when the digest leaves out the questions a verdict settles.
@pytest.mark.parametrize(("verdict", "settles"), [(["--verdict=ok"], "released"), (["--verdict=no", "--words=Start it anew"], "answered")], ids=["ok releases it", "no answers it"])
def test_owner_verdict__when_a_question_was_held_on_the_decision_after_the_preview__then_refused_as_stale_and_nothing_is_written(
    tmp_path, git_environ, verdict, settles
):
    project = checklist_project(tmp_path, git_environ, acceptance=[])
    pending = decided(project, git_environ, "The count keeps its year", "helm")
    ran(project, git_environ, "digest", "build")
    ran(project, git_environ, "ask", MODULE, "--question", "Does the count keep its year?", "--priority", "P1", "--category", "product", "--bottom-line", "It should.")
    tokens = ["verdict", pending, *verdict, f"--rec-tag={record_tag(project, git_environ, pending)}"]
    seen = run_owner_call(project, git_environ, *tokens, dry_run=True)
    question = memory_of(project) / "inbox" / "helm" / "Q-billing-0002.md"
    question.write_text(question.read_text().replace("status: open", f"status: partial\nheld_until: owner-ok\nlead_answer: {pending}"))
    git_lines(memory_of(project), git_environ, "commit", "--quiet", "--all", "-m", "a default is held on the decision")
    head_before = head_sha(project, git_environ)

    refused = run_owner_call(project, git_environ, *tokens, shown_flag(seen))

    assert (seen.answer[settles], refused.status, refused.answer["refusal"]) == ([], "refused", "stale"), refused
    assert head_sha(project, git_environ) == head_before


# Red when a write may leave out what the owner saw.
def test_owner_answer__when_a_write_does_not_say_what_the_owner_saw__then_refused_and_nothing_is_written(tmp_path, git_environ):
    project = answer_project(tmp_path, git_environ)
    head_before = head_sha(project, git_environ)

    refused = run_owner_call(project, git_environ, *LETTER_B, f"--rec-tag={record_tag(project, git_environ, QUESTION_ID)}")

    assert refused.status == "refused", refused
    assert all(named in refused.reason for named in ("nothing was written", "harness/bin/harness web")), refused.reason
    assert head_sha(project, git_environ) == head_before
