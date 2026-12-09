"""The memory and the harness project the optional-field tests share.

The harness CLI is run from a project laid out as install leaves one, with this repository's `bin/` and `hooks/` copied
in as its `harness/`, since each reads the project file from where its own copy stands.
"""

from __future__ import annotations

import json
import shutil
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import HARNESS_FOLDERS, REPOSITORY_ROOT, git_lines, make_repo

MODULE = "billing"
OTHER_MODULE = "ops"
HALF_SET_UP_MODULE = "notes"  # a dossier and no roadmap.json yet
FEATURE_PREFIX = "BIL"
ITERATION = "I1"
MEMORY_FOLDER = "helm-memory"
OWNER = "human:anna"
# How a test starts the harness command: the CLI file itself, or the launcher in front of it.
HarnessRun = Callable[[Path, Mapping[str, str], list[str]], CommandResult]


def feature(feature_id: str, priority: int = 1, **optional_fields: object) -> dict:
    """A pending feature with every field STANDARD 6.10 requires, then `optional_fields`."""
    return {
        "id": feature_id, "iteration": ITERATION, "title": f"Title of {feature_id}", "status": "pending",
        "priority": priority, "depends_on": [], "parallel_with": [], "acceptance": [], "decision_refs": [],
        "passes_review": False, "artifact_rev": None, "legacy_ids": [], **optional_fields,
    }


def roadmap(features: list[dict], module: str = MODULE, feature_prefix: str = FEATURE_PREFIX) -> dict:
    return {
        "schema_version": "1.0", "module": module, "feature_prefix": feature_prefix, "summary": "Invoices.",
        "iterations": [{"id": ITERATION, "goal": "Send invoices.", "done_when": "An invoice is sent."}],
        "features": features,
    }


def roadmap_text(data: dict) -> str:
    """The text the CLI writes for a roadmap with no non-empty list of scalars, so a call that undoes a change leaves
    the file byte-identical to what it was."""
    return json.dumps(data, indent=2) + "\n"


def question_file(question_id: str, module: str, tags: str) -> str:
    return (
        f"---\nid: {question_id}\nstatus: open\nfrom: {module}\nmodule: {module}\ntags: [{tags}]\n---\n"
        f"# {question_id} · Which year starts the count?\n"
    )


def decision_file(decision_id: str, modules: str, tags: str, title: str) -> str:
    """A live decision of the named modules; `title` is also its Decision section, which is where a feature id is named."""
    return (
        f"---\nid: {decision_id}\nstatus: active\nmodules: [{modules}]\ndecided_by: {OWNER}\ntags: [{tags}]\n---\n"
        f"# {decision_id} · {title}\n\n## Decision\n{title}.\n"
    )


def memory_files(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """The memory the CLI tests start from, `extra` adding or replacing files: billing's two bare features; ops's one,
    labelled control-plane and release, so a label is in use in another module; notes, with no roadmap yet, which every
    read of the whole memory gets past; a question tagged zone:security and owner-only; a live decision naming BIL-001."""
    return {
        f"modules/{MODULE}/roadmap.json": roadmap_text(roadmap([feature("BIL-001"), feature("BIL-002", priority=2)])),
        f"modules/{OTHER_MODULE}/roadmap.json": roadmap_text(
            roadmap([feature("OPS-001", labels=["control-plane", "release"])], OTHER_MODULE, "OPS")
        ),
        f"modules/{HALF_SET_UP_MODULE}/dossier.md": f"# {HALF_SET_UP_MODULE}\n",
        "inbox/helm/Q-billing-0001.md": question_file("Q-billing-0001", MODULE, "zone:security, owner-only"),
        "decisions/D-T-0001.md": decision_file("D-T-0001", MODULE, "", "BIL-001 is labelled by area"),
        **(extra or {}),
    }


def harness_project(tmp_path: Path, environ: Mapping[str, str], files: Mapping[str, str]) -> Path:
    """A project whose memory is a git repository holding `files`."""
    project = tmp_path.resolve() / "project"
    for folder in HARNESS_FOLDERS:
        shutil.copytree(REPOSITORY_ROOT / folder, project / "harness" / folder, ignore=shutil.ignore_patterns("__pycache__"))
    (project / ".harness").mkdir()
    (project / ".harness" / "project.json").write_text(
        json.dumps({"schema_version": 1, "owner": OWNER, "profiles": ["~/.claude"]})
    )
    make_repo(project / MEMORY_FOLDER, environ, files)
    return project


def run_harness(project: Path, environ: Mapping[str, str], arguments: list[str]) -> CommandResult:
    return ToolRunner(environ).run([sys.executable, "-S", str(project / "harness/bin/harness.py"), *arguments], cwd=project)


def roadmap_path(project: Path, module: str = MODULE) -> Path:
    return project / MEMORY_FOLDER / "modules" / module / "roadmap.json"


def feature_of(project: Path, feature_id: str, module: str = MODULE) -> dict:
    features = json.loads(roadmap_path(project, module).read_text())["features"]
    return next(held for held in features if held["id"] == feature_id)


def memory_commit_count(project: Path, environ: Mapping[str, str]) -> int:
    return int(git_lines(project / MEMORY_FOLDER, environ, "rev-list", "--count", "HEAD")[0])


def roadmap_bytes(project: Path) -> dict[str, bytes]:
    return {path.parent.name: path.read_bytes() for path in (project / MEMORY_FOLDER / "modules").glob("*/roadmap.json")}


def run_writing_nothing(
    project: Path, environ: Mapping[str, str], arguments: list[str], run: HarnessRun = run_harness
) -> CommandResult:
    """Run harness where it must write nothing: every roadmap keeps its bytes and the memory its commit count."""
    roadmaps_before, commits_before = roadmap_bytes(project), memory_commit_count(project, environ)
    finished = run(project, environ, arguments)
    assert roadmap_bytes(project) == roadmaps_before, finished
    assert memory_commit_count(project, environ) == commits_before, finished
    return finished
