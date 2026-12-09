"""Who besides the owner decides product priority and scope: the people a project names in `product_deciders`.

The harness CLI and meeting-intake's `validate` are run from a project laid out as install leaves one, with this
repository's `bin/`, `hooks/` and meeting-intake script copied in as its `harness/`, since each reads the project file
from where its own copy stands.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

from helm_kit.runner import ToolRunner
from kit.tests.helm_kit_runs import HARNESS_FOLDERS, REPOSITORY_ROOT, make_repo

OWNER = "human:anna"
DECIDER = "human:bea"
MODULE = "billing"
MEETING_INTAKE = "core/skills/meeting-intake/scripts/meeting_intake.py"
DECIDE = [
    "decide", MODULE, "--decided-by", DECIDER, "--category", "priority", "--statement", "Exports ship before reports.",
    "--source", "meeting 2026-01-15", "--why", "the product call settled it",
]


def project_naming(tmp_path: Path, environ: dict[str, str], **project_file: object) -> Path:
    project = tmp_path.resolve() / "project"
    for folder in (*HARNESS_FOLDERS, Path(MEETING_INTAKE).parent):
        shutil.copytree(REPOSITORY_ROOT / folder, project / "harness" / folder, ignore=shutil.ignore_patterns("__pycache__"))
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


def test_decide__when_the_project_names_no_product_decider__then_a_product_call_by_anyone_but_the_owner_is_refused(
    tmp_path, git_environ
):
    project = project_naming(tmp_path, git_environ)

    decided = run_harness(project, git_environ, DECIDE)

    assert decided.exit_code == 1, decided
    assert f"only {OWNER} decides, product priority and scope included" in decided.stderr, decided
    assert not (project / "helm-memory" / "decisions").exists()


def test_decide__when_the_project_names_no_product_decider__then_the_owners_priority_call_is_a_D_T(tmp_path, git_environ):
    project = project_naming(tmp_path, git_environ)
    owner_call = [OWNER if argument == DECIDER else argument for argument in DECIDE]

    decided = run_harness(project, git_environ, owner_call)

    assert (decided.exit_code, decided.stdout.strip()) == (0, "D-T-0001"), decided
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
