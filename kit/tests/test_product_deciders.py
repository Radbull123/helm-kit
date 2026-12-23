"""Who besides the owner decides product priority and scope: the people a project names in `product_deciders`.

The harness CLI and meeting-intake's `validate` are run from a project laid out as install leaves one, with this
repository's `bin/`, `hooks/` and meeting-intake script copied in as its `harness/`, since each reads the project file
from where its own copy stands.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from helm_kit.runner import ToolRunner
from kit.tests.helm_kit_runs import copy_harness, make_repo
from kit.tests.roadmap_runs import decided, harness_project, memory_files, ran

OWNER = "human:anna"
DECIDER = "human:bea"
MODULE = "billing"
MEETING_INTAKE = "core/skills/meeting-intake/scripts/meeting_intake.py"
DECIDE = [
    "decide", MODULE, "--decided-by", DECIDER, "--category", "priority", "--statement", "Exports ship before reports.",
    "--source", "meeting 2026-01-15", "--why", "the product call settled it", "--bottom-line", "Exports ship before reports.",
]


def project_naming(tmp_path: Path, environ: dict[str, str], **project_file: object) -> Path:
    project = tmp_path.resolve() / "project"
    copy_harness(project, extra=[Path(MEETING_INTAKE).parent])
    settings = {"schema_version": 1, "owner": OWNER, "profiles": ["~/.claude"], **project_file}
    (project / ".harness").mkdir()
    (project / ".harness" / "project.json").write_text(json.dumps(settings))
    make_repo(project / "helm-memory", environ, {f"modules/{MODULE}/dossier.md": f"# {MODULE}\n"})
    return project


def run_harness(project: Path, environ: dict[str, str], arguments: list[str]):
    return ToolRunner(environ).run([sys.executable, str(project / "harness/bin/harness.py"), *arguments], cwd=project)


def test_decide__when_the_project_names_the_product_decider__then_their_priority_call_is_a_D_P(tmp_path, git_environ):
    project = project_naming(tmp_path, git_environ, product_deciders=[DECIDER])

    decided = run_harness(project, git_environ, DECIDE)

    assert (decided.exit_code, decided.stdout.strip()) == (0, "D-P-0001"), decided
    record = (project / "helm-memory" / "decisions" / "D-P-0001.md").read_text()
    assert f"decided_by: {DECIDER}" in record and "category: priority" in record, record


def test_decide__when_the_project_names_no_product_decider__then_only_the_owner_makes_the_call_and_it_is_a_D_T(
    tmp_path, git_environ
):
    project = project_naming(tmp_path, git_environ)

    decided = run_harness(project, git_environ, DECIDE)

    assert decided.exit_code == 1, decided
    assert f"only {OWNER} decides, product priority and scope included" in decided.stderr, decided
    assert not (project / "helm-memory" / "decisions").exists()

    by_the_owner = run_harness(project, git_environ, [OWNER if argument == DECIDER else argument for argument in DECIDE])

    assert (by_the_owner.exit_code, by_the_owner.stdout.strip()) == (0, "D-T-0001"), by_the_owner
    record = (project / "helm-memory" / "decisions" / "D-T-0001.md").read_text()
    assert f"decided_by: {OWNER}" in record and "category: priority" in record, record


@pytest.mark.parametrize(
    ("product_deciders", "fault"),
    [([OWNER], f"product_deciders names the owner {OWNER}"), (["bea"], "a product decider must be a person id")],
    ids=["the owner", "not a person id"],
)
def test_harness__when_product_deciders_cannot_be_trusted__then_it_refuses_naming_the_fault(
    tmp_path, git_environ, product_deciders, fault
):
    project = project_naming(tmp_path, git_environ, product_deciders=product_deciders)

    decided = run_harness(project, git_environ, DECIDE)

    assert (decided.exit_code, fault in decided.stderr) == (1, True), decided
    assert not (project / "helm-memory" / "decisions").exists()


def test_decide_and_answer__when_the_author_is_human_owner__then_the_records_hold_the_projects_owner(tmp_path, git_environ):
    project = harness_project(tmp_path, git_environ, memory_files())
    question_id = "Q-billing-0001"
    ran(project, git_environ, "claim", question_id)

    decision_id = decided(project, git_environ, "The count starts with the fiscal year.", "human:owner", flags=["--question", question_id])
    ran(project, git_environ, "answer", question_id, "--answer", "The fiscal year.", "--answered-by", "human:owner", "--decision", decision_id, "--why", "settled")

    memory = project / "helm-memory"
    assert f"decided_by: {OWNER}\n" in (memory / "decisions" / f"{decision_id}.md").read_text()
    assert f"answered_by: {OWNER}\n" in (memory / "outbox" / MODULE / f"{question_id}.answered.md").read_text()


def validate_row(tmp_path: Path, environ: dict[str, str], **project_file: object):
    """A meeting row in which the named decider settles a product priority, checked by meeting-intake's `validate`."""
    project = project_naming(tmp_path, environ, **project_file)
    finding = {
        "id": "F-01", "times": ["00:04:10"], "speaker": "Bea", "quote": "Exports go first, reports after.",
        "finding": "Exports ship before reports.", "type": "decision", "group": "product-priority",
        "decided_by": DECIDER, "category": "priority", "tags": [], "route": "decide", "record": None,
    }
    routing = project / "intake-routing.json"
    routing.write_text(json.dumps({"findings": [finding]}))
    script = project / "harness" / MEETING_INTAKE
    return ToolRunner({**environ, "CLAUDE_PROJECT_DIR": str(project)}).run(
        [sys.executable, str(script), "validate", str(routing)], cwd=project
    )


def test_meeting_intake_validate__when_the_speaker_is_a_named_product_decider__then_their_priority_call_passes(
    tmp_path, git_environ
):
    validated = validate_row(tmp_path, git_environ, product_deciders=[DECIDER])

    assert (validated.exit_code, validated.stdout) == (0, "0 problem(s)\n"), validated


def test_meeting_intake_validate__when_the_project_names_no_product_decider__then_the_call_is_no_decision(
    tmp_path, git_environ
):
    validated = validate_row(tmp_path, git_environ)

    assert validated.exit_code == 1, validated
    assert f"F-01: {DECIDER} has no decision authority (the project's product_deciders: none)" in validated.stdout
