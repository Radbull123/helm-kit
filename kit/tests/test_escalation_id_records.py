"""`harness decide` and `harness rectag` take the escalation id the owner was shown, for the question it is open on.

The memory holds one question, asked, claimed and escalated through the CLI as Helm runs it, never a hand-written file.
"""

from __future__ import annotations

from pathlib import Path

from kit.tests.escalation_runs import MODULE, laid_out_project, run_project_script

HARNESS = "harness.py"
QUESTION_ID = f"Q-{MODULE}-0001"
RECOMMENDATION = "Ship option A: it keeps both checks."
# sha256 of RECOMMENDATION, first 8 hex, computed outside the harness: printf '%s' '<text>' | shasum -a 256
RECOMMENDATION_TAG = "rec:f8668dbe"
ESCALATION_SETUP = [
    ["ask", MODULE, "--question", "Which export format ships first?", "--priority", "P1", "--category", "product", "--why", "the team cannot pick a format"],
    ["claim", QUESTION_ID, "--why", "Helm takes it to the owner"],
    ["escalate", MODULE, "--question", QUESTION_ID, "--reason", "adviser-conflict", "--title", "Export format order",
     "--recommendation", RECOMMENDATION, "--why", "the advisers disagree"],
]


def escalated_project(tmp_path: Path, environ: dict[str, str]) -> Path:
    project = laid_out_project(tmp_path, environ)
    for arguments in ESCALATION_SETUP:
        ran = run_project_script(project, environ, HARNESS, arguments)
        assert ran.exit_code == 0, ran
    return project


def test_rectag__when_the_record_is_an_escalation_id__then_it_prints_the_tag_of_its_recommendation(tmp_path, git_environ):
    project = escalated_project(tmp_path, git_environ)

    tagged = run_project_script(project, git_environ, HARNESS, ["rectag", "E-0001"])

    assert (tagged.exit_code, tagged.stdout) == (0, f"{RECOMMENDATION_TAG}\n"), tagged


def test_rectag__when_no_escalation_has_the_id__then_it_is_refused_as_an_unknown_record(tmp_path, git_environ):
    project = escalated_project(tmp_path, git_environ)

    tagged = run_project_script(project, git_environ, HARNESS, ["rectag", "E-0009"])

    assert tagged.exit_code == 1, tagged
    assert "unknown record 'E-0009'" in tagged.stderr, tagged
