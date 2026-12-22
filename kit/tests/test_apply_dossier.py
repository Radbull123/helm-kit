"""apply_dossier.py refuses a module it cannot read before it writes anything, so a lead gets a sentence, not a traceback.

Each test runs the script as a lead runs it, by its path on `python3 -I`, against a real memory repository and a real
dossier-init output folder, and compares both trees before and after.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from helm_kit.runner import CommandResult, ToolRunner, git_output
from kit.tests.helm_kit_runs import REPOSITORY_ROOT, make_repo, project_files

APPLY_DOSSIER = REPOSITORY_ROOT / "core" / "skills" / "dossier-init" / "scripts" / "apply_dossier.py"
ROADMAP_TEMPLATE = REPOSITORY_ROOT / "kit" / "memory-seed" / "standard" / "templates" / "roadmap.json"
MODULE = "billing"
MISSING_MODULE = "ghost"
EXIT_TARGET_MISSING = 2
REFUSED_PREFIX = "REFUSED "
PINS_FILE_NAME = "install-pins.json"
DOSSIER_STUB = "# billing\n\nInvoices go out on the first working day of the month.\n"
INVENTED_SUMMARY = "Invoice runs (BIL-001) merged; the dunning letters are in progress."
COMMIT_REASON = "the billing dossier is reviewed and approved"
ROADMAP_FRAGMENTS = (f"no roadmap.json in modules/{MODULE}", "standard/templates/roadmap.json")
FOLDER_FRAGMENTS = (f"modules/{MISSING_MODULE}", "run the migration first")
WRITE_PINS = ("--write-pins",)


def memory_root(tmp_path: Path, environ: Mapping[str, str], summary: str | None = None) -> Path:
    """A memory repository whose module `billing` holds a dossier, and a roadmap.json from the template only when `summary` is given."""
    files = {f"modules/{MODULE}/dossier.md": DOSSIER_STUB}
    if summary is not None:
        roadmap = json.loads(ROADMAP_TEMPLATE.read_text()) | {"module": MODULE, "summary": summary}
        files[f"modules/{MODULE}/roadmap.json"] = json.dumps(roadmap, indent=2) + "\n"
    return make_repo(tmp_path / "memory", environ, files)


def source_folder(output: Path) -> Path:
    """The dossier-init output for `billing`, as `<out>/modules/billing` holding its dossier."""
    source = output / "modules" / MODULE
    source.mkdir(parents=True)
    (source / "dossier.md").write_text(DOSSIER_STUB)
    return source


def write_pins_words(_output: Path) -> list[str]:
    return list(WRITE_PINS)


def apply_and_commit_words(output: Path) -> list[str]:
    """Apply with --commit; the draft is absent on purpose, since the check must come before it is read."""
    return ["--draft", str(output / "install" / "DRAFT.sha256"), "--commit", "--why", COMMIT_REASON]


def run_apply_dossier(environ: Mapping[str, str], arguments: Sequence[str]) -> CommandResult:
    return ToolRunner(dict(environ)).run([sys.executable, "-I", str(APPLY_DOSSIER), *arguments])


@pytest.mark.parametrize(
    ("mode", "module", "fragments"),
    [
        (write_pins_words, MODULE, ROADMAP_FRAGMENTS),
        (apply_and_commit_words, MODULE, ROADMAP_FRAGMENTS),
        (write_pins_words, MISSING_MODULE, FOLDER_FRAGMENTS),
    ],
    ids=["write-pins", "apply-commit", "write-pins-no-folder"],
)
def test_apply_dossier__when_the_module_cannot_be_read__then_it_refuses_before_writing(
    tmp_path, git_environ, mode, module, fragments
):
    root = memory_root(tmp_path, git_environ)
    output = tmp_path / "out"
    source = source_folder(output)
    head_before = git_output(ToolRunner(git_environ), root, "rev-parse", "HEAD")
    memory_before, output_before = project_files(root), project_files(output)

    refused = run_apply_dossier(git_environ, [*mode(output), "--source", str(source), "--root", str(root), "--module", module])

    assert refused.exit_code == EXIT_TARGET_MISSING, refused
    assert refused.stderr == "", refused
    assert len(refused.stdout.splitlines()) == 1, refused
    assert refused.stdout.startswith(REFUSED_PREFIX), refused
    assert [fragment for fragment in fragments if fragment not in refused.stdout] == [], refused
    assert project_files(root) == memory_before
    assert project_files(output) == output_before
    assert git_output(ToolRunner(git_environ), root, "rev-parse", "HEAD") == head_before


def test_apply_dossier__when_the_module_has_its_roadmap_json__then_write_pins_records_its_summary(tmp_path, git_environ):
    root = memory_root(tmp_path, git_environ, INVENTED_SUMMARY)
    source = source_folder(tmp_path / "out")

    pinned = run_apply_dossier(git_environ, [*WRITE_PINS, "--source", str(source), "--root", str(root), "--module", MODULE])

    assert pinned.exit_code == 0, pinned
    assert json.loads((source / PINS_FILE_NAME).read_text())["summary"] == INVENTED_SUMMARY
