"""Which questions Helm may answer itself and which wait for the owner (STANDARD §8, the learning rule's part 3)."""

from __future__ import annotations

from pathlib import Path

import pytest

from helm_kit.runner import CommandResult
from kit.tests.escalation_runs import MEMORY_FOLDER, MODULE, laid_out_project, run_project_script
from kit.tests.roadmap_runs import decided, decision_file, harness_project, ran, roadmap, roadmap_text

HARNESS = "harness.py"
QUESTION_ID = f"Q-{MODULE}-0001"
PLAIN_QUESTION = "Which queue holds the invoices?"
SUBJECT_QUESTION = "Do we change STANDARD section 8 here?"
DEFAULT_AUTHOR = "default:recommended (no owner answer)"
P2P3_AUTHOR = "default:recommended (P2/P3 rule; not shown first)"
INFERRED_AUTHOR = "inferred: owner-precedent (D-T-0001)"
SWEEP_CRITERION = "sweep: P2/P3 questions for iterations not yet started"


def ran_all(project: Path, environ: dict[str, str], *calls: list[str]) -> Path:
    for arguments in calls:
        ran = run_project_script(project, environ, HARNESS, arguments)
        assert ran.exit_code == 0, ran
    return project


def asked_project(tmp_path: Path, environ: dict[str, str], question: str, ask_flags: list[str], priority: str = "P1") -> Path:
    ask = ["ask", MODULE, "--question", question, "--priority", priority, "--category", "process", "--recommendation", "One queue.", "--why", "the slice needs it",
           "--bottom-line", "The team asks which way to go."]
    return ran_all(laid_out_project(tmp_path, environ), environ, [*ask, *ask_flags])


def claimed_project(tmp_path: Path, environ: dict[str, str], question: str, ask_flags: list[str]) -> Path:
    """One claimed question, and a decision of Helm's own to answer it with."""
    decide = ["decide", MODULE, "--decided-by", "helm", "--category", "process", "--statement", "One queue.", "--why", "one reader", "--bottom-line", "We keep one queue."]
    return ran_all(asked_project(tmp_path, environ, question, ask_flags), environ, decide, ["claim", QUESTION_ID])


def default_decision(author: str) -> list[str]:
    return ["decide", MODULE, "--decided-by", author, "--category", "process", "--question", QUESTION_ID, "--statement", "One queue.", "--why", "the recommendation",
            "--bottom-line", "We keep one queue."]


def answered(project: Path, environ: dict[str, str], answered_by: str) -> CommandResult:
    arguments = ["answer", QUESTION_ID, "--answer", "One queue.", "--answered-by", answered_by, "--decision", "D-CTO-0001", "--why", "settled"]
    return run_project_script(project, environ, HARNESS, arguments)


# Red when the bare tag bars Helm's own answer again, `precedent-ok` stops lifting a subject the question only cites, or
# `access` or `delete` alone keeps a question with the owner again.
@pytest.mark.parametrize(("question", "tags"), [
    (PLAIN_QUESTION, "owner-only"),
    (SUBJECT_QUESTION, "precedent-ok"),
    (PLAIN_QUESTION, "owner-only,precedent-ok"),
    ("Do we delete the test of the data-access layer?", ""),
], ids=["the bare owner-only tag", "a cited subject marked precedent-ok", "both tags and no subject", "everyday words alone"])
def test_answer__when_nothing_keeps_the_question_with_the_owner__then_helms_own_answer_is_written(tmp_path, git_environ, question, tags):
    project = claimed_project(tmp_path, git_environ, question, ["--tags", tags])

    settled = answered(project, git_environ, "helm")

    assert settled.exit_code == 0, settled
    assert (project / MEMORY_FOLDER / "outbox" / MODULE / f"{QUESTION_ID}.answered.md").exists()


# Red when the clause of `owner_only_bar` that a case names is deleted, when the refusal of an answer from precedent
# offers the `precedent-ok` tag on an owner-only question, where it lifts nothing, or when the refusal of a default
# answer also speaks of Helm's own.
@pytest.mark.parametrize(("question", "ask_flags", "answered_by", "bar"), [
    (PLAIN_QUESTION, ["--tags", "zone:security"], "helm", "is in the security zone"),
    (PLAIN_QUESTION, ["--kind", "authorization"], "helm", "asks for an authorization"),
    (PLAIN_QUESTION, ["--tags", "taste"], "helm", "is tagged taste"),
    (SUBJECT_QUESTION, [], "helm", "names STANDARD without the precedent-ok tag"),
    (SUBJECT_QUESTION, ["--tags", "owner-only"], INFERRED_AUTHOR, "names STANDARD and is tagged owner-only"),
    (SUBJECT_QUESTION, ["--tags", "owner-only,precedent-ok"], "helm", "names STANDARD and is tagged owner-only"),
    (PLAIN_QUESTION, ["--tags", "owner-only"], DEFAULT_AUTHOR, "is tagged owner-only"),
    (PLAIN_QUESTION, ["--category", "money"], DEFAULT_AUTHOR, "is a money question"),
    ("Do we allow the deletion of old invoices?", [], "helm", "names the forbidden-zone word 'deletion'"),
], ids=["a zone tag", "an authorization", "taste", "names STANDARD", "names STANDARD, owner-only", "names STANDARD, owner-only and precedent-ok", "a default on the bare tag", "a default on money", "a zone word"])
def test_answer__when_only_the_owner_settles_the_question__then_refused(tmp_path, git_environ, question, ask_flags, answered_by, bar):
    project = claimed_project(tmp_path, git_environ, question, ask_flags)

    refused = answered(project, git_environ, answered_by)

    assert refused.exit_code == 1 and bar in refused.stderr, refused
    assert "may tag it precedent-ok" not in refused.stderr, refused
    assert ("so a default answer is refused" in refused.stderr) is (answered_by == DEFAULT_AUTHOR), refused


# Red when `install` or `hook` alone holds Helm's answer on a Helm phase again, or an owner word such as `mcp` stops holding it.
@pytest.mark.parametrize(("question", "held_word"), [
    ("Do we install the queue's hook first?", None),
    ("Do we keep the MCP server?", "mcp"),
], ids=["install and hook", "an owner word"])
def test_answer__when_the_question_blocks_a_helm_phase__then_only_an_owner_word_holds_it(tmp_path, git_environ, question, held_word):
    helm_roadmap = {**roadmap([], "helm", "HELM"), "iterations": [{"id": "phase-0", "goal": "One queue.", "done_when": "A job is queued."}]}
    project = harness_project(tmp_path, git_environ, {
        "modules/helm/dossier.md": "# helm\n",
        "modules/helm/roadmap.json": roadmap_text(helm_roadmap),
        "decisions/D-T-0001.md": decision_file("D-T-0001", "helm", "", "One queue for the first phase"),
    })
    question_id = "Q-helm-0001"
    ran(project, git_environ, "ask", "helm", "--question", question, "--priority", "P1", "--category", "process", "--blocks", "phase-0",
        "--recommendation", "Yes.", "--why", "the phase needs it", "--bottom-line", "The team asks which way to go.")
    ran(project, git_environ, "claim", question_id)
    decision_id = decided(project, git_environ, "Yes.", "helm", category="process", module="helm", flags=["--question", question_id])

    settled = run_project_script(project, git_environ, HARNESS, ["answer", question_id, "--answer", "Yes.", "--answered-by", "helm", "--decision", decision_id, "--why", "settled"])

    assert settled.exit_code == 0, settled
    assert (project / MEMORY_FOLDER / "outbox" / "helm" / f"{question_id}.answered.md").exists() is (held_word is None), settled
    assert held_word is None or f"names {held_word!r}" in settled.stdout, settled


# Red when `build_decision` stops holding a default to the bare tag.
def test_decide__when_a_default_answers_a_question_with_the_bare_tag__then_refused(tmp_path, git_environ):
    project = asked_project(tmp_path, git_environ, PLAIN_QUESTION, ["--tags", "owner-only"])

    refused = run_project_script(project, git_environ, HARNESS, default_decision(DEFAULT_AUTHOR))

    assert refused.exit_code == 1 and "is tagged owner-only" in refused.stderr, refused
    assert not (project / MEMORY_FOLDER / "decisions").exists()


# Red when `held_default_reason` stops holding a P2/P3 default to the bare tag.
def test_answer__when_a_p2_default_meets_the_bare_tag__then_it_is_held_for_the_owner(tmp_path, git_environ):
    project = asked_project(tmp_path, git_environ, PLAIN_QUESTION, ["--tags", "owner-only"], priority="P2")
    sweep = ["evidence", MODULE, "--criterion", SWEEP_CRITERION, "--checker", "helm", "--artifact-rev", "abc1234", "--result", "pass", "--ref", "sweep.md", "--why", "swept", "--bottom-line", "The questions are swept."]
    ran_all(project, git_environ, sweep, default_decision(P2P3_AUTHOR), ["claim", QUESTION_ID])

    held = answered(project, git_environ, P2P3_AUTHOR)

    outbox = project / MEMORY_FOLDER / "outbox" / MODULE
    assert held.exit_code == 0, held
    assert (outbox / f"{QUESTION_ID}.held.md").exists() and not (outbox / f"{QUESTION_ID}.answered.md").exists()


# Red when the escalated clause of `owner_only_bar` is deleted.
def test_answer__when_the_question_is_escalated__then_refused(tmp_path, git_environ):
    project = claimed_project(tmp_path, git_environ, PLAIN_QUESTION, [])
    escalate = [
        "escalate", MODULE, "--question", QUESTION_ID, "--reason", "adviser-conflict", "--title", "One queue or two",
        "--recommendation", "One queue.", "--why", "the advisers disagree", "--bottom-line", "The advisers disagree on the queue.",
    ]
    ran = run_project_script(project, git_environ, HARNESS, escalate)
    assert ran.exit_code == 0, ran

    refused = answered(project, git_environ, "helm")

    assert refused.exit_code == 1 and "is escalated to Anna" in refused.stderr, refused
