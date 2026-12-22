"""`harness decide` and `harness rectag` take the escalation id the owner was shown, for the question it is open on.

The memory holds one question, asked, claimed and escalated through the CLI as Helm runs it, never a hand-written file.
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

import pytest

from kit.tests.escalation_runs import MEMORY_FOLDER, MODULE, OWNER, laid_out_project, run_project_script
from kit.tests.helm_kit_runs import git_lines, project_files

HARNESS = "harness.py"
QUESTION_ID = f"Q-{MODULE}-0001"
ESCALATION_ID = "E-0001"
RECOMMENDATION = "Ship option A: it keeps both checks."
# sha256 of RECOMMENDATION, first 8 hex, computed outside the harness: printf '%s' '<text>' | shasum -a 256
RECOMMENDATION_TAG = "rec:f8668dbe"
ESCALATION_SETUP = [
    ["ask", MODULE, "--question", "Which export format ships first?", "--priority", "P1", "--category", "product", "--why", "the team cannot pick a format",
     "--bottom-line", "The team cannot pick an export format."],
    ["claim", QUESTION_ID, "--why", "Helm takes it to the owner"],
    ["escalate", MODULE, "--question", QUESTION_ID, "--reason", "adviser-conflict", "--title", "Export format order",
     "--recommendation", RECOMMENDATION, "--why", "the advisers disagree", "--bottom-line", "The advisers disagree, so the owner picks the export order."],
]
STATEMENT = "CSV ships first, PDF after."


def escalated_project(tmp_path: Path, environ: dict[str, str]) -> Path:
    project = laid_out_project(tmp_path, environ)
    for arguments in ESCALATION_SETUP:
        ran = run_project_script(project, environ, HARNESS, arguments)
        assert ran.exit_code == 0, ran
    return project


def decide_on(question: str) -> list[str]:
    return [
        "decide", MODULE, "--decided-by", OWNER, "--category", "product", "--question", question, "--statement", STATEMENT,
        "--source", f"Helm chat; answer to {ESCALATION_ID} ({RECOMMENDATION_TAG})", "--why", "the owner answered the escalation",
        "--bottom-line", "The owner chose to ship CSV before PDF.",
    ]


class MemoryState(NamedTuple):
    head: str
    files: dict[str, bytes]


def memory_state(project: Path, environ: dict[str, str]) -> MemoryState:
    memory = project / MEMORY_FOLDER
    return MemoryState(git_lines(memory, environ, "rev-parse", "HEAD")[0], project_files(memory))


def test_rectag__when_the_record_is_an_escalation_id__then_it_prints_the_tag_of_its_recommendation(tmp_path, git_environ):
    project = escalated_project(tmp_path, git_environ)

    tagged = run_project_script(project, git_environ, HARNESS, ["rectag", ESCALATION_ID])

    assert (tagged.exit_code, tagged.stdout) == (0, f"{RECOMMENDATION_TAG}\n"), tagged


def test_rectag__when_no_escalation_has_the_id__then_it_is_refused_as_an_unknown_record(tmp_path, git_environ):
    project = escalated_project(tmp_path, git_environ)

    tagged = run_project_script(project, git_environ, HARNESS, ["rectag", "E-0009"])

    assert tagged.exit_code == 1, tagged
    assert "unknown record 'E-0009'" in tagged.stderr, tagged


def test_decide__when_the_question_is_an_open_escalation_id__then_the_owners_decision_answers_its_question_and_closes_it(
    tmp_path, git_environ
):
    project = escalated_project(tmp_path, git_environ)

    decided = run_project_script(project, git_environ, HARNESS, decide_on(ESCALATION_ID))

    assert (decided.exit_code, decided.stdout.strip()) == (0, "D-T-0001"), decided
    memory = project / MEMORY_FOLDER
    assert f"question: {QUESTION_ID}" in (memory / "decisions" / "D-T-0001.md").read_text().splitlines()
    escalation = (memory / "escalations" / f"{ESCALATION_ID}.md").read_text()
    assert {"status: closed", "decision: D-T-0001"} <= set(escalation.splitlines()), escalation
    assert f"## Owner's answer\nD-T-0001: {STATEMENT}\n" in escalation, escalation


@pytest.mark.parametrize(
    ("escalation_id", "decided_before", "refusal"),
    [
        ("E-0009", False, ["E-0009 names no escalation"]),
        (ESCALATION_ID, True, [f"{ESCALATION_ID} is closed by D-T-0001", f"--question {QUESTION_ID} --supersedes D-T-0001"]),
    ],
    ids=["unknown", "closed"],
)
def test_decide__when_the_escalation_id_is_not_open__then_it_is_refused_before_any_write_naming_why(
    tmp_path, git_environ, escalation_id, decided_before, refusal
):
    project = escalated_project(tmp_path, git_environ)
    if decided_before:
        first = run_project_script(project, git_environ, HARNESS, decide_on(QUESTION_ID))
        assert first.exit_code == 0, first
    before = memory_state(project, git_environ)

    decided = run_project_script(project, git_environ, HARNESS, decide_on(escalation_id))

    assert decided.exit_code == 1, decided
    assert all(fragment in decided.stderr for fragment in refusal), decided
    assert memory_state(project, git_environ) == before
